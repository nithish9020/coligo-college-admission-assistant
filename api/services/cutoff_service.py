import os
import re
from datetime import date
from typing import Any, List

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.logging import get_logger
from api.models.cutoff import TNEACutoff

logger = get_logger(__name__)

# Branch search mapping for user query terms to full department names
BRANCH_KEYWORD_PATTERNS = {
    "cse": ["computer science", "cse"],
    "ece": ["electronics and communication", "ece"],
    "it": ["information technology", " it"],
    "aids": ["artificial intelligence", "data science", "aids", "ai & ds"],
    "aiml": ["machine learning", "aiml", "ai & ml"],
    "eee": ["electrical and electronics", "eee"],
    "mech": ["mechanical", "mech"],
    "civil": ["civil"],
    "csbs": ["business system", "csbs"],
    "biotech": ["biotechnology", "biotech"],
    "bme": ["biomedical", "bme"],
}

# District search mapping for regional college filtering
DISTRICT_KEYWORD_PATTERNS: dict[str, list[str]] = {
    "coimbatore": [
        "coimbatore",
        "cbe",
        "kovai",
        "pollachi",
        "peelamedu",
        "kuniamuthur",
        "saravanampatti",
        "sulur",
        "neelambur",
    ],
    "chennai": [
        "chennai",
        "guindy",
        "chromepet",
        "kalavakkam",
        "kancheepuram",
    ],
    "erode": ["erode", "sathyamangalam", "perundurai", "sathy"],
    "salem": ["salem"],
    "madurai": ["madurai", "thiruparankundram"],
    "trichy": ["trichy", "tiruchirappalli"],
}


# Markers used for blank cells in the structured cutoff file.
BLANK_CUTOFF_MARKERS = {"", "—", "–", "-", "na", "n/a", "nil", "none"}
NO_ADMISSION_TEXT = "not available"


class _Unparseable:
    pass


UNPARSEABLE = _Unparseable()


def parse_cutoff_value(val_str: str) -> float | None | _Unparseable:
    """'198.5' -> 198.5; '—' / 'NA' / '' -> None (blank cell); junk -> UNPARSEABLE."""
    cleaned = val_str.strip()
    if cleaned.lower() in BLANK_CUTOFF_MARKERS:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return UNPARSEABLE


def format_cutoff_value(value: float | None, community: str) -> str:
    """'191.5', or 'not available for ST (no closing cutoff recorded)' if blank."""
    if value is None:
        return f"{NO_ADMISSION_TEXT} for {community} (no closing cutoff recorded)"
    return f"{value:g}"


_YEAR_LABEL_RE = re.compile(r"^(\d{4}-\d{2}(\d{2})?|TNEA \d{4})$")


def year_label(academic_year: str | None) -> str:
    """' (2024-25)' when the row carries a real academic year, else ''.

    The historical seed labels every row "2024" without a source, so only a
    'YYYY-YY' / 'YYYY-YYYY' / 'TNEA YYYY' value (as in the seed CSV) is shown.
    """
    if academic_year and _YEAR_LABEL_RE.match(academic_year):
        return f" ({academic_year})"
    return ""


def cutoff_year(year: int) -> str:
    """Counselling year 2024 -> the academic_year value "TNEA 2024"."""
    return f"TNEA {year}"


_QUERY_YEAR_RE = re.compile(r"\b(20\d{2})(?:\s*[-/–]\s*(?:20)?\d{2})?\b")


def years_in_text(text: str | None) -> list[int]:
    """Counselling years named in a question; "2024-25" is TNEA 2024.

    Numbers below 2015 are college codes (2006 is PSG Tech), not years.
    """
    found = {int(m.group(1)) for m in _QUERY_YEAR_RE.finditer(text or "")}
    return sorted(y for y in found if 2015 <= y <= 2035)


def today_line() -> str:
    """Date for the prompts: models otherwise assume the year they were trained in."""
    return (
        f"Today's date is {date.today():%d %B %Y}. "
        "TNEA counselling of all past years is complete.\n\n"
    )


async def loaded_years(db: AsyncSession) -> list[str]:
    """academic_year values in tnea_cutoffs, latest first."""
    rows = await db.execute(select(TNEACutoff.academic_year).distinct())
    return sorted(rows.scalars().all(), reverse=True)


def year_condition(years: list[int] | None = None) -> Any:
    """SQL condition for the given counselling years, or the latest one loaded.

    Cutoffs of different years must never be mixed without saying so, so every
    query on tnea_cutoffs uses this.
    """
    if years:
        return TNEACutoff.academic_year.in_([cutoff_year(y) for y in years])
    latest = select(func.max(TNEACutoff.academic_year)).scalar_subquery()
    return TNEACutoff.academic_year == latest


SEED_COMMUNITIES = ("OC", "BC", "BCM", "MBC", "SC", "SCA", "ST")


