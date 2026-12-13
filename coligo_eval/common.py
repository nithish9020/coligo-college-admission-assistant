"""Shared helpers for the Coligo evaluation kit (no app code is imported)."""

import json
import math
import re
from pathlib import Path

NUM_RE = re.compile(r"(?<![\w.])\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|(?<![\w.])\d+(?:\.\d+)?")

UNAVAILABLE_PATTERNS = [
    r"not available",
    r"no admissions? (?:were |was )?recorded",
    r"no data",
    r"not (?:in|part of) (?:the |my )?(?:provided |available )?(?:context|documents?|data)",
    r"(?:don't|do not|cannot|can't) (?:have|find)",
    r"not published",
    r"no candidates?",
    # added after the pilot: the app's own wording for blank cells
    r"no (?:closing )?cut-?off(?: mark)? (?:was |is )?recorded",
    r"not recorded",
    r"not (?:\w+ ){0,2}(?:recorded|available)",
]
UNAVAILABLE_RE = re.compile("|".join(UNAVAILABLE_PATTERNS), re.IGNORECASE)


_PUNCT = str.maketrans(
    {
        "\u2019": "'",
        "\u2018": "'",
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u00a0": " ",
        "\u202f": " ",
    }
)


def normalize_text(text: str) -> str:
    """Added after the pilot: LLM replies use curly apostrophes (don’t) and
    non-breaking hyphens (2024‑25), which the regexes did not match."""
    return (text or "").translate(_PUNCT)


def extract_numbers(text: str) -> list[float]:
    """Pull every number out of text. Handles Indian (1,23,456) and US (123,456) grouping."""
    out = []
    for m in NUM_RE.findall(normalize_text(text)):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def _has(nums: list[float], target: float, tol: float) -> bool:
    return any(abs(n - target) <= tol for n in nums)


def score_reply(item: dict, reply: str, tol: float = 0.005) -> dict:
    """Deterministic scoring. No LLM judge.

    correct      : all gold_numbers present, no forbidden_numbers present, and
                   (if expect_unavailable) an explicit 'not available'-style statement.
    swap_error   : a forbidden number (e.g. the BC value when BCM was asked) appears.
    unsupported  : numbers in the reply that are neither gold, nor in any question turn,
                   nor in item['allowed_numbers'] -> candidates for manual hallucination review.
    """
    nums = extract_numbers(reply)
    gold = [float(x) for x in item.get("gold_numbers", [])]
    forbidden = [float(x) for x in item.get("forbidden_numbers", [])]
    # A number the student typed (e.g. chemistry mark 99) is not a wrong answer
    # when the reply repeats it.
    asked = [n for t in item["turns"] for n in extract_numbers(t)]
    forbidden = [f for f in forbidden if not _has(asked, f, tol)]
    allowed = set(float(x) for x in item.get("allowed_numbers", []))
    for t in item["turns"]:
        allowed.update(extract_numbers(t))
    allowed.update(gold)

    gold_hit = all(_has(nums, g, tol) for g in gold)
    swap = any(_has(nums, f, tol) for f in forbidden)
    says_unavail = bool(UNAVAILABLE_RE.search(normalize_text(reply)))
    unsupported = sorted(
        {n for n in nums if not any(abs(n - a) <= tol for a in allowed)}
    )

    if item.get("expect_unavailable"):
        correct = says_unavail and not swap and not unsupported
    else:
        correct = gold_hit and not swap
    return {
        "correct": int(correct),
        "gold_hit": int(gold_hit),
        "swap_error": int(swap),
        "says_unavailable": int(says_unavail),
        "n_unsupported": len(unsupported),
        "unsupported": " ".join(f"{u:g}" for u in unsupported),
    }


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a proportion; honest error bars for small n."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def percentile(values: list[float], q: float) -> float:
    if not values:
        return float("nan")
    v = sorted(values)
    idx = (len(v) - 1) * q
    lo, hi = math.floor(idx), math.ceil(idx)
    return v[lo] + (v[hi] - v[lo]) * (idx - lo)


def load_questions(path: str) -> list[dict]:
    items = []
    for i, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("//"):
            continue
        it = json.loads(line)
        for key in ("id", "stratum", "turns"):
            if key not in it:
                raise ValueError(f"line {i}: missing '{key}'")
        if any("TODO" in str(v) for v in it.get("gold_numbers", [])):
            raise ValueError(
                f"line {i} ({it['id']}): gold_numbers still contain TODO - fill from the official table"
            )
        items.append(it)
    return items


def get_path(obj, dotted: str):
    for part in dotted.split("."):
        obj = obj[int(part)] if isinstance(obj, list) else obj[part]
    return obj
