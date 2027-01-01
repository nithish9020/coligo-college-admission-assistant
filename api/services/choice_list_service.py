"""The student's own draft choice list, as a message and as a PDF."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from api.core.logging import get_logger
from api.services.choice_review import _share, _short_name
from api.services.cutoff_service import generate_choice_filling_recommendations

logger = get_logger(__name__)

# (tier, its name for students, how many to list)
TIERS = (("ambitious", "Ambitious", 3), ("target", "Target", 5), ("safe", "Safe", 4))
ENOUGH = 6


async def draft_choices(
    db: AsyncSession,
    cutoff: float,
    community: str,
    branches: list[str] | None = None,
    colleges: list[str] | None = None,
    district: str | None = None,
) -> list[dict[str, Any]]:
    """Up to 12 seats, hardest first. Wishes are widened if too few seats fit."""
    rows: list[dict[str, Any]] = []
    for wish in (
        (branches, colleges, district),
        (branches, None, district),
        (None, None, None),
    ):
        recs = await generate_choice_filling_recommendations(
            db, cutoff, community, *wish
        )
        rows = [
            {**seat, "tier": name}
            for tier, name, most in TIERS
            for seat in sorted(recs[tier][:most], key=lambda r: -r["cutoff_mark"])
        ]
        if len(rows) >= ENOUGH:
            break
    return rows


async def generate_tnea_choice_list(
    db: AsyncSession,
    cutoff: float,
    community: str = "BC",
    preferred_branches: list[str] | None = None,
    preferred_colleges: list[str] | None = None,
) -> str:
    comm = (community or "BC").upper()
    rows = await draft_choices(db, cutoff, comm, preferred_branches, preferred_colleges)
    lines = ["*Your draft choice list*", "", f"Cutoff {cutoff:g}, {comm}"]
    tier = ""
    for n, r in enumerate(rows, start=1):
        if r["tier"] != tier:
            tier = r["tier"]
            lines += ["", f"*{tier}*"]
        lines.append(
            f"{n}. {_short_name(r['college_name'])} ({r['college_code']}), "
            f"{r['branch_name']}\n"
            f"   Closed at {r['cutoff_mark']:g} in {r['year']}. {_share(r)}"
        )
    if not rows:
        lines += ["", "No seat in the official lists is close to this mark."]
    lines += [
        "",
        "Put the seats you want most at the top. The chances are estimates from "
        "the official lists of 2023 to 2025, not a guarantee.",
    ]
    logger.info("choice_list_generated", community=comm, choices=len(rows))
    return "\n".join(lines)


async def generate_choice_sheet_file(
    db: AsyncSession,
    cutoff: float,
    community: str = "BC",
    preferred_branches: list[str] | None = None,
    preferred_colleges: list[str] | None = None,
    district: str | None = None,
    session_key: str = "",
) -> tuple[str, str]:
    """(path of the PDF, its public address)."""
    from api.services.pdf_generator import generate_tnea_choice_sheet_pdf

    comm = (community or "BC").upper()
    return generate_tnea_choice_sheet_pdf(
        cutoff=cutoff,
        community=comm,
        choices=await draft_choices(
            db, cutoff, comm, preferred_branches, preferred_colleges, district
        ),
        session_key=session_key,
    )