def parse_seed_csv(path: str) -> list[TNEACutoff]:
    """Rows of the cutoff table CSV (scripts/build_cutoff_data.py).

    One line per college-branch with a column per community; an empty cell
    becomes a row with cutoff_mark NULL.
    """
    import csv

    records: list[TNEACutoff] = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            for community in SEED_COMMUNITIES:
                mark = row[community].strip()
                records.append(
                    TNEACutoff(
                        college_code=row["college_code"],
                        college_name=row["college_name"],
                        branch_code=row["branch_code"],
                        branch_name=row["branch_name"],
                        community=community,
                        cutoff_mark=float(mark) if mark else None,
                        round_no=None,
                        academic_year=row["academic_year"],
                    )
                )
    return records


def parse_seed_block(block: str) -> list[TNEACutoff]:
    """One 'College / Branch / TNEA Closing Cutoffs' block -> TNEACutoff rows.

    Blank cells ("—") become rows with cutoff_mark NULL instead of being
    dropped, so tools can say "no admission recorded for <community>".
    """
    block = block.strip()
    college_match = re.search(
        r"College:\s*(.*?)(?:\s*\(TNEA Code:\s*(\w+)\))?$", block, re.MULTILINE
    )
    branch_match = re.search(r"Branch:\s*(.*)", block)
    cutoffs_match = re.search(r"TNEA Closing Cutoffs:\s*(.*)", block)
    if not block or not college_match or not branch_match or not cutoffs_match:
        return []

    college_name = college_match.group(1).strip()
    college_code = college_match.group(2).strip() if college_match.group(2) else ""
    branch_name = branch_match.group(1).strip()

    records: list[TNEACutoff] = []
    # Community cutoffs: "OC: 199.5 | BC: 198.5 | ... | ST: —"
    for pair in cutoffs_match.group(1).strip().split("|"):
        if ":" not in pair:
            continue
        comm, val_str = pair.split(":", 1)
        val = parse_cutoff_value(val_str)
        if isinstance(val, _Unparseable):
            continue
        records.append(
            TNEACutoff(
                college_code=college_code,
                college_name=college_name,
                branch_code="",
                branch_name=branch_name,
                community=comm.strip().upper(),
                cutoff_mark=val,
                round_no=1,
                academic_year="2024",
            )
        )
    return records


def _read_seed_files(paths: list[str]) -> list[TNEACutoff]:
    records: list[TNEACutoff] = []
    for path in paths:
        if path.endswith(".csv"):
            records.extend(parse_seed_csv(path))
        else:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            for block in content.split("---"):
                records.extend(parse_seed_block(block))
    return records


async def seed_cutoffs_from_file(
    db: AsyncSession,
    filepath: str | None = None,
    force: bool = False,
) -> int:
    """Populate tnea_cutoffs table from structured text data if not already present.

    force=True deletes all existing rows first (e.g. to pick up blank cells,
    which older seeds dropped). filepath defaults to settings.CUTOFF_SEED_FILE
    and may name several files separated by commas; a .csv file is read with
    parse_seed_csv (academic_year, blank cells).

    Without force, a table that already has "TNEA YYYY" rows only receives the
    years it does not have yet. A table with any other rows is left alone.
    Returns the number of rows inserted, or the existing count if none were.
    """
    from api.core.config import settings

    paths = [
        p.strip()
        for p in (filepath or settings.CUTOFF_SEED_FILE).split(",")
        if p.strip()
    ]
    missing = [p for p in paths if not os.path.exists(p)]
    if force:
        if missing or not paths:
            logger.warning("cutoff_seed_file_not_found", path=missing)
            return 0
        await db.execute(delete(TNEACutoff))
        await db.flush()
    count_stmt = select(func.count(TNEACutoff.id))
    existing_count = (await db.execute(count_stmt)).scalar() or 0
    have_years = set(
        (await db.execute(select(TNEACutoff.academic_year).distinct())).scalars()
    )
    if any(not y.startswith("TNEA ") for y in have_years):
        logger.info("cutoffs_already_seeded", count=existing_count)
        return existing_count

    if missing:
        logger.warning("cutoff_seed_file_not_found", path=missing)
        return existing_count

    records = _read_seed_files(paths)
    if have_years:
        records = [
            r
            for r in records
            if r.academic_year.startswith("TNEA ") and r.academic_year not in have_years
        ]
        if not records:
            logger.info("cutoffs_already_seeded", count=existing_count)
            return existing_count

    inserted = 0
    for record in records:
        db.add(record)
        inserted += 1

    await db.commit()
    logger.info("cutoffs_seeded_successfully", inserted_count=inserted)
    return inserted


