"""Two or three colleges side by side, from the official lists and their own
public documents. What nobody has uploaded is said to be missing, not guessed."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from api.services.chance_service import load_history
from api.services.choice_review import ListReader, _seat_row, _share, _short_name
from api.services.college_facts import college_facts, portal_college

MOST = 3  # as many as the chart has colours for
USUAL = ("CSE", "IT", "ECE", "EEE", "Mechanical")


async def compare_card(
    db: AsyncSession,
    colleges: list[str],
    branch: str | None,
    community: str,
    cutoff: float | None,
) -> dict[str, Any] | None:
    """None if fewer than two of the colleges are known."""
    history = await load_history(db, community)
    reader = ListReader(history)
    found: dict[str, dict[str, Any]] = {}
    seats: dict[str, dict[str, Any]] = {}  # college -> what was asked -> its seat
    asked = [branch] if branch else list(USUAL)
    for text in colleges:
        listed = reader.colleges(text)
        code = listed[0][0] if listed else None
        own = await portal_college(db, text, code)
        key = code or (own.code or own.college_name if own else None)
        if key is None or key in found or len(found) == MOST:
            continue
        offered = reader.offered.get(code or "", {})
        name = next((s.college_name for s in offered.values()), "")
        found[key] = {
            "code": code or (own.code if own else None),
            "name": _short_name(name) if name else (own.college_name if own else text),
            "branches": len(offered),
            "accreditation": own.accreditation if own else None,
            "facts": await college_facts(db, own) if own else [],
        }
        seats[key] = {b: s[0] for b in asked if code and (s := _seats(reader, code, b))}
    if len(found) < 2:
        return None
    rows = []
    for wish in asked:
        cells: list[dict[str, Any] | None] = []
        for key in found:
            seat = seats[key].get(wish)
            if seat is None:
                cells.append(None)
                continue
            row = _seat_row(history, seat, cutoff if cutoff is not None else 0)
            if cutoff is None:
                row |= {"label": None, "low": None, "high": None}
            cells.append(row | {"marks": [seat.marks.get(y) for y in history.years]})
        if any(cells):
            rows.append({"branch": wish, "cells": cells})
    return {
        "community": community.upper(),
        "cutoff": cutoff,
        "years": history.years,
        "colleges": list(found.values()),
        "rows": rows,
    }


def _seats(reader: ListReader, code: str, branch: str) -> list[Any]:
    return reader.branches(code, branch)[0]


def compare_text(card: dict[str, Any]) -> str:
    """Everything on the card, in words: the answer may only use these numbers."""
    lines = [f"Side by side, closing marks for {card['community']}:"]
    for i, college in enumerate(card["colleges"]):
        code = f" ({college['code']})" if college["code"] else ""
        lines += ["", f"{college['name']}{code}"]
        if college["branches"]:
            lines.append(f"• {college['branches']} branches in the official lists")
        if college["accreditation"]:
            lines.append(f"• Accreditation: {college['accreditation']}")
        for row in card["rows"]:
            cell = row["cells"][i]
            if cell is None:
                lines.append(f"• {row['branch']}: not in the official lists")
                continue
            marks = ", ".join(
                f"{year}: {mark:g}" if mark is not None else f"{year}: no mark"
                for year, mark in zip(card["years"], cell["marks"], strict=True)
            )
            chance = f". Chance at {card['cutoff']:g}: {_share(cell)}"
            lines.append(
                f"• {cell['branch_name']}: {marks}{chance if cell['label'] else ''}"
            )
        for fact in college["facts"]:
            lines.append(f"• {fact['topic']}: {fact['text']} ({fact['source']})")
        have = {f["topic"] for f in college["facts"]}
        if missing := [t for t in ("Fees", "Hostel", "Placements") if t not in have]:
            lines.append(f"• No public document yet on: {', '.join(missing)}")
    lines += [
        "",
        "A higher closing mark means a seat is harder to get, not that the college "
        "is better. The student sees this table and a chart below your answer, so "
        "give the main differences in 3 to 5 short lines and do not repeat it all.",
    ]
    return "\n".join(lines)
