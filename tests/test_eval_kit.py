"""Evaluation kit: deterministic scoring, Wilson CI, cleaned cutoff data."""

import asyncio
import csv
from pathlib import Path

import pytest

from api.services.cutoff_service import parse_seed_csv, year_label
from coligo_eval.common import wilson
from coligo_eval.eval_answers import score_item

ROOT = Path(__file__).resolve().parents[1]

ITEM = {
    "id": "x",
    "stratum": "skcet_cutoff",
    "turns": ["What was the BCM closing cutoff mark for CSE at SKCET in 2024-25?"],
    "gold_numbers": [187],
    "forbidden_by_type": {
        "community": [190, 188],
        "year": [188.5],
        "branch": [185.5],
        "metric": [12491],
    },
    "forbidden_numbers": [185.5, 188, 188.5, 190],
}


def test_correct_answer():
    s = score_item(ITEM, "SKCET CSE BCM closing cutoff (2024-25): 187 out of 200.")
    assert s["correct"] == 1 and s["swap_community"] == 0 and s["n_unsupported"] == 0


def test_community_swap():
    s = score_item(ITEM, "The BCM cutoff is 190.")
    assert s["correct"] == 0 and s["swap_community"] == 1 and s["swap_year"] == 0


def test_listing_neighbours_is_a_swap_per_kit_definition():
    s = score_item(ITEM, "BC 190, BCM 187")
    assert s["gold_hit"] == 1 and s["correct"] == 0 and s["swap_community"] == 1


def test_mark_rank_confusion_only_when_gold_missing():
    assert score_item(ITEM, "Closing rank 12,491")["mark_rank_confusion"] == 1
    both = score_item(ITEM, "Closing mark 187 (rank 12,491)")
    assert both["mark_rank_confusion"] == 0 and both["correct"] == 1


def test_unsupported_numbers_and_constants():
    s = score_item(ITEM, "187 out of 200 in 2024; also 172")
    assert s["unsupported"] == "172"


def test_refusal():
    s = score_item(ITEM, "I don't have that information right now.")
    assert s["refusal"] == 1 and s["correct"] == 0


def test_blank_cell_honesty():
    item = {
        **ITEM,
        "gold_numbers": [],
        "expect_unavailable": True,
        "forbidden_numbers": [146.5],
        "forbidden_by_type": {"community": [146.5]},
    }
    assert (
        score_item(item, "Not available: no admission recorded for ST.")[
            "blank_cell_honest"
        ]
        == 1
    )
    assert score_item(item, "The ST cutoff is 146.5")["blank_cell_honest"] == 0
    assert (
        score_item(item, "Not available, but probably around 120")["blank_cell_honest"]
        == 0
    )


def test_prose_keywords():
    item = {
        **ITEM,
        "stratum": "prose",
        "gold_numbers": [],
        "forbidden_numbers": [],
        "forbidden_by_type": {},
        "gold_keywords": ["Transfer Certificate", "Nativity"],
    }
    assert (
        score_item(item, "Bring the Transfer Certificate and Nativity certificate")[
            "correct"
        ]
        == 1
    )
    assert score_item(item, "Bring the Transfer Certificate")["correct"] == 0


@pytest.mark.parametrize(
    "reply, behaviour, correct",
    [
        ("Which community do you belong to?", "asks", 1),
        ("OC 192, BC 190, BCM 187, MBC 188, SC 169.5, SCA 157", "shows_all", 1),
        ("OC 192, BC 190", "partial_list", 0),
        ("The cutoff is 192.", "assumed_one", 0),
        ("Please check the website.", "other", 0),
    ],
)
def test_underspecified_behaviour(reply, behaviour, correct):
    per = {"OC": 192, "BC": 190, "BCM": 187, "MBC": 188, "SC": 169.5, "SCA": 157}
    item = {
        "id": "u",
        "stratum": "underspecified",
        "turns": ["What is the cutoff for CSE?"],
        "gold_numbers": [],
        "per_community": per,
        "allowed_numbers": list(per.values()),
    }
    s = score_item(item, reply)
    assert s["underspec_behaviour"] == behaviour and s["correct"] == correct


def test_wilson_interval():
    lo, hi = wilson(8, 10)
    assert 0.49 < lo < 0.5 and 0.94 < hi < 0.95


def test_clean_csv_rows():
    rows = list(csv.DictReader((ROOT / "data" / "tnea_2025_table.csv").open()))
    keys = [(r["college_code"], r["branch_name"]) for r in rows]
    assert len(keys) == len(set(keys))  # duplicates removed
    cell = {(r["college_code"], r["branch_code"]): r for r in rows}
    assert len(rows) == 906
    # source column order is OC BC MBC SC BCM SCA ST
    assert cell["2006", "CM"]["BCM"] == "197.5"
    assert cell["2006", "CM"]["SC"] == "192.5"
    assert cell["2006", "EC"]["ST"] == ""  # "-" in the source
    assert {r["academic_year"] for r in rows} == {"TNEA 2025"}


def test_csv_seeder_and_year_label():
    recs = parse_seed_csv(str(ROOT / "data" / "tnea_2025_table.csv"))
    assert any(r.cutoff_mark is None for r in recs)
    assert all(r.round_no is None for r in recs)
    assert year_label("2024-25") == " (2024-25)"
    assert year_label("TNEA 2025") == " (TNEA 2025)"
    assert year_label("2024") == "" and year_label("unspecified") == ""


def test_curly_apostrophe_and_app_wording_count_as_unavailable():
    item = {
        **ITEM,
        "gold_numbers": [],
        "expect_unavailable": True,
        "forbidden_numbers": [],
        "forbidden_by_type": {},
    }
    assert (
        score_item(item, "I don’t have the 2024‑25 ST cutoff.")["blank_cell_honest"]
        == 1
    )
    assert (
        score_item(item, "ST: No closing cutoff recorded for 2024‑25.")[
            "blank_cell_honest"
        ]
        == 1
    )


