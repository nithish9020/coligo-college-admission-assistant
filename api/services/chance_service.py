"""How likely a mark is to get a seat, from how closing marks really moved.

For a seat that closed at 185, we look at every seat of the same community that
closed near 185 and by how much it moved by the next year. The chance is the
share of those moves that would still have let the student in. It is worked out
for every pair of years, which gives a range.

Tested by predicting 2025 from 2023-24 alone. Seats open to the mark in the end:
Very likely 96%, Likely 58%, Uncertain 27%, Unlikely 9%, Very unlikely 2%. The
order is right but the middle was too hopeful, so a label and a range are shown
and never one exact number.
"""

from bisect import bisect_right
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.models.cutoff import TNEACutoff

WINDOW = 5.0  # marks either side of the seat's own closing mark
MAX_WINDOW = 40.0
ENOUGH = 100  # moves needed before a share means something
LEAST = 30

VERY_LIKELY = "Very likely"
LABELS = (
    (0.9, VERY_LIKELY),
    (0.6, "Likely"),
    (0.3, "Uncertain"),
    (0.1, "Unlikely"),
    (0.0, "Very unlikely"),
)
NO_ESTIMATE = "No estimate"


@dataclass
class Seat:
    college_code: str
    college_name: str
    branch_code: str
    branch_name: str
    # Closing marks by counselling year; None = no mark was recorded.
    marks: dict[int, float | None] = field(default_factory=dict)


@dataclass
class Chance:
    label: str
    low: float | None = None
    high: float | None = None
    closing: float | None = None
    year: int | None = None


class CutoffHistory:
    """Every seat of one community, over the years that are loaded."""

    def __init__(self, seats: dict[tuple[str, str], Seat]):
        self.seats = seats
        self.years = sorted({y for s in seats.values() for y in s.marks})
        self._moves: dict[tuple[int, int], list[tuple[float, float]]] = {}
        self._near: dict[tuple[int, int, float], list[float]] = {}

    def moves(self, start: int, end: int) -> list[tuple[float, float]]:
        """(closing mark, change by the later year) of every seat with both."""
        if (start, end) not in self._moves:
            found = []
            for seat in self.seats.values():
                before, after = seat.marks.get(start), seat.marks.get(end)
                if before is not None and after is not None:
                    found.append((before, after - before))
            self._moves[start, end] = found
        return self._moves[start, end]

    def _share(self, start: int, end: int, closing: float, mark: float) -> float | None:
        key = (start, end, closing)
        if key not in self._near:
            moves, window = self.moves(start, end), WINDOW
            while True:
                near = sorted(d for m, d in moves if abs(m - closing) <= window)
                if len(near) >= ENOUGH or window >= MAX_WINDOW:
                    break
                window += WINDOW
            self._near[key] = near
        near = self._near[key]
        if len(near) < LEAST:
            return None
        return bisect_right(near, mark - closing) / len(near)

    def chance(self, seat: Seat, mark: float) -> Chance:
        """The chance in the counselling after the latest loaded year."""
        known = [(y, m) for y, m in seat.marks.items() if m is not None]
        if not known:
            return Chance(NO_ESTIMATE)
        year, closing = max(known)
        # An older mark has had longer to move, so compare over as many years.
        gap = self.years[-1] + 1 - year
        shares = [
            share
            for start in self.years
            if start + gap in self.years
            and (share := self._share(start, start + gap, closing, mark)) is not None
        ]
        if not shares:
            return Chance(NO_ESTIMATE, closing=closing, year=year)
        low, high = min(shares), max(shares)
        # "Very likely" has to hold in the worse year too; the rest go by the middle.
        middle = min((low + high) / 2, 0.89) if low < 0.9 else low
        label = next(name for floor, name in LABELS if middle >= floor)
        return Chance(label, round(low, 2), round(high, 2), closing, year)


async def load_history(db: AsyncSession, community: str) -> CutoffHistory:
    rows = await db.execute(
        select(
            TNEACutoff.college_code,
            TNEACutoff.college_name,
            TNEACutoff.branch_code,
            TNEACutoff.branch_name,
            TNEACutoff.academic_year,
            TNEACutoff.cutoff_mark,
        )
        .where(
            TNEACutoff.community == community.upper(),
            TNEACutoff.academic_year.like("TNEA 20__"),
        )
        .order_by(TNEACutoff.academic_year)
    )
    seats: dict[tuple[str, str], Seat] = {}
    for code, college, branch, branch_name, year, mark in rows.all():
        seat = seats.setdefault((code, branch), Seat(code, college, branch, ""))
        seat.college_name, seat.branch_name = college, branch_name
        seat.marks[int(year[-4:])] = mark
    return CutoffHistory(seats)
