"""The official TNEA 2026 dates and rounds (data/tnea_2026_schedule.txt).

One place for them, so that no reply or card carries its own version. The
schedule says that its dates are subject to approval from AICTE.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any

YEAR = 2026
SOURCE = "TNEA 2026 tentative schedule"


@dataclass(frozen=True)
class Round:
    number: int
    high: float
    low: float
    first_rank: int
    last_rank: int


# General counselling, academic.
ROUNDS = (
    Round(1, 200, 171.333, 1, 37976),
    Round(2, 171, 135.75, 37977, 131093),
    Round(3, 135.5, 77.5, 131094, 233812),
)


@dataclass(frozen=True)
class Event:
    start: date
    end: date
    title: str
    kind: str  # do (the student must act), result, visit (checks and joining)
    round: int | None = None


def _d(day: int, month: int) -> date:
    return date(YEAR, month, day)


# (choices from, choices to, allotment, confirm by, provisional allotment and
# joining from, joining to, upward allotment)
_ROUND_DATES = {
    1: ((20, 7), (22, 7), (24, 7), (25, 7), (26, 7), (30, 7), (3, 8)),
    2: ((3, 8), (5, 8), (7, 8), (8, 8), (9, 8), (13, 8), (17, 8)),
    3: ((17, 8), (19, 8), (21, 8), (22, 8), (23, 8), (27, 8), (31, 8)),
}


def _round_events(number: int) -> list[Event]:
    days = [_d(*d) for d in _ROUND_DATES[number]]
    fill, filled, tentative, confirm, join, joined, upward = days
    return [
        Event(fill, filled, "Fill your choices", "do", number),
        Event(tentative, tentative, "Tentative allotment", "result", number),
        Event(tentative, confirm, "Confirm your seat", "do", number),
        Event(join, joined, "Join the college, or report to the TFC", "visit", number),
        Event(upward, upward, "Upward movement result", "result", number),
    ]


EVENTS = [
    Event(_d(3, 5), _d(3, 5), "Online registration opens", "do"),
    Event(_d(5, 6), _d(5, 6), "Last date to register", "do"),
    Event(_d(6, 6), _d(6, 6), "Last date to upload documents", "do"),
    Event(_d(8, 6), _d(29, 6), "Certificate verification", "visit"),
    Event(_d(10, 6), _d(10, 6), "Random number assigned", "result"),
    Event(_d(1, 7), _d(1, 7), "Rank list", "result"),
    Event(_d(1, 7), _d(6, 7), "Report a mistake in your rank", "do"),
    Event(_d(13, 7), _d(14, 7), "Special reservation, 7.5% category", "do"),
    Event(_d(15, 7), _d(18, 7), "Special reservation, general", "do"),
    *(event for number in _ROUND_DATES for event in _round_events(number)),
]


def round_for(cutoff: float) -> Round | None:
    """The round of the 2026 schedule that a mark falls in."""
    return next((r for r in ROUNDS if cutoff >= r.low), None)


def indian(number: int) -> str:
    """131093 -> 1,31,093"""
    text = str(number)
    head, tail = text[:-3], text[-3:]
    parts: list[str] = []
    while head:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([*parts, tail])


def day(value: date) -> str:
    return f"{value.day} {value:%B}"


def span(event: Event) -> str:
    if event.start == event.end:
        return day(event.start)
    if event.start.month == event.end.month:
        return f"{event.start.day} to {day(event.end)}"
    return f"{day(event.start)} to {day(event.end)}"


def calendar_card(today: date, cutoff: float | None = None) -> dict[str, Any]:
    """Every date, or only the student's own round when the mark is known."""
    mine = round_for(cutoff) if cutoff is not None else None
    events = [e for e in EVENTS if mine is None or e.round in (None, mine.number)]
    return {
        "year": YEAR,
        "source": SOURCE,
        "today": today.isoformat(),
        "over": today > max(e.end for e in EVENTS),
        "cutoff": cutoff,
        "round": mine.number if mine else None,
        "events": [
            {
                "start": e.start.isoformat(),
                "end": e.end.isoformat(),
                "title": e.title,
                "kind": e.kind,
                "round": e.round,
            }
            for e in events
        ],
    }


def calendar_text(today: date, cutoff: float | None = None) -> str:
    card = calendar_card(today, cutoff)
    lines = [f"{SOURCE} (subject to approval from AICTE):"]
    if card["over"]:
        lines.append(
            f"All of these dates are over. The dates for {YEAR + 1} are not in "
            "Coligo yet; they come out on tneaonline.org. Say this first."
        )
    if mine := (round_for(cutoff) if cutoff is not None else None):
        lines.append(f"A cutoff of {cutoff:g} was in round {mine.number}.")
    for e in EVENTS:
        if mine is None or e.round in (None, mine.number):
            name = f"Round {e.round}: {e.title}" if e.round else e.title
            lines.append(f"• {name}: {span(e)} {YEAR}")
    lines.append("The student sees a calendar of these dates below your answer.")
    return "\n".join(lines)
