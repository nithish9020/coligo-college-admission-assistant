"""Build the TNEA 2023-2025 cutoff tables and RAG documents.

Source: data/tnea_<year>_raw.txt, copied by the project author on 2026-12-12.
Each record is 10 non-empty lines: college (code), branch, branch code, then
OC BC MBC SC BCM SCA ST (order from the header screenshot supplied with the
2025 list). Not checked against official TNEA data.

"TNEA <year>" is the counselling year: TNEA 2024 is admission year 2024-25.

College and branch names are spelled differently from year to year, so every
year uses the spelling of the latest year that has the same code.

Writes, per year
  data/tnea_<year>_table.csv    one row per branch: loaded into tnea_cutoffs
                                and used for checking by hand
  data/tnea_<year>_cutoffs.txt  text document ingested for RAG
"""

import csv
import re
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
YEARS = (2025, 2024, 2023)  # latest first
SOURCE_ORDER = ["OC", "BC", "MBC", "SC", "BCM", "SCA", "ST"]
COMMUNITIES = ["OC", "BC", "BCM", "MBC", "SC", "SCA", "ST"]
# Records that were cut short when copied: (year, college code, branch code).
# Left out, because the missing marks are unknown rather than "not available".
TRUNCATED = {(2024, "2710", "AD")}
# The chunker overlaps windows by 50 words, so a record of at most 50 words is
# always complete in at least one chunk.
MAX_RECORD_WORDS = 50

HEAD_RE = re.compile(r"^(.*?)\s*\((\d{1,4})\)$")
MARK_RE = re.compile(r"-|\d+(\.\d+)?")


def parse(text: str, year: int) -> list[dict]:
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    heads = [i for i, x in enumerate(lines) if HEAD_RE.match(x)]
    # "(SS)" etc. never match HEAD_RE: it needs digits only in the brackets
    if not heads or heads[0] != 0:
        raise SystemExit(f"{year}: file does not start with a college line")
    out = []
    for start, end in zip(heads, [*heads[1:], len(lines)], strict=True):
        head = HEAD_RE.match(lines[start])
        branch, code, *marks = lines[start + 1 : end]
        if (year, head[2], code) in TRUNCATED and len(marks) < 7:
            print(f"{year}: left out truncated record {head[2]}/{code}: {marks}")
            continue
        if (
            len(marks) != 7
            or not re.fullmatch(r"[A-Z0-9]{2}", code)
            or not all(MARK_RE.fullmatch(m) for m in marks)
        ):
            raise SystemExit(f"{year}: bad record: {lines[start:end]}")
        values = {
            c: None if m == "-" else float(m)
            for c, m in zip(SOURCE_ORDER, marks, strict=True)
        }
        if any(v is not None and not 0 < v <= 200 for v in values.values()):
            raise SystemExit(f"{year}: mark out of range: {lines[start:end]}")
        out.append(
            {
                "record": len(out) + 1,
                "year": f"TNEA {year}",
                "college_code": head[2],
                "college_name": " ".join(head[1].split()),
                # source typo, corrected so that searches for "business" match
                "branch_name": " ".join(branch.split()).replace(
                    "BUSSINESS", "BUSINESS"
                ),
                "branch_code": code,
                "values": values,
            }
        )
    keys = {(r["college_code"], r["branch_code"]) for r in out}
    if len(keys) != len(out):
        raise SystemExit(f"{year}: duplicate college/branch record")
    return out


def record_text(r: dict, group_blanks: bool = False) -> str:
    """One sentence per branch. group_blanks names the blank communities once."""
    marks = ", ".join(
        f"{c} {'not available' if v is None else f'{v:g}'}"
        for c, v in ((c, r["values"][c]) for c in COMMUNITIES)
        if not (group_blanks and v is None)
    )
    if group_blanks:
        blank = "/".join(c for c in COMMUNITIES if r["values"][c] is None)
        marks += f", {blank} not available"
    text = (
        f"{r['college_name']} (TNEA code {r['college_code']}), "
        f"{r['branch_name']}: {r['year']} closing cutoff {marks}."
    )
    if len(text.split()) > MAX_RECORD_WORDS and not group_blanks:
        return record_text(r, group_blanks=True)
    return text


def write_year(year: int, records: list[dict]) -> None:
    longest = max(len(record_text(r).split()) for r in records)
    if longest > MAX_RECORD_WORDS:
        raise SystemExit(f"{year}: a record has {longest} words; chunks could split it")
    ordered = sorted(records, key=lambda r: (int(r["college_code"]), r["record"]))
    path = DATA / f"tnea_{year}_table.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            ["college_code", "college_name", "branch_code", "branch_name"]
            + ["academic_year", *COMMUNITIES]
            + ["source_record", "checked_ok", "checked_by", "comment"]
        )
        for r in ordered:
            marks = [r["values"][c] for c in COMMUNITIES]
            w.writerow(
                [r["college_code"], r["college_name"], r["branch_code"]]
                + [r["branch_name"], r["year"]]
                + ["" if v is None else f"{v:g}" for v in marks]
                + [r["record"], "", "", ""]
            )
    (DATA / f"tnea_{year}_cutoffs.txt").write_text(
        "\n".join(record_text(r) for r in ordered) + "\n", encoding="utf-8"
    )
    filled = sum(v is not None for r in records for v in r["values"].values())
    print(
        f"{year}: {len(records)} branches, "
        f"{len({r['college_code'] for r in records})} colleges, "
        f"{len(records) * 7} cells ({filled} filled), longest record {longest} words"
    )


def main() -> None:
    by_year = {
        y: parse((DATA / f"tnea_{y}_raw.txt").read_text(encoding="utf-8"), y)
        for y in YEARS
    }
    college: dict[str, str] = {}
    branch: dict[str, str] = {}
    for y in YEARS:
        for r in by_year[y]:
            college.setdefault(r["college_code"], r["college_name"])
            branch.setdefault(r["branch_code"], r["branch_name"])
    for y in YEARS:
        for r in by_year[y]:
            r["college_name"] = college[r["college_code"]]
            r["branch_name"] = branch[r["branch_code"]]
        write_year(y, by_year[y])


if __name__ == "__main__":
    main()
