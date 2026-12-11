"""Tests for the parsing of what the model said.

These are the tests worth having at 11:50 on the day. The model's *judgement*
is not testable in three hours; its *output format* is, and that is where the
bugs are. Every case below is something a real model has actually done.
"""

from app import llm


def test_clean_json_is_parsed():
    t = llm.parse_response(
        '{"category": "URGENT", "confidence": 0.9, '
        '"draft": "We are on it.", "reasoning": "Floor is buckling."}',
        "test-model",
    )
    assert t.category == "URGENT"
    assert t.confidence == 0.9
    assert t.draft == "We are on it."
    assert t.model == "test-model"


def test_code_fence_is_stripped():
    t = llm.parse_response(
        'Here you go:\n```json\n{"category": "ROUTINE", "confidence": 0.4,'
        ' "draft": "Thanks.", "reasoning": "General query."}\n```\nHope that helps!',
        "test-model",
    )
    assert t.category == "ROUTINE"
    assert t.draft == "Thanks."


def test_prose_around_bare_json_is_ignored():
    t = llm.parse_response(
        'Sure. {"category": "NEEDS_INFO", "confidence": 0.2, "draft": "What is '
        'your reference?", "reasoning": "No reference given."} Let me know.',
        "test-model",
    )
    assert t.category == "NEEDS_INFO"


def test_unparseable_output_degrades_instead_of_raising():
    """The one that matters. A human reviews every draft, so handing them the
    model's raw prose is strictly better than handing them a 500."""
    t = llm.parse_response("I'm sorry, I can't help with that.", "test-model")
    assert t.category == "NEEDS_INFO"
    assert t.confidence == 0.0
    assert "can't help" in t.draft


def test_unknown_category_falls_back_rather_than_passing_through():
    t = llm.parse_response(
        '{"category": "SUPER_URGENT", "confidence": 1.0, "draft": "x",'
        ' "reasoning": "y"}',
        "test-model",
    )
    assert t.category == "NEEDS_INFO"


def test_confidence_is_clamped_and_survives_a_string():
    assert llm.parse_response(
        '{"category": "ROUTINE", "confidence": 4.2, "draft": "x", "reasoning": "y"}',
        "m").confidence == 1.0
    assert llm.parse_response(
        '{"category": "ROUTINE", "confidence": -1, "draft": "x", "reasoning": "y"}',
        "m").confidence == 0.0
    assert llm.parse_response(
        '{"category": "ROUTINE", "confidence": "high", "draft": "x", "reasoning": "y"}',
        "m").confidence == 0.0


def test_a_single_object_wrapped_in_an_array_is_unwrapped():
    """Models do return `[{...}]` when asked for one object, and digging the
    object out is more useful than refusing it. Written the other way round
    first, asserting a fallback to NEEDS_INFO; the lenient behaviour is the
    better one, so the test changed rather than the code."""
    t = llm.parse_response(
        '[{"category": "URGENT", "confidence": 0.8, "draft": "x", "reasoning": "y"}]',
        "m",
    )
    assert t.category == "URGENT"
    assert t.draft == "x"


def test_missing_keys_do_not_raise():
    t = llm.parse_response('{"category": "ROUTINE"}', "m")
    assert t.category == "ROUTINE"
    assert t.draft == ""
    assert t.confidence == 0.0


def test_stub_runs_with_no_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    t = llm.classify_and_draft("Please help, this is URGENT")
    assert t.model == "stub"
    assert t.category == "URGENT"


def test_stub_defaults_to_routine(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert llm.classify_and_draft("Just a question about March.").category == "ROUTINE"


def test_blank_api_key_counts_as_absent(monkeypatch):
    """An empty string in .env is the commonest way to think you have a key."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "   ")
    assert llm.classify_and_draft("anything").model == "stub"
