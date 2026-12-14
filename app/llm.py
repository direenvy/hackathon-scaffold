"""The one AI step: read a piece of inbound text, classify it, draft a reply.

Three backends behind one function, chosen by environment variable:

    stub    - no network, no key, deterministic. The default.
    claude  - Anthropic API            (ANTHROPIC_API_KEY)
    gemini  - Google Gemini API        (GEMINI_API_KEY)

`auto` (the default for LLM_PROVIDER) picks Gemini if its key is present, then
Claude, then falls back to the stub. So whichever key you end up with on the
day, nothing in the code changes.

Three things here matter more than the prompt.

**It runs without any key at all.** The stub keeps the app, the interface and
the tests working, so a demo survives dead wifi and a key that arrives late.

**The model's output is parsed, not trusted.** `parse_response` is a separate
pure function with its own tests, because "the model returned prose instead of
JSON" is the failure you will actually hit, and it should degrade to a usable
record rather than a 500. It is shared by both providers - one parser, one set
of tests, no second code path to get wrong.

**Neither provider uses structured-output mode.** Both offer one. Both would
mean a provider-specific schema, a second failure mode, and a code path the
parser's tests do not cover. Asking for JSON in the prompt and parsing it
defensively is less code and is already tested against seven ways a model can
misbehave. If you have spare time on the day, this is a reasonable thing to
revisit - not before.

A caution on Gemini's free tier: Google's docs say free-tier content is used
to improve their products, and that only the paid tier is excluded. Fine for
synthetic hackathon data. Do not put anything real or personal through it.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass

# Defaults per provider, both overridable with LLM_MODEL.
DEFAULT_CLAUDE_MODEL = "claude-sonnet-5-5"
DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"

# Tried in order when the primary model is overloaded or too slow,
# FASTEST FIRST: falling back should make a demo quicker, never slower.
# This is not
# speculative: the first live call against gemini-4-hydrogen came back
#
#   503 - gemini-4-hydrogen is currently experiencing high demand
#
# and it worked on a retry. A newest-and-shiniest model is exactly the one
# under load, and a dead demo at 2pm is not worth the extra half-second of
# capability. Both fallbacks were checked against a real key and return the
# same JSON shape, and on a real inbound item all three agreed exactly
# (URGENT, 0.95) - so the slow one was buying nothing.
DEFAULT_GEMINI_FALLBACKS = ["gemini-3.5-flash-lite", "gemini-3.8-flash"]
DEFAULT_CLAUDE_FALLBACKS: list[str] = []

# Every model call is capped. Without this a slow model is indistinguishable
# from a dead one: the page sits on "Thinking..." forever, and the fallback
# chain never fires because a hang is not an error. Measured on a real key:
# flash-lite 4s, hydrogen 8-13s, flash 48s. 15s is comfortably past the two
# fast models and cuts off the pathological case.
#
# Worst case is this timeout times the length of the chain. With the default
# three-model chain that is 45 seconds, which is the number the page's own
# timeout is set against.
DEFAULT_TIMEOUT_SECONDS = 15.0

# Rename these on the day. They are placeholders that happen to work for most
# inbound-work problems; the point is that the list lives in one place.
CATEGORIES = ["URGENT", "ROUTINE", "NEEDS_INFO", "OUT_OF_SCOPE"]

SYSTEM_PROMPT = """You triage inbound work items for an operations team.

For the item you are given, return ONLY a JSON object with these keys:
  "category":   one of {categories}
  "confidence": a number between 0 and 1
  "draft":      a short, professional reply to the sender (under 120 words)
  "reasoning":  one sentence on why you chose that category

No markdown, no code fence, no text outside the JSON object.

