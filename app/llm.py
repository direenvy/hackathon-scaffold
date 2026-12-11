"""The one AI step: read a piece of inbound text, classify it, draft a reply.

Two things here matter more than the prompt.

First, **it runs without an API key.** With no key set, `classify_and_draft`
returns a clearly-labelled stub instead of raising. That means the app starts,
the interface works, the tests pass, and you can demo the whole flow on a
flaky conference wifi. Switching to the real model is one environment variable.

Second, **the model's output is parsed, not trusted.** `parse_response` is a
separate pure function with its own tests, because "the model returned prose
instead of JSON" is the failure you will actually hit, and it should degrade to
a usable record rather than a 500.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass

DEFAULT_MODEL = os.environ.get("LLM_MODEL", "claude-sonnet-5-5")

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


def _stub(body: str) -> Triage:
    """What you get with no API key. Deterministic, obviously fake, still
    exercises every downstream code path."""
    looks_urgent = bool(re.search(r"\b(urgent|asap|immediately|emergency)\b",
                                  body, re.IGNORECASE))
    return Triage(
        category="URGENT" if looks_urgent else "ROUTINE",
        confidence=0.5,
        draft=("[STUB - no ANTHROPIC_API_KEY set] Thank you for getting in "
               "touch. We have received your message and someone will respond "
               "shortly."),
        reasoning="Stub response: keyword match only, no model was called.",
        model="stub",
    )


def parse_response(text: str, model: str) -> Triage:
    """Pull a Triage out of whatever the model said.

    Tolerates a code fence and surrounding prose, because models add both. If
    there is no parseable JSON at all, the raw text becomes the draft and the
    category becomes NEEDS_INFO - a human is reviewing this anyway, so showing
    them something imperfect beats showing them an error page.
    """
    candidate = text.strip()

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
            draft=text.strip(),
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


def classify_and_draft(body: str) -> Triage:
    """The only function the rest of the app calls."""
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        return _stub(body)

    # Imported here, not at module scope, so the app still starts if the
    # package is missing.
    from anthropic import Anthropic

    client = Anthropic(api_key=api_key)
    model = DEFAULT_MODEL

    message = client.messages.create(
        model=model,
        max_tokens=1024,
        system=SYSTEM_PROMPT.format(categories=", ".join(CATEGORIES)),
        messages=[{"role": "user", "content": body}],
    )

    text = "".join(
        block.text for block in message.content
        if getattr(block, "type", None) == "text"
    )
    return parse_response(text, model)