async def get_cutoff_records(
    db: AsyncSession,
    college: str | None = None,
    colleges: list[str] | None = None,
    branch: str | None = None,
    community: str | None = None,
    district: str | None = None,
    limit: int = 50,
    include_blank: bool = False,
    years: list[int] | None = None,
) -> List[TNEACutoff]:
    """Query cutoff records with college, branch, community, and district filters.

    years: counselling years to return; the latest loaded year if not given.

    Blank cells (cutoff_mark IS NULL) are excluded unless include_blank=True,
    so existing numeric consumers never see a None cutoff.
    """
    stmt = select(TNEACutoff).where(year_condition(years))
    if not include_blank:
        stmt = stmt.where(TNEACutoff.cutoff_mark.is_not(None))

    if colleges:
        col_conds = [
            or_(
                TNEACutoff.college_name.ilike(f"%{c}%"),
                TNEACutoff.college_code == c.strip(),
            )
            for c in colleges
            if c and c.strip()
        ]
        if col_conds:
            stmt = stmt.where(or_(*col_conds))
    elif college:
        stmt = stmt.where(
            or_(
                TNEACutoff.college_name.ilike(f"%{college}%"),
                TNEACutoff.college_code == college.strip(),
            )
        )
    if branch:
        b_lower = branch.strip().lower()
        patterns = BRANCH_KEYWORD_PATTERNS.get(b_lower, [branch])
        branch_cond = or_(*(TNEACutoff.branch_name.ilike(f"%{p}%") for p in patterns))
        stmt = stmt.where(branch_cond)
    if district:
        d_lower = district.strip().lower()
        d_patterns = DISTRICT_KEYWORD_PATTERNS.get(d_lower, [district])
        dist_cond = or_(*(TNEACutoff.college_name.ilike(f"%{p}%") for p in d_patterns))
        stmt = stmt.where(dist_cond)
    if community and community != "ALL":
        stmt = stmt.where(TNEACutoff.community == community.upper())

    stmt = stmt.order_by(TNEACutoff.cutoff_mark.desc().nulls_last()).limit(limit)
    result = await db.execute(stmt)
    return list(result.scalars().all())


def _has_any(text: str, patterns: list[str]) -> bool:
    return any(p.lower() in text.lower() for p in patterns)


async def generate_choice_filling_recommendations(
    db: AsyncSession,
    cutoff: float,
    community: str,
    branches: list[str] | None = None,
    colleges: list[str] | None = None,
    district: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Seats of the latest year in three tiers, by their chance and not by a
    fixed distance from last year's mark.

    - ambitious: Uncertain or Unlikely (or no estimate, if just above the mark)
    - target: Likely
    - safe: Very likely, in the worse of the two years as well
    """
    from api.services.chance_service import NO_ESTIMATE, load_history
    from api.services.rag_service import detect_college_keywords

    branch_terms = [
        p
        for b in branches or []
        for p in BRANCH_KEYWORD_PATTERNS.get(b.lower().strip(), [b.strip()])
    ]
    college_terms = [
        k for c in colleges or [] for k in detect_college_keywords(c) or [c.strip()]
    ]
    place = (district or "").strip().lower()
    places = DISTRICT_KEYWORD_PATTERNS.get(place, [place]) if place else []

    history = await load_history(db, community)
    tiers: dict[str, list[dict[str, Any]]] = {"ambitious": [], "target": [], "safe": []}
    for seat in history.seats.values():
        name = seat.college_name
        if (
            (branch_terms and not _has_any(seat.branch_name, branch_terms))
            or (places and not _has_any(name, places))
            or (
                college_terms
                and not _has_any(name, college_terms)
                and seat.college_code not in college_terms
            )
        ):
            continue
        chance = history.chance(seat, cutoff)
        if chance.closing is None or chance.year != history.years[-1]:
            continue
        above = round(chance.closing - cutoff, 2)
        if chance.label == NO_ESTIMATE and not 0 <= above <= 3:
            continue
        tier = {
            "Very likely": "safe",
            "Likely": "target",
            "Uncertain": "ambitious",
            "Unlikely": "ambitious",
            NO_ESTIMATE: "ambitious",
        }.get(chance.label)
        if tier is None:
            continue
        tiers[tier].append(
            {
                "college_code": seat.college_code,
                "college_name": name,
                "branch_code": seat.branch_code,
                "branch_name": seat.branch_name,
                "community": community.upper(),
                "cutoff_mark": chance.closing,
                "difference": above,
                "closing": chance.closing,
                "year": chance.year,
                "label": chance.label,
                "low": chance.low,
                "high": chance.high,
            }
        )
    # The best seats of each tier; for ambitious ones, those nearest to reach.
    tiers["ambitious"].sort(key=lambda r: (r["cutoff_mark"], r["college_code"]))
    tiers["target"].sort(key=lambda r: (-r["cutoff_mark"], r["college_code"]))
    tiers["safe"].sort(key=lambda r: (-r["cutoff_mark"], r["college_code"]))
    return {
        "ambitious": tiers["ambitious"][:8],
        "target": tiers["target"][:10],
        "safe": tiers["safe"][:8],
    }
