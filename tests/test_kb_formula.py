"""Task 0: the knowledge-base text and the code must agree on the cutoff formula."""

import importlib.util
import re
from pathlib import Path

from api.services.agent.math_evaluator import calculate_tnea_cutoff

ROOT = Path(__file__).resolve().parents[1]


def _load_build_kb():
    spec = importlib.util.spec_from_file_location(
        "build_kb", ROOT / "data" / "build_kb.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _kb_text() -> str:
    mod = _load_build_kb()
    parts = []
    for item in mod.build_content():
        parts.extend(str(x) for x in item[1:])
    return " ".join(parts)


def test_kb_states_correct_formula():
    text = _kb_text()
    assert "Cutoff = Mathematics + Physics/2 + Chemistry/2" in text
    assert "100 + 45 + 40 = 185" in text
    assert "divided by 4" not in text
    assert not re.search(r"= 92\.5\b", text)


def test_code_formula_matches_kb_example():
    cutoff, _ = calculate_tnea_cutoff(100, 90, 80)
    assert cutoff == 185.0


def test_kb_lists_all_seven_communities():
    text = _kb_text()
    for comm in ("OC", "BC", "BCM", "MBC", "SC", "SCA", "ST"):
        assert f"{comm}:" in text or f"{comm} (" in text
