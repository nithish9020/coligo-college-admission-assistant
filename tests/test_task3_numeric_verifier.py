"""Task 3: numeric verifier normalisation, return value, and actions."""

import asyncio

import pytest

from api.core.config import settings
from api.services import numeric_verifier as nv
from api.services.agent.nodes import critic
from api.services.trace import end_trace, start_trace

# ── normalisation ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text, expected",
    [
        ("cutoff 190", {"190"}),
        ("cutoff 190.0", {"190"}),
        ("cutoff 190.00", {"190"}),
        ("cutoff 187.50", {"187.5"}),
        ("rank 1,25,000", {"125000"}),
        ("rank 12,34,567", {"1234567"}),
        ("rank 125,000", {"125000"}),
        ("rank 12,491", {"12491"}),
        ("year 2024-2025", {"2024", "2025"}),
        ("167.83 and 144.13", {"167.83", "144.13"}),
        ("7.5% quota", {"7.5"}),
        ("190, 188.5", {"190", "188.5"}),
        ("no numbers", set()),
    ],
)
def test_extract_numbers(text, expected):
    assert nv.extract_numbers(text) == expected


def test_decimal_form_matches_integer_in_context():
    ok, bad = nv.validate_numeric_facts("Cutoff is 190.0", "OC: 190")
    assert ok and bad == []


def test_indian_grouping_matches_plain_digits():
    ok, _ = nv.validate_numeric_facts("Closing rank 1,25,000", "rank 125000")
    assert ok


def test_year_range_split():
    ok, _ = nv.validate_numeric_facts("For 2023-2024 the cutoff was 186", "186")
    assert ok  # 2023 and 2024 are allowed constants
    ok, bad = nv.validate_numeric_facts("In 2019-2020 it was 186", "186")
    assert not ok and bad == ["2019", "2020"]


def test_returns_ungrounded_numbers():
    ok, bad = nv.validate_numeric_facts("CSE 191.5, ECE 188, MECH 172", "CSE 191.5")
    assert ok is False
    assert bad == ["172", "188"]


def test_query_numbers_are_allowed():
    answer = "With 185 you can apply to CSE (closing 190)."
    assert nv.validate_numeric_facts(answer, "closing 190")[0] is False
    assert nv.validate_numeric_facts(answer, "closing 190", query_text="my 185")[0]


def test_calculated_cutoff_allowed():
    ok, _ = nv.validate_numeric_facts("Your cutoff is 182.5", "", 182.5)
    assert ok


# ── actions ──────────────────────────────────────────────────────────────────


def _run(answer, context, action, regenerate=None):
    trace, token = start_trace("rag")
    try:
        result = asyncio.run(
            nv.apply_numeric_verifier(
                answer, context, None, None, regenerate=regenerate, action=action
            )
        )
    finally:
        end_trace(token)
    return result, trace


def test_action_off_skips_check():
    (text, ok, bad, taken), trace = _run("CSE 999", "CSE 190", "off")
    assert text == "CSE 999" and ok and bad == [] and taken == "off"
    assert trace.verifier_enabled is False


def test_action_pass_when_grounded():
    (text, ok, _, taken), trace = _run("CSE 190", "CSE 190", "retry")
    assert text == "CSE 190" and ok and taken == "pass"
    assert trace.verifier_enabled is True


def test_action_disclaimer():
    (text, ok, bad, taken), trace = _run("CSE 999", "CSE 190", "disclaimer")
    assert text == "CSE 999" + nv.DISCLAIMER
    assert not ok and bad == ["999"] and taken == "disclaimer"
    assert trace.ungrounded_numbers == ["999"]
    assert trace.verifier_action == "disclaimer"


def test_action_retry_success():
    seen = []

    async def regen(ungrounded):
        seen.append(ungrounded)
        return "CSE 190"

    (text, ok, bad, taken), trace = _run("CSE 999", "CSE 190", "retry", regen)
    assert seen == [["999"]]
    assert text == "CSE 190" and ok and bad == ["999"] and taken == "retry_pass"


def test_action_retry_still_wrong_gives_unverified_reply():
    async def regen(ungrounded):
        return "CSE 998"

    (text, ok, _, taken), _ = _run("CSE 999", "CSE 190", "retry", regen)
    assert text == nv.UNVERIFIED_REPLY and "tneaonline.org" in text
    assert not ok and taken == "retry_failed"


def test_action_retry_regenerate_error_gives_unverified_reply():
    async def regen(ungrounded):
        raise RuntimeError("llm down")

    (text, ok, _, taken), _ = _run("CSE 999", "CSE 190", "retry", regen)
    assert text == nv.UNVERIFIED_REPLY and taken == "retry_failed"


def test_invalid_action_rejected(monkeypatch):
    monkeypatch.setattr(settings, "NUMERIC_VERIFIER_ACTION", "maybe")
    with pytest.raises(ValueError):
        nv.verifier_action()


def test_default_action_is_disclaimer():
    from api.core.config import Settings

    assert Settings(_env_file=None).NUMERIC_VERIFIER_ACTION == "disclaimer"


# ── LangGraph critic verifies against tool outputs ──────────────────────────


def _critic(state, action, monkeypatch):
    monkeypatch.setattr(settings, "NUMERIC_VERIFIER_ACTION", action)
    return asyncio.run(critic.critic_node(state))


def test_critic_checks_answers_even_when_tools_ran(monkeypatch):
    state = {
        "raw_message": "SKCET CSE BC cutoff?",
        "response_text": "SKCET CSE BC cutoff is 195.",
        "sources": ["query_college_cutoffs"],
        "tool_outputs": ["• SKCET | CSE | BC: 190"],
    }
    out = _critic(state, "disclaimer", monkeypatch)
    assert out["is_verified"] is False
    assert out["response_text"].endswith(nv.DISCLAIMER)


def test_critic_passes_numbers_found_in_tool_output(monkeypatch):
    state = {
        "raw_message": "SKCET CSE BC cutoff?",
        "response_text": "SKCET CSE BC cutoff is 190.0.",
        "sources": ["query_college_cutoffs"],
        "tool_outputs": ["• SKCET | CSE | BC: 190"],
    }
    out = _critic(state, "disclaimer", monkeypatch)
    assert out == {"response_text": state["response_text"], "is_verified": True}


def test_critic_off(monkeypatch):
    state = {"raw_message": "q", "response_text": "CSE 999", "tool_outputs": []}
    out = _critic(state, "off", monkeypatch)
    assert out["response_text"] == "CSE 999" and out["is_verified"] is True


def test_grounding_context_includes_tools_chunks_history():
    ctx = critic.build_grounding_context(
        {
            "tool_outputs": ["tool 1"],
            "retrieved_chunks": [{"text_content": "chunk 2"}],
            "history_text": "User: my marks 95",
        }
    )
    assert "tool 1" in ctx and "chunk 2" in ctx and "95" in ctx
