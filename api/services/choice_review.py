"""Check a student's choice list with rules, not guesses.

TNEA goes down the list and gives the first seat the student can get, so the
order matters: a seat below one that is almost certain is never reached.
"""

import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from api.services.chance_service import (
    NO_ESTIMATE,
    VERY_LIKELY,
    CutoffHistory,
    Seat,
    load_history,
)
from api.services.rag_service import detect_college_keywords

MAX_LINES = 300
SUGGESTIONS = 5
# What students write -> how the cutoff lists name it.
_SHORT = {
    "cse": "computer science and engineering",
    "ece": "electronics and communication engineering",
    "eee": "electrical and electronics engineering",
    "it": "information technology",
    "mech": "mechanical engineering",
    "mechanical": "mechanical engineering",
    "civil": "civil engineering",
    "aids": "artificial intelligence and data science",
    "aiml": "artificial intelligence and machine learning",
    "csbs": "computer science and business system",
    "cyber": "cyber security",
    "iot": "internet of things",
    "biotech": "bio technology",
    "biotechnology": "bio technology",
    "bme": "bio medical engineering",
    "biomedical": "bio medical engineering",
}
# Given under either name, by different colleges: codes to try next.
_SAME = {
    "artificial intelligence and machine learning": ("AM", "CG"),
    "cyber security": ("SC",),
}
# Names the cutoff lists do not spell out -> college code.
_CAMPUS = {"ceg": "1", "mit": "4", "ssn": "1315"}


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def _branch_key(name: str) -> str:
    """One spelling for a branch name, without the "(SS)" mark."""
    text = re.sub(r"\bai\s*&\s*(ds|ml)\b", r"ai\1", name.lower())
    words = _plain(text).split()
    out = []
    for i, word in enumerate(words):
        long = _SHORT.get(word, word)
        after = words[i + 1] if i + 1 < len(words) else ""
        # "Mechanical Engineering", "Mechanical and Automation": already long.
        if long.startswith(word) and after in ("engineering", "and", "security"):
            long = word
        out.append(long)
    key = f" {' '.join(out)} ".replace(" ai ", " artificial intelligence ")
    return key.replace(" ml ", " machine learning ").replace(" ss ", " ").strip()


def _short_name(college: str) -> str:
    """The name without "(Autonomous)" and the postal address."""
    name = re.split(r"\s*\(Autonomous|,", college)[0]
    return re.sub(r"(- \w+ Campus)\b.*", r"\1", name).strip()


