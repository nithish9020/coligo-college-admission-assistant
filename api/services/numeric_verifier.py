"""Numeric grounding verifier.

Every number in a generated answer must appear in the grounding context (retrieved
chunks and/or tool outputs), in the student's question, or in a small set of
TNEA constants. Numbers are normalised before comparison:

    190 == 190.0 == 190.00          (decimal form)
    1,25,000 == 125,000 == 125000   (Indian and Western digit grouping)
    2024-2025 -> 2024 and 2025      (ranges split on the hyphen)

Cutoffs are also checked against their year: a mark that the context has only for
TNEA 2025 is unsupported when the answer gives it for TNEA 2024.

NUMERIC_VERIFIER_ACTION decides what happens to an answer with unsupported
numbers: "off" (no check), "disclaimer" (append a warning — the historical
behaviour) or "retry" (regenerate once with the list of unsupported numbers; if
the retry still fails, reply that the figure could not be verified).
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from decimal import Decimal, InvalidOperation

from api.core.config import settings
from api.core.logging import get_logger
from api.services.trace import current_trace, record_llm_error, timed

logger = get_logger(__name__)

VERIFIER_ACTIONS = ("off", "disclaimer", "retry")

DISCLAIMER = (
    "\n\n_Some numbers may not match official records. "
    "Please verify with the college website or TNEA portal._"
)
UNVERIFIED_REPLY = (
    "I could not verify the exact figures for this question against the official "
    "records I have, so I would rather not guess.\n\n"
    "• Please check the latest cutoffs and ranks at tneaonline.org.\n"
    "• You can also contact the college admission office directly."
)
RETRY_INSTRUCTION = (
    "Your previous answer contained these numbers that do not appear in the "
    "provided context or tool outputs: {numbers}. Rewrite the answer using ONLY "
    "numbers that appear in the context or tool outputs, each with its own year. "
    "If the context does not contain a figure, say that you do not have it "
    "instead of estimating."
)

# Standard allowed TNEA constants (out of 200, max 100, 24 hours, years, ...).
ALLOWED_CONSTANTS = frozenset(
    {"200", "100", "50", "2", "4", "24", "1", "2023", "2024", "2025", "2026"}
)

# Grouped numbers first (Indian 1,25,000 / 12,34,567 or Western 125,000), then
# plain integers/decimals. Hyphens are not part of a number, so "2024-2025"
# yields 2024 and 2025.
_NUMBER_RE = re.compile(
    r"(?<![\d.])"
    r"(?:\d{1,2}(?:,\d{2})+,\d{3}|\d{1,3}(?:,\d{3})+|\d+)"
    r"(?:\.\d+)?"
    r"(?![\d])"
)


def canonical_number(raw: str) -> str | None:
    """'1,25,000' -> '125000', '190.0' -> '190', '187.50' -> '187.5'."""
    cleaned = raw.replace(",", "")
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    if value == value.to_integral_value():
        return str(int(value))
    return format(value.normalize(), "f")


# Official documents write dates as 05.06.2026, times as 10.00 AM and amounts as
# 8.0 lakhs; answers write "June 5", "10:00 AM" and "8,00,000".
_DOTTED_DATE_RE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.\s?(20\d{2})\b")
_TIME_RE = re.compile(r"\b(\d{1,2})[:.](\d{2})(?=\s*[AaPp]\.?[Mm])")
_LAKH_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:lakhs?|lacs?)\b", re.I)
_LIST_MARKER_RE = re.compile(r"^\s*\d{1,2}[.)]\s+", re.M)
_NUMBER_WORD_RE = re.compile(
    r"\b(one|two|three|four|five|six|seven|eight|nine|ten)\b", re.I
)
_NUMBER_WORDS = dict(
    zip(
        "one two three four five six seven eight nine ten".split(),
        map(str, range(1, 11)),
        strict=True,
    )
)


def _plain_formats(text: str) -> str:
    """Write dates, times and lakh amounts as plain numbers."""
    text = re.sub(r"\bRs\.(?=\d)", "Rs ", text)  # "Rs.500" is 500, not .500
    text = _DOTTED_DATE_RE.sub(r"\1 \2 \3", text)
    text = _TIME_RE.sub(lambda m: m[1] if m[2] == "00" else f"{m[1]} {m[2]}", text)
    return _LAKH_RE.sub(lambda m: str(int(Decimal(m[1]) * 100000)), text)


def extract_numbers(text: str | None) -> set[str]:
    """All numbers in `text`, in canonical form."""
    if not text:
        return set()
    out: set[str] = set()
    for match in _NUMBER_RE.finditer(_plain_formats(text)):
        canon = canonical_number(match.group(0))
        if canon is not None:
            out.add(canon)
    return out


# Year-labelled marks in the context: a RAG record ("... TNEA 2024 closing cutoff
# OC 190, BC 188.") or a tool line ("... | OC: 190 (TNEA 2024)").
_RECORD_YEAR_RE = re.compile(r"TNEA (20\d{2}) closing cutoff (.*?)\.(?=\s|$)", re.S)
_LINE_YEAR_RE = re.compile(r"^(.*)\(TNEA (20\d{2})\).*$", re.M)
_SHORT_RANGE_RE = re.compile(r"\b(20\d{2})\s*[-/–]\s*\d{2}\b(?!\.\d)")
_ANSWER_YEAR_RE = re.compile(r"\b(20[12]\d)(?:\s*[-/–]\s*(?:20)?\d{2})?\b")


def wrong_year_numbers(
    answer: str, context_str: str, query_text: str | None = None
) -> list[str]:
    """Marks the answer gives for one year that the context has only for others.

    The year of an answer line is the single year it names, else that of the
    closest line above naming one. Lines naming several years are skipped,
    because which number belongs to which year is ambiguous.
    """
    by_year: dict[str, set[str]] = {}

    def _take(year: str, text: str) -> str:
        by_year.setdefault(year, set()).update(extract_numbers(text))
        return " "

    rest = _RECORD_YEAR_RE.sub(lambda m: _take(m[1], m[2]), context_str or "")
    rest = _LINE_YEAR_RE.sub(lambda m: _take(m[2], m[1]), rest)
    if not by_year:
        return []
    neutral = ALLOWED_CONSTANTS | extract_numbers(rest) | extract_numbers(query_text)

    out: list[str] = []
    current: str | None = None
    for line in answer.splitlines():
        years = {m[1] for m in _ANSWER_YEAR_RE.finditer(line)}
        if years:
            current = years.pop() if len(years) == 1 else None
        if current is None:
            continue
        numbers = extract_numbers(_ANSWER_YEAR_RE.sub(" ", line)) - neutral
        for n in sorted(numbers - by_year.get(current, set())):
            label = f"{n} for TNEA {current}"
            if any(n in marks for marks in by_year.values()) and label not in out:
                out.append(label)
    return out


def validate_numeric_facts(
    generated_answer: str,
    context_str: str,
    system_calculated_cutoff: float | None = None,
    query_text: str | None = None,
) -> tuple[bool, list[str]]:
    """Check that every number in the answer is grounded.

    Returns (ok, ungrounded_numbers) with the ungrounded numbers sorted.
    """
    # "2024-25" is one year label; its "25" is not a figure to be grounded
    # and the "3." of a numbered list is not one either
    answer_numbers = extract_numbers(
        _LIST_MARKER_RE.sub("", _SHORT_RANGE_RE.sub(r"\1", generated_answer))
    )
    if not answer_numbers:
        return True, []

    allowed = set(ALLOWED_CONSTANTS)
    allowed |= extract_numbers(context_str)
    allowed |= extract_numbers(query_text)
    # "within three days" in the source supports "3 days" in the answer
    allowed |= {
        _NUMBER_WORDS[w.lower()] for w in _NUMBER_WORD_RE.findall(context_str or "")
    }
    if system_calculated_cutoff is not None:
        cutoff_canon = canonical_number(str(system_calculated_cutoff))
        if cutoff_canon is not None:
            allowed.add(cutoff_canon)

    ungrounded = sorted(answer_numbers - allowed, key=lambda n: (len(n), n))
    ungrounded += wrong_year_numbers(generated_answer, context_str, query_text)
    if ungrounded:
        logger.warning(
            "numeric_hallucination_detected",
            ungrounded_numbers=ungrounded,
            answer_snippet=generated_answer[:100],
        )
        return False, ungrounded
    return True, []


def verifier_action() -> str:
    action = (settings.NUMERIC_VERIFIER_ACTION or "disclaimer").strip().lower()
    if action not in VERIFIER_ACTIONS:
        raise ValueError(
            f"NUMERIC_VERIFIER_ACTION must be one of {VERIFIER_ACTIONS}, got {action!r}"
        )
    return action


async def apply_numeric_verifier(
    answer: str,
    context_str: str,
    system_calculated_cutoff: float | None,
    query_text: str | None,
    regenerate: Callable[[list[str]], Awaitable[str]] | None = None,
    action: str | None = None,
) -> tuple[str, bool, list[str], str]:
    """Verify `answer` and apply the configured action.

    Returns (final_answer, ok, ungrounded_numbers_first_pass, action_taken) where
    action_taken is one of: off, pass, disclaimer, retry_pass, retry_failed.
    `regenerate(ungrounded)` must return a new answer (one extra LLM call); it is
    only used when the action is "retry".
    """
    action = action or verifier_action()
    trace = current_trace()

    def _record(enabled: bool, ungrounded: list[str], taken: str) -> None:
        if trace is not None:
            trace.verifier_enabled = enabled
            trace.ungrounded_numbers = ungrounded
            trace.verifier_action = taken

    if action == "off":
        _record(False, [], "off")
        return answer, True, [], "off"

    with timed("verify"):
        ok, ungrounded = validate_numeric_facts(
            answer, context_str, system_calculated_cutoff, query_text
        )
    if ok:
        _record(True, [], "pass")
        return answer, True, [], "pass"

    if action == "disclaimer" or regenerate is None:
        _record(True, ungrounded, "disclaimer")
        return answer + DISCLAIMER, False, ungrounded, "disclaimer"

    # action == "retry": one regeneration with the unsupported numbers listed.
    try:
        retried = await regenerate(ungrounded)
    except Exception as e:
        logger.warning("numeric_verifier_retry_failed", error=str(e))
        record_llm_error("verifier_retry", e)
        retried = ""
    with timed("verify"):
        ok2, _ = validate_numeric_facts(
            retried, context_str, system_calculated_cutoff, query_text
        )
    if retried.strip() and ok2:
        _record(True, ungrounded, "retry_pass")
        return retried, True, ungrounded, "retry_pass"

    _record(True, ungrounded, "retry_failed")
    return UNVERIFIED_REPLY, False, ungrounded, "retry_failed"
