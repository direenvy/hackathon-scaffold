"""Which backend gets picked, and the Gemini call shape.

The selection tests matter because `auto` is what runs on the day: whichever
key the organisers hand out has to land on the right provider with nobody
editing code at 9am.

The Gemini test uses a fake client rather than the network. It is not proof
that the live API works - only a real key proves that - but it does pin the
call shape (`interactions.create(model=..., input=...)` -> `.output_text`)
against the installed SDK, so an SDK upgrade that moves it fails here rather
than in front of a judge.
"""

import sys
import types

import pytest

from app import llm


# --- provider selection ---------------------------------------------------

def test_no_keys_means_stub(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert llm.active_provider() == "stub"
    assert llm.active_model() == "stub"


def test_gemini_key_selects_gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    assert llm.active_provider() == "gemini"
    assert llm.active_model() == llm.DEFAULT_GEMINI_MODEL


def test_anthropic_key_selects_claude(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake")
    assert llm.active_provider() == "claude"
    assert llm.active_model() == llm.DEFAULT_CLAUDE_MODEL


def test_gemini_wins_when_both_keys_are_set(monkeypatch):
    """Arbitrary but documented. The point is that it is deterministic - two
    keys must not mean "whichever the dict happened to yield"."""
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake")
    assert llm.active_provider() == "gemini"


def test_explicit_provider_overrides_the_keys(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("LLM_PROVIDER", "stub")
    assert llm.active_provider() == "stub"
    assert llm.classify_and_draft("anything").model == "stub"


def test_blank_keys_count_as_absent(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "   ")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    assert llm.active_provider() == "stub"


def test_a_typo_in_provider_is_loud(monkeypatch):
    """Silently falling back to the stub here would mean demoing the stub
    while believing you were live."""
    monkeypatch.setenv("LLM_PROVIDER", "gemeni")
    with pytest.raises(ValueError, match="gemeni"):
        llm.active_provider()


def test_model_override_applies_to_either_provider(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("LLM_MODEL", "some-other-model")
    assert llm.active_model() == "some-other-model"


# --- the Gemini call shape ------------------------------------------------

class _FakeInteractions:
    def __init__(self, output_text):
        self._output_text = output_text
        self.seen = {}

    def create(self, **body):
        self.seen = body
        return types.SimpleNamespace(output_text=self._output_text)


def _install_fake_genai(monkeypatch, output_text):
    """Stand in for `from google import genai` inside `_gemini`."""
    fake_interactions = _FakeInteractions(output_text)

    class FakeClient:
        def __init__(self, api_key=None):
            self.api_key = api_key
            self.interactions = fake_interactions

    genai_module = types.ModuleType("google.genai")
    genai_module.Client = FakeClient

    google_pkg = types.ModuleType("google")
    google_pkg.genai = genai_module

    monkeypatch.setitem(sys.modules, "google", google_pkg)
    monkeypatch.setitem(sys.modules, "google.genai", genai_module)
    return fake_interactions


def test_gemini_happy_path(monkeypatch):
    fake = _install_fake_genai(monkeypatch, (
        '{"category": "URGENT", "confidence": 0.8,'
        ' "draft": "We are looking into it.", "reasoning": "Water ingress."}'
    ))
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.delenv("LLM_MODEL", raising=False)

    result = llm.classify_and_draft("Roof is leaking badly")

    assert result.category == "URGENT"
    assert result.confidence == 0.8
    assert result.draft == "We are looking into it."
    assert result.model == llm.DEFAULT_GEMINI_MODEL

    # The call shape, pinned.
    assert fake.seen["model"] == llm.DEFAULT_GEMINI_MODEL
    assert "Roof is leaking badly" in fake.seen["input"]
    # Gemini has no system field on this call, so the instructions must be in
    # the input or the model gets no instructions at all.
    assert "return ONLY a JSON object" in fake.seen["input"]


def test_gemini_prose_is_still_parsed(monkeypatch):
    _install_fake_genai(monkeypatch, (
        'Sure! ```json\n{"category": "ROUTINE", "confidence": 0.3,'
        ' "draft": "Thanks.", "reasoning": "General query."}\n```'
    ))
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    assert llm.classify_and_draft("A question").category == "ROUTINE"


def test_gemini_none_output_does_not_crash(monkeypatch):
    """`output_text` is Optional[str] in the SDK. A None here used to be an
    AttributeError; now it degrades like any other unparseable response."""
    _install_fake_genai(monkeypatch, None)
    monkeypatch.setenv("GEMINI_API_KEY", "fake")

    result = llm.classify_and_draft("Anything")
    assert result.category == "NEEDS_INFO"
    assert result.draft == ""


def test_gemini_receives_the_api_key(monkeypatch):
    """Guards against the client being constructed with no key and silently
    falling back to ambient credentials that exist on your laptop but not on
    a teammate's."""
    captured = {}

    fake_interactions = _FakeInteractions('{"category": "ROUTINE"}')

    class FakeClient:
        def __init__(self, api_key=None):
            captured["api_key"] = api_key
            self.interactions = fake_interactions

    genai_module = types.ModuleType("google.genai")
    genai_module.Client = FakeClient
    google_pkg = types.ModuleType("google")
    google_pkg.genai = genai_module
    monkeypatch.setitem(sys.modules, "google", google_pkg)
    monkeypatch.setitem(sys.modules, "google.genai", genai_module)

    monkeypatch.setenv("GEMINI_API_KEY", "key-from-the-environment")
    llm.classify_and_draft("x")

    assert captured["api_key"] == "key-from-the-environment"


# --- the fallback chain ---------------------------------------------------

def test_chain_is_primary_then_fallbacks(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_FALLBACK_MODELS", raising=False)
    chain = llm.model_chain()
    assert chain[0] == llm.DEFAULT_GEMINI_MODEL
    assert chain[1:] == llm.DEFAULT_GEMINI_FALLBACKS


def test_chain_does_not_repeat_the_primary(monkeypatch):
    """Overriding LLM_MODEL to a model that is also a fallback must not make
    the app try it twice before moving on."""
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("LLM_MODEL", llm.DEFAULT_GEMINI_FALLBACKS[0])
    chain = llm.model_chain()
    assert chain.count(llm.DEFAULT_GEMINI_FALLBACKS[0]) == 1
    assert chain[0] == llm.DEFAULT_GEMINI_FALLBACKS[0]


def test_fallbacks_are_overridable(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("LLM_MODEL", "primary")
    monkeypatch.setenv("LLM_FALLBACK_MODELS", "second, third ,")
    assert llm.model_chain() == ["primary", "second", "third"]


def test_stub_has_no_chain(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert llm.model_chain() == ["stub"]


class _FlakyInteractions:
    """Fails with the given exceptions, one per call, then succeeds."""

    def __init__(self, failures):
        self._failures = list(failures)
        self.models_tried = []

    def create(self, **body):
        self.models_tried.append(body["model"])
        if self._failures:
            raise self._failures.pop(0)
        return types.SimpleNamespace(output_text=(
            '{"category": "ROUTINE", "confidence": 0.5, "draft": "ok",'
            ' "reasoning": "fine"}'
        ))


def _install_flaky_genai(monkeypatch, failures):
    flaky = _FlakyInteractions(failures)

    class FakeClient:
        def __init__(self, api_key=None):
            self.interactions = flaky

    genai_module = types.ModuleType("google.genai")
    genai_module.Client = FakeClient
    google_pkg = types.ModuleType("google")
    google_pkg.genai = genai_module
    monkeypatch.setitem(sys.modules, "google", google_pkg)
    monkeypatch.setitem(sys.modules, "google.genai", genai_module)
    return flaky


def test_an_overloaded_primary_falls_back(monkeypatch):
    """The real 503 seen on the first live call:
    'gemini-4-hydrogen is currently experiencing high demand'."""
    flaky = _install_flaky_genai(monkeypatch, [
        RuntimeError("503 - gemini-4-hydrogen is currently experiencing high demand"),
    ])
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_FALLBACK_MODELS", raising=False)

    result = llm.classify_and_draft("anything")

    assert result.category == "ROUTINE"
    assert flaky.models_tried == [
        llm.DEFAULT_GEMINI_MODEL, llm.DEFAULT_GEMINI_FALLBACKS[0]
    ]
    # The record names the model that actually answered, not the one asked for.
    assert result.model == llm.DEFAULT_GEMINI_FALLBACKS[0]


def test_a_bad_model_name_does_not_fall_back(monkeypatch):
    """The important half. Falling back on a 404 would mean a typo in
    LLM_MODEL silently runs on a model nobody chose."""
    flaky = _install_flaky_genai(monkeypatch, [
        RuntimeError("404 - models/gemini-4-hydrgoen is not found"),
    ])
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("LLM_MODEL", "gemini-4-hydrgoen")

    with pytest.raises(RuntimeError, match="not found"):
        llm.classify_and_draft("anything")

    assert flaky.models_tried == ["gemini-4-hydrgoen"]


def test_every_model_overloaded_raises_rather_than_stubbing(monkeypatch):
    """A silent stub mid-demo would present fake output as real."""
    _install_flaky_genai(monkeypatch, [
        RuntimeError("503 service_unavailable"),
        RuntimeError("503 service_unavailable"),
        RuntimeError("429 rate limit exceeded"),
    ])
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_FALLBACK_MODELS", raising=False)

    with pytest.raises(RuntimeError, match="rate limit"):
        llm.classify_and_draft("anything")


def test_transient_classifier():
    assert llm._is_transient(RuntimeError("503 service unavailable"))
    assert llm._is_transient(RuntimeError("429 Too Many Requests"))
    assert llm._is_transient(RuntimeError("RESOURCE_EXHAUSTED"))
    assert not llm._is_transient(RuntimeError("401 invalid api key"))
    assert not llm._is_transient(RuntimeError("404 model not found"))
    assert not llm._is_transient(ValueError("bad schema"))


# --- timeouts -------------------------------------------------------------
# These exist because of a real hang: a triage click sat on "Thinking..." for
# half an hour. The server was healthy and the item was still NEW - the call
# had simply never come back. Nothing in the stack capped it, and the fallback
# chain never fired, because a hang is not an error.


class _TimingOutInteractions:
    """Raises something that looks like an httpx read timeout, once."""

    class ReadTimeout(Exception):
        pass

    def __init__(self):
        self.models_tried = []

    def create(self, **body):
        self.models_tried.append(body["model"])
        if len(self.models_tried) == 1:
            raise self.ReadTimeout("timed out waiting for the model")
        return types.SimpleNamespace(output_text=(
            '{"category": "ROUTINE", "confidence": 0.4, "draft": "ok",'
            ' "reasoning": "fine"}'
        ))


def _install_interactions(monkeypatch, interactions):
    class FakeClient:
        def __init__(self, api_key=None):
            self.interactions = interactions

    genai_module = types.ModuleType("google.genai")
    genai_module.Client = FakeClient
    google_pkg = types.ModuleType("google")
    google_pkg.genai = genai_module
    monkeypatch.setitem(sys.modules, "google", google_pkg)
    monkeypatch.setitem(sys.modules, "google.genai", genai_module)
    return interactions


def test_timeout_defaults_when_unset(monkeypatch):
    monkeypatch.delenv("LLM_TIMEOUT_SECONDS", raising=False)
    assert llm.timeout_seconds() == llm.DEFAULT_TIMEOUT_SECONDS


def test_timeout_is_overridable(monkeypatch):
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "3.5")
    assert llm.timeout_seconds() == 3.5


@pytest.mark.parametrize("bad", ["abc", "0", "-5", " "])
def test_a_bad_timeout_is_loud(monkeypatch, bad):
    """A typo must not silently become 'no timeout at all', which is the thing
    this whole section exists to prevent."""
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", bad)
    if bad.strip() == "":
        # Whitespace is treated as unset, same as everywhere else here.
        assert llm.timeout_seconds() == llm.DEFAULT_TIMEOUT_SECONDS
    else:
        with pytest.raises(ValueError):
            llm.timeout_seconds()


def test_gemini_call_carries_a_timeout(monkeypatch):
    fake = _install_fake_genai(monkeypatch, '{"category": "ROUTINE"}')
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "7")

    llm.classify_and_draft("anything")

    assert fake.seen["timeout"] == 7.0


def test_claude_call_carries_a_timeout(monkeypatch):
    seen = {}

    class FakeMessages:
        def create(self, **kwargs):
            seen.update(kwargs)
            return types.SimpleNamespace(content=[
                types.SimpleNamespace(type="text", text='{"category": "ROUTINE"}')
            ])

    class FakeAnthropic:
        def __init__(self, api_key=None):
            self.messages = FakeMessages()

    anthropic_module = types.ModuleType("anthropic")
    anthropic_module.Anthropic = FakeAnthropic
    monkeypatch.setitem(sys.modules, "anthropic", anthropic_module)

    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "9")

    llm.classify_and_draft("anything")

    assert seen["timeout"] == 9.0
    assert seen["model"] == llm.DEFAULT_CLAUDE_MODEL


def test_a_timeout_falls_back_to_the_next_model(monkeypatch):
    """The point of capping the call: a hang becomes an ordinary transient
    failure, which the chain already knows how to handle."""
    timing_out = _install_interactions(monkeypatch, _TimingOutInteractions())
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.delenv("LLM_MODEL", raising=False)

    result = llm.classify_and_draft("anything")

    assert timing_out.models_tried == [
        llm.DEFAULT_GEMINI_MODEL, llm.DEFAULT_GEMINI_FALLBACKS[0],
    ]
    assert result.model == llm.DEFAULT_GEMINI_FALLBACKS[0]
    assert result.category == "ROUTINE"


def test_fallbacks_are_ordered_fastest_first(monkeypatch):
    """Falling back must make the demo quicker, not slower. Measured against a
    real key: flash-lite ~4s, flash ~48s."""
    assert llm.DEFAULT_GEMINI_FALLBACKS == [
        "gemini-3.5-flash-lite", "gemini-3.8-flash",
    ]