class ListReader:
    """Turns a line such as "1. 2718 - CS" or "PSG Tech CSE" into a seat."""

    def __init__(self, history: CutoffHistory):
        self.offered: dict[str, dict[str, Seat]] = {}
        self.codes: dict[str, set[str]] = {}  # branch name -> its codes
        for seat in history.seats.values():
            self.offered.setdefault(seat.college_code, {})[seat.branch_code] = seat
            self.codes.setdefault(_branch_key(seat.branch_name), set()).add(
                seat.branch_code
            )
        self.known = {b for seats in self.offered.values() for b in seats}
        self.branch_names = sorted(self.codes, key=len, reverse=True)
        self.names = {
            code: _plain(next(iter(seats.values())).college_name)
            for code, seats in self.offered.items()
        }
        # "R.M.K. Engineering College" and "RMK Engineering College" are one name.
        full = {
            code: _plain(_short_name(next(iter(seats.values())).college_name)).replace(
                " ", ""
            )
            for code, seats in self.offered.items()
        }
        self.full_names = sorted(
            ((name, code) for code, name in full.items() if len(name) > 11),
            key=lambda pair: -len(pair[0]),
        )

    def colleges(self, line: str) -> list[tuple[str, str]]:
        """(college code, where the branch is). Four digits win, then the name.
        Codes below 1000 come last: they may be the number of the choice."""
        line = re.sub(r"^\s*\d{1,3}\s*[.)]\s*", "", line)
        numbers = [
            (m.group(), line[m.end() :])
            for m in re.finditer(r"(?<![\d.])\d{1,4}(?![\d.]*\d)", line)
        ]
        found = [n for n in numbers if len(n[0]) == 4 and n[0][0] != "0"]
        whole = _plain(line).replace(" ", "")
        found += [(c, line) for name, c in self.full_names if name in whole][:1]
        for term in map(_plain, detect_college_keywords(line)):
            found += [(c, line) for c, name in self.names.items() if term in name]
        words = _plain(line).split()
        found += [(code, line) for name, code in _CAMPUS.items() if name in words]
        found += [
            (n.lstrip("0"), rest)
            for n, rest in reversed(numbers)
            if len(n) < 4 or n[0] == "0"
        ]
        return [f for f in found if f[0] in self.offered]

    def branches(self, college: str, text: str) -> tuple[list[Seat], str]:
        """(the seats of this college that are meant, what was asked for)."""
        seats = self.offered[college]
        first = re.match(r"[\W_]*([A-Za-z]{2})\b", text)
        if first and first.group(1).upper() in seats:
            return [seats[first.group(1).upper()]], ""
        key = f" {_branch_key(text)} "
        name = next((n for n in self.branch_names if f" {n} " in key), None)
        if name:
            codes = [*sorted(self.codes[name]), *_SAME.get(name, ())]
            offered = [seats[c] for c in codes if c in seats]
            # Self-supporting seats only if the college has no ordinary ones.
            return sorted(offered, key=lambda s: "(SS)" in s.branch_name), name
        codes = [c for c in re.findall(r"\b[A-Z]{2}\b", text) if c in self.known]
        if codes:
            return [seats[c] for c in codes[:1] if c in seats], codes[0]
        return [], ""

    def read(self, line: str) -> tuple[Seat | None, str]:
        """The seat, or why there is none."""
        problem = "No college was found"
        for college, text in self.colleges(line):
            seats, asked = self.branches(college, text)
            if seats:
                return seats[0], ""
            problem = (
                f"College {college} has no {asked} in the official data"
                if asked
                else f"No branch was found for college {college}"
            )
        return None, problem


def _rows_of_table(reader: ListReader, text: str) -> str:
    """One choice a line, when a file gave every table cell a line of its own.

    Such a row starts at a line with nothing but a college code.
    """
    groups: list[list[str]] = []
    for line in (part.strip() for part in text.splitlines()):
        if re.fullmatch(r"[1-9]\d{3}", line) and line in reader.offered:
            groups.append([line])
        elif groups:
            groups[-1].append(line)
    if len(groups) < 2:
        return text
    out = []
    for n, group in enumerate(groups, start=1):
        row = " ".join(group)
        seat, _ = reader.read(row)
        if seat:
            row = f"{seat.college_code} {seat.branch_code}, " + ", ".join(
                (_short_name(seat.college_name), seat.branch_name)
            )
        out.append(f"{n}. {row[:200]}")
    return "\n".join(out)


async def tidy_list(db: AsyncSession, text: str) -> str:
    # Every community has the same seats, so any of them will do.
    return _rows_of_table(ListReader(await load_history(db, "OC")), text)


def _seat_row(history: CutoffHistory, seat: Seat, mark: float) -> dict[str, Any]:
    chance = history.chance(seat, mark)
    return {
        "college_code": seat.college_code,
        "college_name": _short_name(seat.college_name),
        "branch_code": seat.branch_code,
        "branch_name": seat.branch_name,
        "closing": chance.closing,
        "year": chance.year,
        "label": chance.label,
        "low": chance.low,
        "high": chance.high,
    }


async def college_chances(
    db: AsyncSession, college_code: str, cutoff: float, community: str
) -> list[dict[str, Any]]:
    """Every branch of one college, hardest first."""
    history = await load_history(db, community)
    code = college_code.strip().lstrip("0")
    rows = [
        _seat_row(history, seat, cutoff)
        for seat in history.seats.values()
        if seat.college_code == code
    ]
    return sorted(rows, key=lambda r: (-(r["closing"] or 0), r["branch_name"]))


def _numbers(rows: list[dict[str, Any]]) -> str:
    shown = [str(r["position"]) for r in rows]
    return shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " and " + shown[-1]


