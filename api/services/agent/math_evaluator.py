import re
from typing import Optional, Tuple


def calculate_tnea_cutoff(
    maths: float, physics: float, chemistry: float
) -> Tuple[float, str]:
    """Calculate the official TNEA engineering cutoff out of 200.0.

    Official Tamil Nadu DTE / Anna University Formula:
    Cutoff = Maths + (Physics / 2.0) + (Chemistry / 2.0)
    """
    if not (0.0 <= maths <= 100.0):
        raise ValueError(f"Maths mark ({maths}) must be between 0 and 100.")
    if not (0.0 <= physics <= 100.0):
        raise ValueError(f"Physics mark ({physics}) must be between 0 and 100.")
    if not (0.0 <= chemistry <= 100.0):
        raise ValueError(f"Chemistry mark ({chemistry}) must be between 0 and 100.")

    phy_component = physics / 2.0
    chem_component = chemistry / 2.0
    cutoff = round(maths + phy_component + chem_component, 2)

    explanation = (
        f"**TNEA Cutoff Calculation**: {maths:g} (Maths) + "
        f"{phy_component:g} (Physics/2) + {chem_component:g} (Chemistry/2) = "
        f"**{cutoff:g} / 200.0**"
    )
    return cutoff, explanation


_NUM = r"(\d{1,3}(?:\.\d{1,2})?)"
# Full subject names / abbreviations, and the single-letter aliases.
_SUBJECT_WORDS = {
    "maths": r"(?:mathematics|maths|math|mat)",
    "physics": r"(?:physics|physic|phys|phy)",
    "chemistry": r"(?:chemistry|chem|che)",
}
_SUBJECT_LETTERS = {"maths": "m", "physics": "p", "chemistry": "c"}
# Between a subject and its mark: optional "mark(s)/score" and "is / = / : / -".
_SEP = r"\s*(?:marks?|score)?\s*(?:is|=|:|-|–)?\s*"


def _subject_patterns(subject: str) -> list[re.Pattern[str]]:
    """Patterns tried in order; the first that matches wins for that subject.

    1. "<n> in|for <subject>"     e.g. "95 in maths", "90 marks in physics"
    2. "<subject> <n>"            e.g. "maths 95", "physics: 90", "chem - 85"
    3. "<letter> <n>"             e.g. "m 95", "p:90" (single letters only in
                                   this form, so words like "am" or "bc" never
                                   match)
    Subject-then-number only allows the separators above, so in
    "95 in maths, 90 in physics" the number after "maths," is NOT read as the
    maths mark.
    """
    word = _SUBJECT_WORDS[subject]
    letter = _SUBJECT_LETTERS[subject]
    return [
        re.compile(rf"(?<![\d.]){_NUM}\s*(?:marks?\s*)?(?:in|for)\s+{word}\b"),
        re.compile(rf"\b{word}\b{_SEP}{_NUM}(?![\d.])"),
        re.compile(rf"\b{letter}\s*(?:=|:|-)?\s*{_NUM}(?![\d.])"),
    ]


_LOOSE_BEFORE = {
    subject: re.compile(rf"(?<![\d.]){_NUM}\s*(?:marks?\s*)?{word}\b")
    for subject, word in _SUBJECT_WORDS.items()
}

_CALC_CUTOFF_RE = re.compile(
    r"cut-?off[^\n]*?=\s*[\d\.\+\-\/\s]+=\s*[*`]*(\d{2,3}(?:\.\d{1,2})?)"
)
_CUTOFF_AFTER_RE = re.compile(
    r"\bcut-?off\b[*`]*\s*(?:score|mark)?\s*(?:is|=|:)?\s*[*`]*(\d{2,3}(?:\.\d{1,2})?)\b"
)
_CUTOFF_BEFORE_RE = re.compile(r"\b(\d{2,3}(?:\.\d{1,2})?)\s*(?:cut-?off)\b")
MIN_DIRECT_CUTOFF = 50.0
MAX_CUTOFF = 200.0


def _extract_direct_cutoff(lower: str) -> Optional[float]:
    """'cutoff 185', 'my cutoff is 185.5', '185 cutoff', or a calculation line
    'cutoff ... = 95 + 45 + 44 = 184'. Accepted range 50-200."""
    calc = _CALC_CUTOFF_RE.search(lower)
    if calc:
        val = float(calc.group(1))
        if MIN_DIRECT_CUTOFF <= val <= MAX_CUTOFF:
            return val
    for pattern in (_CUTOFF_AFTER_RE, _CUTOFF_BEFORE_RE):
        match = pattern.search(lower)
        if match:
            val = float(match.group(1))
            if MIN_DIRECT_CUTOFF <= val <= MAX_CUTOFF:
                return val
    return None


def _extract_subject_marks(lower: str) -> Optional[dict[str, float]]:
    marks: dict[str, float] = {}
    for subject in _SUBJECT_WORDS:
        for pattern in _subject_patterns(subject):
            match = pattern.search(lower)
            if match:
                marks[subject] = float(match.group(1))
                break
    if len(marks) < 3:
        # Last resort for "95 maths 90 physics 85 chemistry" (number first, no
        # "in"). Only used when all three subjects are found this way, because
        # in "maths 95 physics 90" the same pattern would pair 95 with physics.
        loose = {}
        for subject, pattern in _LOOSE_BEFORE.items():
            match = pattern.search(lower)
            if match:
                loose[subject] = float(match.group(1))
        if len(loose) == 3:
            marks = loose
    if len(marks) == 3 and all(0.0 <= v <= 100.0 for v in marks.values()):
        return marks
    return None


def extract_marks_from_text(
    text: str,
) -> Tuple[Optional[dict[str, float]], Optional[float]]:
    """The single marks/cutoff parser used everywhere (router, /chat, WhatsApp).

    Returns (marks, direct_cutoff): marks = {"maths", "physics", "chemistry"}
    (each 0-100) when all three are present, and/or a directly stated cutoff
    (50-200).
    """
    lower = text.lower()
    return _extract_subject_marks(lower), _extract_direct_cutoff(lower)


def cutoff_from_text(text: str) -> Optional[float]:
    """Cutoff out of 200 from marks if all three are given, else a stated cutoff."""
    marks, direct = extract_marks_from_text(text)
    if marks:
        cutoff, _ = calculate_tnea_cutoff(
            marks["maths"], marks["physics"], marks["chemistry"]
        )
        return cutoff
    return direct
