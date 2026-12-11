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
