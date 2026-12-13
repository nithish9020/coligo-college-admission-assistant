"""Turn the three official TNEA PDFs into clean text for the document search.

  data/2_Information_Brochure_2026.pdf   -> data/tnea_2026_brochure.txt
  data/TNEA_Tentative_Schedule_2026.pdf  -> data/tnea_2026_schedule.txt
  data/first_generation_scholarship.pdf  -> data/tnea_fee_concessions.txt

Wording and numbers are copied from the PDFs. Left out on purpose:
  * brochure pages 16-21: blank certificate forms, no information in them;
  * the Tamil copy of the schedule: its font does not extract as readable text
    and it repeats the English page;
  * the sample certificates in the scholarship PDF: they show the names,
    addresses and family income of real students.
The round tables lose their column headings when extracted, so each row is
written as a sentence with the heading next to its value.
"""

import re
from pathlib import Path

from pypdf import PdfReader

DATA = Path(__file__).resolve().parents[1] / "data"
BROCHURE_PAGES = [*range(2, 16), *range(22, 39)]  # 1-based PDF pages
ROUND_TABLES = {
    4: ("general counselling, academic", "general rank"),
    5: (
        "general counselling, government school 7.5% category, academic",
        "government general rank",
    ),
    6: ("general counselling, vocational", "vocational general rank"),
    7: (
        "general counselling, government school 7.5% category, vocational",
        "government vocational general rank",
    ),
}
DATE = r"\d{2}\.\d{2}\.\d{4}"
ROUND_RE = re.compile(rf"ROUND (\d) ([\d.]+) ([\d.]+) (\d+) (\d+) ((?:{DATE}\s*){{9}})")


def tidy(text: str) -> str:
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def page_text(reader: PdfReader, number: int) -> str:
    return tidy(reader.pages[number - 1].extract_text() or "")


def brochure() -> str:
    reader = PdfReader(str(DATA / "2_Information_Brochure_2026.pdf"))
    parts = ["TNEA 2026 Information Brochure (Directorate of Technical Education)."]
    for n in BROCHURE_PAGES:
        # the first line of a page is its printed page number
        parts.append(re.sub(r"\A\d{1,2}(?:\n|\s)", "", page_text(reader, n)))
    return "\n".join(parts) + "\n"


def round_sentences(text: str, name: str, rank: str) -> list[str]:
    out = []
    for m in ROUND_RE.finditer(" ".join(text.split())):
        number, high, low, first, last, dates = m.groups()
        d = re.findall(DATE, dates)
        out.append(
            f"TNEA 2026 {name}, Round {number}: aggregate mark {high} to {low}, "
            f"{rank} {first} to {last}. Choice filling {d[0]} (10.00 AM) to {d[1]} "
            f"(5.00 PM). Release of tentative allotment {d[2]} (10.00 AM). "
            f"Tentative allotment confirmation {d[3]} (10.00 AM) to {d[4]} (5.00 PM). "
            f"Release of provisional allotment for Accept and Join candidates and "
            f"tentative allotment for Accept and Upward candidates {d[5]} (10.00 AM). "
            f"Joining college (Accept and Join) or reporting to the TNEA Facilitation "
            f"Center (Accept and Upward) {d[6]} (10.00 AM) to {d[7]} (5.00 PM). "
            f"Release of provisional allotment for upward opted candidates {d[8]} "
            f"(10.00 AM)."
        )
    return out


def schedule() -> str:
    reader = PdfReader(str(DATA / "TNEA_Tentative_Schedule_2026.pdf"))
    parts = [
        "TNEA 2026 tentative schedule (dates subject to approval from AICTE).",
        page_text(reader, 1),
        page_text(reader, 3),
    ]
    for n, (name, rank) in ROUND_TABLES.items():
        rows = round_sentences(page_text(reader, n), name, rank)
        if len(rows) != (3 if n < 6 else 1):
            raise SystemExit(f"schedule page {n}: {len(rows)} rounds found")
        parts += rows
    return "\n".join(parts) + "\n"


def between(text: str, start: str, end: str) -> str:
    i = text.index(start)
    return text[i : text.index(end, i) + len(end)]


def concessions() -> str:
    reader = PdfReader(str(DATA / "first_generation_scholarship.pdf"))
    text = " ".join(" ".join((p.extract_text() or "").split()) for p in reader.pages)
    return (
        "\n".join(
            [
                between(
                    text,
                    "First Generation Graduate Scholarship Scheme",
                    "not eligible for such concession.",
                ),
                "First graduate concession, joint declaration form. "
                + between(
                    text, "I hereby solemnly and sincerely affirm", "availed by me."
                ),
                between(
                    text,
                    "Post Matric Scholarship Scheme",
                    "colleges where they get admitted.",
                ),
            ]
        )
        + "\n"
    )


def main() -> None:
    for name, build in {
        "tnea_2026_brochure.txt": brochure,
        "tnea_2026_schedule.txt": schedule,
        "tnea_fee_concessions.txt": concessions,
    }.items():
        text = build()
        (DATA / name).write_text(text, encoding="utf-8")
        print(f"{name}: {len(text.split())} words")


if __name__ == "__main__":
    main()