A human reviews your draft before it is sent, so write it as a proposal, not a
commitment. Never invent a reference number, a date, a monetary amount or a
policy term that is not in the item. If a detail is missing, say what you need
instead of guessing it.
"""


@dataclass
class Triage:
    category: str
    confidence: float
    draft: str
    reasoning: str
    model: str


# --- which backend ---------------------------------------------------------

def _key(name: str) -> str:
    """Treat whitespace as absent. An empty value in .env is the commonest way
    to think you have a key when you do not."""
    return os.environ.get(name, "").strip()


def active_provider() -> str:
    """Resolved at call time, not import time, so the tests can change the
    environment and so `.env` loading order never matters."""
    choice = os.environ.get("LLM_PROVIDER", "auto").strip().lower()
    if choice in ("stub", "claude", "gemini"):
        return choice
    if choice not in ("", "auto"):
        # A typo should be loud, not silently downgraded to the stub.
        raise ValueError(
            f"LLM_PROVIDER={choice!r} is not one of: auto, stub, claude, gemini"
        )
    if _key("GEMINI_API_KEY"):
        return "gemini"
    if _key("ANTHROPIC_API_KEY"):
        return "claude"
    return "stub"


def active_model() -> str:
    override = os.environ.get("LLM_MODEL", "").strip()
    if override:
        return override
    provider = active_provider()
    if provider == "gemini":
        return DEFAULT_GEMINI_MODEL
    if provider == "claude":
        return DEFAULT_CLAUDE_MODEL
    return "stub"


def timeout_seconds() -> float:
    """Seconds any single model call may take. Overridable so a slow network
    on the day does not mean editing code."""
    raw = os.environ.get("LLM_TIMEOUT_SECONDS", "").strip()
    if not raw:
        return DEFAULT_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(
            f"LLM_TIMEOUT_SECONDS={raw!r} is not a number"
        ) from None
    if value <= 0:
        raise ValueError("LLM_TIMEOUT_SECONDS must be greater than zero")
    return value


def model_chain() -> list[str]:
    """The primary model, then the fallbacks, de-duplicated and in order."""
    chain = [active_model()]

    override = os.environ.get("LLM_FALLBACK_MODELS", "").strip()
    if override:
        fallbacks = [m.strip() for m in override.split(",") if m.strip()]
    elif active_provider() == "gemini":
        fallbacks = DEFAULT_GEMINI_FALLBACKS
    elif active_provider() == "claude":
        fallbacks = DEFAULT_CLAUDE_FALLBACKS
    else:
        fallbacks = []

    for m in fallbacks:
        if m not in chain:
            chain.append(m)
    return chain


# Substrings that mean "the model is busy, try another one" rather than "you
# asked for something impossible". Matched against the exception text because
# the two SDKs raise different types and we only need the distinction, not the
# detail: a 400 for a bad model name must NOT trigger a fallback, or a typo
# would silently run on a model you did not choose.
_TRANSIENT = (
    "503", "service_unavailable", "unavailable", "high demand",
    "overloaded", "429", "rate limit", "resource_exhausted", "quota",
    "500", "internal", "502", "504", "timeout", "deadline",
)


def _is_transient(exc: BaseException) -> bool:
    text = f"{type(exc).__name__} {exc}".lower()
    return any(needle in text for needle in _TRANSIENT)


# --- parsing, shared by every backend --------------------------------------

def parse_response(text: str, model: str) -> Triage:
    """Pull a Triage out of whatever the model said.

    Tolerates a code fence and surrounding prose, because models add both. If
    there is no parseable JSON at all, the raw text becomes the draft and the
    category becomes NEEDS_INFO - a human is reviewing this anyway, so showing
    them something imperfect beats showing them an error page.
    """
    candidate = (text or "").strip()

    fenced = re.search(r"```(?:json)?\s*(.*?)```", candidate, re.DOTALL)
    if fenced:
        candidate = fenced.group(1).strip()
    else:
        braced = re.search(r"\{.*\}", candidate, re.DOTALL)
        if braced:
            candidate = braced.group(0)

    try:
        data = json.loads(candidate)
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except (json.JSONDecodeError, ValueError):
        return Triage(
            category="NEEDS_INFO",
            confidence=0.0,
            draft=(text or "").strip(),
            reasoning="Model did not return parseable JSON; passing its raw "
                      "output through for a human to read.",
            model=model,
        )

    category = str(data.get("category", "")).strip().upper()
    if category not in CATEGORIES:
        category = "NEEDS_INFO"

    try:
        confidence = float(data.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = min(max(confidence, 0.0), 1.0)

    return Triage(
        category=category,
        confidence=confidence,
        draft=str(data.get("draft", "")).strip(),
        reasoning=str(data.get("reasoning", "")).strip(),
        model=model,
    )


# --- the backends ----------------------------------------------------------

def _stub(body: str) -> Triage:
    """What you get with no key. Deterministic, obviously fake, still
    exercises every downstream code path."""
    looks_urgent = bool(re.search(r"\b(urgent|asap|immediately|emergency)\b",
                                  body, re.IGNORECASE))
    return Triage(
        category="URGENT" if looks_urgent else "ROUTINE",
        confidence=0.5,
        draft=("[STUB - no API key set] Thank you for getting in touch. We "
               "have received your message and someone will respond shortly."),
        reasoning="Stub response: keyword match only, no model was called.",
        model="stub",
    )


def _claude(body: str, model: str) -> Triage:
    # Imported here, not at module scope, so the app still starts when only
    # the other provider's package is installed.
    from anthropic import Anthropic

    client = Anthropic(api_key=_key("ANTHROPIC_API_KEY"))
    message = client.messages.create(
        model=model,
        max_tokens=1024,
        timeout=timeout_seconds(),
        system=SYSTEM_PROMPT.format(categories=", ".join(CATEGORIES)),
        messages=[{"role": "user", "content": body}],
    )
    text = "".join(
        block.text for block in message.content
        if getattr(block, "type", None) == "text"
    )
    return parse_response(text, model)


def _gemini(body: str, model: str) -> Triage:
    """Gemini has no separate system-prompt field on this call, so the
    instructions are prepended to the input."""
    from google import genai

    client = genai.Client(api_key=_key("GEMINI_API_KEY"))
    interaction = client.interactions.create(
        model=model,
        input=(SYSTEM_PROMPT.format(categories=", ".join(CATEGORIES))
               + "\n\nThe item:\n" + body),
        timeout=timeout_seconds(),
    )
    # output_text is Optional[str] in the SDK - parse_response handles None,
    # which beats an AttributeError in front of a judge.
    return parse_response(interaction.output_text, model)


def classify_and_draft(body: str) -> Triage:
    """The only function the rest of the app calls.

    Walks the model chain, moving on only when the failure is transient. A bad
    model name or a bad key raises immediately - falling back on those would
    hide the mistake and run on a model nobody chose.

    If every model in the chain is overloaded this raises the last error rather
    than quietly returning a stub. During a live demo, fake output presented as
    real is worse than a visible error.
    """
    provider = active_provider()

    if provider == "stub":
        return _stub(body)

    backend = {"claude": _claude, "gemini": _gemini}[provider]

    chain = model_chain()
    last: BaseException | None = None

    for model in chain:
        try:
            return backend(body, model)
        except BaseException as exc:  # noqa: BLE001
            if not _is_transient(exc):
                raise
            last = exc

    assert last is not None
    raise last
