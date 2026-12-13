"""Every short college name must lead to one college in the cutoff data."""

import csv
from pathlib import Path

import pytest

from api.services.rag_service import detect_college_keywords

ROOT = Path(__file__).resolve().parents[1]
NAMES = {
    r["college_code"]: r["college_name"].lower()
    for y in (2025, 2024, 2023)
    for r in csv.DictReader((ROOT / f"data/tnea_{y}_table.csv").open())
}


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("PSG Tech CSE cutoff", "2006"),
        ("psg itech cse", "2377"),
        ("SKCET", "2718"),
        ("Sri Krishna College of Engineering and Technology", "2718"),
        ("Sri Krishna College of Technology", "2722"),
        ("CIT", "2007"),
        ("Coimbatore Institute of Engineering and Technology", "2704"),
        ("Kongu", "2711"),
        ("KCT", "2712"),
        ("Bannari Amman", "2702"),
        ("sri ramakrishna", "2719"),
        ("Dr Mahalingam", "2706"),
        ("hicet", "2708"),
    ],
)
def test_alias_matches_one_college(text, code):
    (term,) = detect_college_keywords(text)
    assert [c for c, n in NAMES.items() if term in n] == [code]


def test_several_colleges_and_no_bannari_for_anna():
    assert detect_college_keywords("PSG vs CIT") == [
        "psg college of technology",
        "coimbatore institute of technology",
    ]
    (term,) = detect_college_keywords("Anna University")
    assert term not in NAMES["2702"]
