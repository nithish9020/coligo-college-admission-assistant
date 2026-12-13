"""Cutoffs of several years: data files, year filter, year check, loading."""

import csv
from pathlib import Path

import pytest

from api.services import numeric_verifier as nv
from api.services.cutoff_service import years_in_text

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    2025: (906, 157, 5497),
    2024: (715, 132, 4295),
    2023: (968, 213, 5506),
}
COLS = ("OC", "BC", "BCM", "MBC", "SC", "SCA", "ST")


def table(year: int) -> list[dict]:
    with (ROOT / f"data/tnea_{year}_table.csv").open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.mark.parametrize("year", FILES)
def test_table_and_document_agree(year):
    rows = table(year)
    doc = (ROOT / f"data/tnea_{year}_cutoffs.txt").read_text(encoding="utf-8")
    records = doc.splitlines()
    branches, colleges, filled = FILES[year]
    assert len(rows) == len(records) == branches
    assert len({r["college_code"] for r in rows}) == colleges
    assert sum(bool(r[c]) for r in rows for c in COLS) == filled
    assert {r["academic_year"] for r in rows} == {f"TNEA {year}"}
    for row, rec in zip(rows, records, strict=True):
        assert len(rec.split()) <= 50
        assert f"(TNEA code {row['college_code']})" in rec
        for c in COLS:
            assert not row[c] or f" {c} {row[c]}" in rec


def test_names_are_the_same_in_every_year():
    colleges: dict[str, set[str]] = {}
    branches: dict[str, set[str]] = {}
    for year in FILES:
        for r in table(year):
            colleges.setdefault(r["college_code"], set()).add(r["college_name"])
            branches.setdefault(r["branch_code"], set()).add(r["branch_name"])
    assert all(len(v) == 1 for v in (*colleges.values(), *branches.values()))


def test_years_in_text():
    assert years_in_text("SKCET CSE cutoff 2024-25 vs 2023") == [2023, 2024]
    assert years_in_text("cutoff 195 for code 2006 college") == []
    assert years_in_text("SKCET CSE cutoff") == []


CONTEXT = (
    "A (TNEA code 2718), CSE: TNEA 2025 closing cutoff OC 195.5, BC 189.19.\n"
    "• A | CSE | OC: 192 (TNEA 2024)"
)


@pytest.mark.parametrize(
    ("answer", "bad"),
    [
        ("In TNEA 2025 the OC cutoff was 195.5.", []),
        ("In TNEA 2024 the OC cutoff was 195.5.", ["195.5 for TNEA 2024"]),
        ("*TNEA 2024*\n• OC: 192\n• BC: 189.19", ["189.19 for TNEA 2024"]),
        ("OC 192 in 2024-25", []),
        ("2025: 195.5, 2024: 192", []),
        ("The OC cutoff was 192.", []),
    ],
)
def test_wrong_year_is_unsupported(answer, bad):
    ok, found = nv.validate_numeric_facts(answer, CONTEXT)
    assert found == bad and ok is (not bad)


def _csv(tmp_path, year: int, oc: str) -> str:
    path = tmp_path / f"{year}.csv"
    path.write_text(
        "college_code,college_name,branch_code,branch_name,academic_year,"
        "OC,BC,BCM,MBC,SC,SCA,ST\n"
        f"1,Test College,CS,COMPUTER SCIENCE,TNEA {year},{oc},,,,,,\n"
    )
    return str(path)


def test_year_filter_and_incremental_loading(run_db, tmp_path):
    from api.services.agent.tools import _compare_colleges_impl, _query_cutoffs_impl
    from api.services.cutoff_service import (
        generate_choice_filling_recommendations,
        seed_cutoffs_from_file,
    )

    a, b = _csv(tmp_path, 2025, "190"), _csv(tmp_path, 2024, "189")

    async def scenario(s):
        counts = [
            await seed_cutoffs_from_file(s, a),
            await seed_cutoffs_from_file(s, f"{a},{b}"),  # adds 2024 only
            await seed_cutoffs_from_file(s, f"{a},{b}"),  # nothing left to add
        ]
        q = ("test college", "cse", "OC", None)
        latest = await _query_cutoffs_impl(s, *q)
        y2024 = await _query_cutoffs_impl(s, *q, [2024])
        none = await _query_cutoffs_impl(s, *q, [2022])
        both = await _compare_colleges_impl(
            s, ["test college"], "cse", "OC", [2024, 2025]
        )
        recs = await generate_choice_filling_recommendations(
            s, 189.5, "OC", colleges=["test college"]
        )
        return counts, latest, y2024, none, both, recs

    counts, latest, y2024, none, both, recs = run_db(scenario)
    assert counts == [7, 7, 14]
    assert "190 (TNEA 2025)" in latest and "189" not in latest
    assert "189 (TNEA 2024)" in y2024 and "190" not in y2024
    assert "No exact cutoff record" in none and "TNEA 2025, TNEA 2024" in none
    assert "TNEA 2024" in both and "TNEA 2025" in both
    marks = [r["cutoff_mark"] for tier in recs.values() for r in tier]
    assert marks == [190]  # recommendations use the latest year only


@pytest.mark.parametrize(
    ("question", "given", "used"),
    [
        ("CSE cutoff in 2025?", [2024], [2025]),
        ("CSE cutoff in 2025?", None, [2025]),
        ("2023 vs 2025?", [2023], [2023]),
        ("2023 vs 2025?", None, [2023, 2025]),
        ("cutoff for code 2006?", None, None),
        ("And for BC?", [2024], [2024]),
    ],
)
def test_search_uses_the_asked_year(question, given, used):
    from api.services.agent.nodes.tool_agent import use_asked_years

    args = {"college": "PSG"} | ({"years": given} if given else {})
    out = use_asked_years("query_college_cutoffs", args, question)
    assert out.get("years") == used
    assert "years" not in use_asked_years("predict_tnea_rank_tool", {}, question)