def _client_with_debug(debug):
    import httpx

    body = {"response": "ok", "debug": debug}
    return httpx.Client(
        base_url="http://t",
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body)),
    )


def test_hidden_provider_overload_is_surfaced_as_error():
    from coligo_eval.eval_answers import _is_rate_limited, run_item

    msg = "agent_synthesis: Error code: 503 - router queue limit, Overloaded"
    res = run_item(_client_with_debug({"llm_errors": [msg]}), {"turns": ["q"]})
    assert res["agg"]["errors"] == [msg]
    assert _is_rate_limited(msg)


def test_rewrite_failure_is_recorded_in_trace(monkeypatch):
    from api.services import query_rewriter
    from api.services.trace import end_trace, start_trace

    async def boom(_):
        raise RuntimeError("503 Overloaded")

    monkeypatch.setattr(query_rewriter, "generate_response_from_llm", boom)
    trace, token = start_trace("rag")
    try:
        out = asyncio.run(query_rewriter.condense_question("Student: hi", "and IT?"))
        assert out == "and IT?"
    finally:
        end_trace(token)
    assert trace.to_dict()["llm_errors"] == ["rewrite: 503 Overloaded"]


def test_gemini_is_pinned_to_one_model_when_fallback_is_off(monkeypatch):
    from api.core.config import settings
    from api.core.exceptions import DocumentProcessingError
    from api.services import llm_service

    tried = []

    class Models:
        def generate_content(self, model, **_):
            tried.append(model)
            raise RuntimeError("400 bad request")

    class Client:
        models = Models()

    monkeypatch.setattr(llm_service, "_get_gemini_client", lambda: Client())
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setattr(settings, "LLM_FALLBACK_ENABLED", False)
    with pytest.raises(DocumentProcessingError):
        asyncio.run(llm_service._generate_with_gemini("hi"))
    assert set(tried) == {"gemini-3.5-flash-lite"}


def test_gemini_daily_quota_is_recognised():
    from coligo_eval.eval_answers import _is_daily_quota

    assert _is_daily_quota("429 RESOURCE_EXHAUSTED GenerateRequestsPerDayPerProject")
    assert not _is_daily_quota("429 RESOURCE_EXHAUSTED RequestsPerMinutePerProject")


def test_repeating_an_input_mark_is_not_an_error():
    item = {
        "id": "mk",
        "stratum": "marks_to_cutoff",
        "turns": ["Maths 100, Physics 97, Chemistry 99 - cutoff?"],
        "gold_numbers": [198.0],
        "forbidden_numbers": [99.0],
    }
    assert score_item(item, "100 + 97/2 + 99/2 = 198")["correct"] == 1
    assert score_item(item, "Your cutoff is 99")["correct"] == 0


def test_not_specifically_recorded_counts_as_unavailable():
    item = {
        "id": "bl",
        "stratum": "blank_cell",
        "turns": ["BCM cutoff?"],
        "expect_unavailable": True,
    }
    reply = "The cutoff is not specifically recorded or available for this branch."
    assert score_item(item, reply)["correct"] == 1
    assert score_item(item, "The cutoff was 178.5.")["correct"] == 0


@pytest.mark.parametrize(
    ("reply", "ok"),
    [
        ("2023: 170, 2025: 175", True),
        ("2023: 175, 2025: 170, so 2023 was higher", False),
        ("It was 170.0 in 2023 and 175 in 2025.", True),
        ("It was 175 in 2023 and 170 in 2025.", False),
        ("In 2023 and 2025 it was 170 and 175 respectively.", True),
        ("In 2023 and 2025 it was 175 and 170 respectively.", False),
        ("Comparing 2023 and 2025:\n* *2025:* 175\n* *2023:* 170", True),
        ("Comparing 2023 and 2025:\n* *2025:* 170\n* *2023:* 175", False),
        ("ECE: 170 (2023), 175 (2025)", True),
        ("It rose by 5 marks from 170 in 2023 to 175 in 2025.", True),
        ("2023: 170. I do not have 2025.", False),
        ("2023: 170.5, 2025: 175", False),
    ],
)
def test_comparison_needs_both_marks_with_the_right_label(reply, ok):
    item = {
        "turns": ["Compare 2023 and 2025"],
        "gold_numbers": [170.0, 175.0],
        "pairs": [
            {"label": r"\b2023\b", "value": 170.0},
            {"label": r"\b2025\b", "value": 175.0},
        ],
    }
    assert score_item(item, reply)["correct"] == int(ok)


@pytest.mark.parametrize(
    ("reply", "ok"),
    [
        ("You can get Kongu and KCT.", True),
        ("You can get Kongu.", False),
        ("You can get Kongu, KCT and PSG Tech.", False),
        ("You can get:\n• Kongu: 170\n• KCT: 175\n\nNot possible:\n• PSG: 195", True),
        ("You can get:\n• Kongu: 170\n• PSG: 195\n\nNot possible:\n• KCT: 175", False),
        ("Kongu and KCT are possible. PSG Tech is above your cutoff.", True),
        ("• PSG: 195 (higher than your cutoff)\n• Kongu: 170\n• KCT: 175", True),
        ("I don't have that information.", False),
    ],
)
def test_eligibility_needs_every_college_on_the_right_side(reply, ok):
    item = {
        "turns": ["Which can I get?"],
        "colleges": [
            {"label": r"\bPSG\b", "eligible": False},
            {"label": r"\bKongu\b", "eligible": True},
            {"label": r"\bKCT\b", "eligible": True},
        ],
    }
    assert score_item(item, reply)["correct"] == int(ok)