def _finding(level: str, title: str, detail: str) -> dict[str, str]:
    return {"level": level, "title": title, "detail": detail}


def _order_findings(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    sure = next((r for r in rows if r["label"] == VERY_LIKELY), None)
    if sure is None:
        return [
            _finding(
                "problem",
                "No safe choice",
                "No seat on this list is very likely at this mark. Add some that "
                "are, at the end, so that the round does not finish without a seat.",
            )
        ]
    found = []
    n = sure["position"]
    hidden = [
        r
        for r in rows
        if r["position"] > n and (r["closing"] or 0) > (sure["closing"] or 0)
    ]
    if hidden:
        many = len(hidden) > 1
        found.append(
            _finding(
                "problem",
                "Better seats are too low on the list",
                f"Choice {n} is very likely, and the first seat you can get is the "
                f"one you are given. Choice{'s' if many else ''} {_numbers(hidden)} "
                f"closed higher but {'come' if many else 'comes'} after it. Move "
                f"{'them' if many else 'it'} above choice {n} if you would rather "
                f"have {'them' if many else 'it'}.",
            )
        )
    if all(r["label"] == VERY_LIKELY for r in rows if r["label"] != NO_ESTIMATE):
        found.append(
            _finding(
                "advice",
                "You can aim higher",
                "Every seat here is very likely. Harder seats at the top cost "
                "nothing: if you miss them, you still get these.",
            )
        )
    return found


def _findings(
    rows: list[dict[str, Any]], unread: list[dict[str, Any]], latest: int
) -> list[dict[str, str]]:
    found = []
    seen: dict[tuple[str, str], int] = {}
    for r in rows:
        key = (r["college_code"], r["branch_code"])
        r["repeat"] = key in seen
        if key in seen:
            found.append(
                _finding(
                    "problem",
                    f"Choice {r['position']} is a repeat",
                    f"It is the same seat as choice {seen[key]}. Remove one.",
                )
            )
        seen.setdefault(key, r["position"])
    if unread:
        found.append(
            _finding(
                "problem",
                "Some lines were not understood",
                "Check the college and branch codes of the lines shown below. They "
                "are left out of this review.",
            )
        )
    if rows:
        found += _order_findings([r for r in rows if not r["repeat"]])
    blank = [r for r in rows if r["label"] == NO_ESTIMATE]
    if blank:
        found.append(
            _finding(
                "advice",
                "No recent mark",
                f"There is too little official data to judge choice"
                f"{'s' if len(blank) > 1 else ''} {_numbers(blank)}.",
            )
        )
    old = [r for r in rows if r["year"] and r["year"] < latest]
    if old:
        many = len(old) > 1
        found.append(
            _finding(
                "advice",
                f"Not in the {latest} marks",
                f"Choice{'s' if many else ''} {_numbers(old)} "
                f"{'have' if many else 'has'} no {latest} closing mark, so an older "
                "one is used. Check that the seat is still offered.",
            )
        )
    if rows and not any(f["level"] == "problem" for f in found):
        found.insert(
            0,
            _finding(
                "good",
                "The order works",
                "There is a safe seat, and nothing better is hidden below it.",
            ),
        )
    return found


def _suggestions(
    history: CutoffHistory, rows: list[dict[str, Any]], cutoff: float
) -> list[dict[str, Any]]:
    """Very likely seats in the branches the student already wants."""
    have = {(r["college_code"], r["branch_code"]) for r in rows}
    wanted = {r["branch_code"] for r in rows}
    seats = [
        s
        for key, s in history.seats.items()
        if key not in have and s.branch_code in wanted
    ]
    likely = [
        row
        for s in seats
        if (row := _seat_row(history, s, cutoff))["label"] == VERY_LIKELY
        and row["year"] == history.years[-1]
    ]
    likely.sort(key=lambda r: (-r["closing"], r["college_name"]))
    return likely[:SUGGESTIONS]


async def review_choices(
    db: AsyncSession, text: str, cutoff: float, community: str
) -> dict[str, Any]:
    history = await load_history(db, community)
    reader = ListReader(history)
    rows: list[dict[str, Any]] = []
    unread: list[dict[str, Any]] = []
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    position = 0
    for line in lines[:MAX_LINES]:
        # The student's own numbering, if it goes up; lines left out count too.
        own = re.match(r"(\d{1,3})\s*[.)]", line)
        position = max(position + 1, int(own[1]) if own else 0)
        seat, problem = reader.read(line)
        if seat is None:
            unread.append({"line": line[:160], "problem": problem})
            continue
        rows.append({"position": position, **_seat_row(history, seat, cutoff)})
    safe = any(r["label"] == VERY_LIKELY for r in rows)
    return {
        "choices": rows,
        "unread": unread,
        "findings": _findings(rows, unread, history.years[-1] if history.years else 0),
        "suggestions": [] if safe or not rows else _suggestions(history, rows, cutoff),
    }


# ── For the student chat ─────────────────────────────────────────────────────


def _share(row: dict[str, Any]) -> str:
    if row["low"] is None:
        return str(row["label"])
    low, high = round(row["low"] * 100), round(row["high"] * 100)
    return (
        f"{row['label']} ({low}%)"
        if low == high
        else (f"{row['label']} ({low}% to {high}%)")
    )


def _line(row: dict[str, Any], cutoff: float) -> str:
    closing = "no closing mark recorded"
    if row["closing"] is not None:
        # The gap is written out: the chat may only use numbers it was given.
        gap = round(cutoff - row["closing"], 3)
        closing = f"closed at {row['closing']:g} in {row['year']}, " + (
            f"{abs(gap):g} {'below' if gap > 0 else 'above'} this mark"
            if gap
            else "the same as this mark"
        )
    return (
        f"{row['college_name']} ({row['college_code']}), {row['branch_name']}: "
        f"{closing}. {_share(row)}"
    )


NOTE = (
    "Estimated from how closing marks moved between the three official lists of "
    "2023, 2024 and 2025. Most marks went up in both years. Not a guarantee."
)


async def _chances(
    db: AsyncSession, college: str, branch: str | None, cutoff: float, community: str
) -> tuple[list[dict[str, Any]], str]:
    """(the seats, hardest first; why there are none)."""
    history = await load_history(db, community)
    reader = ListReader(history)
    found = reader.colleges(college)
    if not found:
        return [], f"No official cutoff data was found for {college}."
    code = found[0][0]
    seats = list(reader.offered[code].values())
    if branch:
        name = _short_name(seats[0].college_name)
        seats, _ = reader.branches(code, branch)
        if not seats:
            return [], f"{name} ({code}) has no official cutoff data for {branch}."
    rows = [_seat_row(history, s, cutoff) for s in seats]
    return sorted(rows, key=lambda r: -(r["closing"] or 0))[:15], ""


async def chance_rows(
    db: AsyncSession, college: str, branch: str | None, cutoff: float, community: str
) -> list[dict[str, Any]]:
    return (await _chances(db, college, branch, cutoff, community))[0]


async def chance_text(
    db: AsyncSession, college: str, branch: str | None, cutoff: float, community: str
) -> str:
    rows, problem = await _chances(db, college, branch, cutoff, community)
    if problem:
        return problem
    head = f"Chance for {cutoff:g}, {community.upper()}:"
    return "\n".join([head, *(f"• {_line(r, cutoff)}" for r in rows), NOTE])


async def review_text(
    db: AsyncSession, choices: str, cutoff: float, community: str
) -> str:
    result = await review_choices(db, choices, cutoff, community)
    lines = [f"Choice list review for {cutoff:g}, {community.upper()}:"]
    lines += [f"{r['position']}. {_line(r, cutoff)}" for r in result["choices"][:40]]
    lines += [f"Not understood: {u['line']} ({u['problem']})" for u in result["unread"]]
    lines += ["Findings:"]
    lines += [f"• {f['title']}: {f['detail']}" for f in result["findings"]]
    if result["suggestions"]:
        lines += ["Safe seats to consider:"]
        lines += [f"• {_line(s, cutoff)}" for s in result["suggestions"]]
    return "\n".join([*lines, NOTE])
