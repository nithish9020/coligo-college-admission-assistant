"""What Accept and Upward could bring: harder seats in the same college."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from api.services.chance_service import NO_ESTIMATE, load_history
from api.services.choice_review import NOTE, ListReader, _line, _seat_row, _short_name

OPTIONS = (
    (
        "Accept and Join",
        "You take this seat. Join the college within 5 days, or you lose it.",
    ),
    (
        "Accept and Upward",
        "You hold this seat and wait for a choice higher on your list. Report to "
        "the nearest TFC, pay the tuition fee and hand in your original "
        "certificates. *If you do not, you lose the seat* and are out of the "
        "later rounds. Students in the 7.5% quota, and those who uploaded their "
        "first graduate or post matric papers, do not pay.",
    ),
    (
        "Decline and Upward",
        "You give up this seat and wait only for a higher choice. If none comes, "
        "you move to the next round.",
    ),
    ("Decline and move to next round", "You give up this seat and try again."),
    ("Decline and Quit", "You leave the counselling."),
    (
        "Upward or move to next round",
        "Shown only if you got no seat. You wait for upward movement, then the "
        "next round.",
    ),
)
OPTIONS_TEXT = "\n".join(
    f"{n}. *{name}:* {detail}" for n, (name, detail) in enumerate(OPTIONS, start=1)
)


async def simulate_upward_movement(
    db: AsyncSession,
    allotted_college: str,
    allotted_branch: str,
    student_cutoff: float,
    community: str = "BC",
    target_branches: list[str] | None = None,
) -> dict[str, Any] | None:
    """Seats of this college that closed above the allotted one, with the chance
    of each. None if the college is not in the official lists."""
    history = await load_history(db, community)
    reader = ListReader(history)
    found = reader.colleges(allotted_college)
    if not found:
        return None
    code = found[0][0]
    offered = list(reader.offered[code].values())
    current, _ = reader.branches(code, allotted_branch)
    wanted = {
        s.branch_code
        for b in target_branches or []
        for s in reader.branches(code, b)[0]
    }
    now = _seat_row(history, current[0], student_cutoff) if current else None
    rows = [
        _seat_row(history, s, student_cutoff)
        for s in offered
        if s not in current and (not wanted or s.branch_code in wanted)
    ]
    floor = (now["closing"] if now else None) or 0
    rows = [
        r for r in rows if r["label"] != NO_ESTIMATE and (r["closing"] or 0) > floor
    ]
    rows.sort(key=lambda r: r["closing"])
    return {
        "college_name": _short_name(offered[0].college_name),
        "branch": current[0].branch_name if current else allotted_branch,
        "cutoff": student_cutoff,
        "community": community.upper(),
        "targets": rows[:6],
    }


def format_upward_movement_text(sim: dict[str, Any] | None) -> str:
    if sim is None:
        return (
            "This college is not in the official cutoff lists, so no chance can be "
            f"given.\n\n*Your options:*\n{OPTIONS_TEXT}"
        )
    lines = [
        f"*Upward movement from {sim['college_name']}, {sim['branch']}*",
        f"Cutoff {sim['cutoff']:g}, {sim['community']}",
        "",
        "*Harder seats in the same college:*",
    ]
    lines += [f"• {_line(r, sim['cutoff'])}" for r in sim["targets"]] or [
        "• None closed higher than this seat."
    ]
    return "\n".join([*lines, NOTE, "", "*Your options:*", OPTIONS_TEXT])
