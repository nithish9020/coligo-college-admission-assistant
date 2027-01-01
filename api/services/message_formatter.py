import re
from typing import List, Optional

GREETINGS = {
    "hi",
    "hello",
    "hey",
    "namaste",
    "vanakkam",
    "good morning",
    "good evening",
    "start",
    "help",
}


def is_greeting(text: str) -> bool:
    """Check if the student's message is a simple greeting."""
    cleaned = text.strip().lower()
    return cleaned in GREETINGS or any(cleaned.startswith(g + " ") for g in GREETINGS)


def get_welcome_message() -> str:
    """Return a warm, customizable WhatsApp welcome menu."""
    return (
        "*Hey there! Welcome to Coligo Admission Guide!*\n\n"
        "I'm your senior peer guide for Tamil Nadu Engineering Admissions (TNEA).\n"
        "I can help you explore courses, check cutoff marks, fees, and campus facilities!\n\n"
        "*What would you like to check today?*\n"
        "• Type *Cutoff for ECE* (or your branch)\n"
        "• Type *Maths 90, Physics 85, Chemistry 80* to calculate your TNEA cutoff\n"
        "• Type *Fee Structure* to view college fees\n"
        "• Type *Courses Offered* to explore branches"
    )


def get_course_list_menu_sections() -> List[dict]:
    """Structure sections for Meta WhatsApp List Selection Menus."""
    return [
        {
            "title": "Computer Science & IT",
            "rows": [
                {
                    "id": "cse_info",
                    "title": "B.E. Computer Science",
                    "description": "CSE intake, cutoffs, and placements",
                },
                {
                    "id": "it_info",
                    "title": "B.Tech Information Tech",
                    "description": "IT curriculum and career paths",
                },
                {
                    "id": "aids_info",
                    "title": "B.Tech AI & Data Science",
                    "description": "Artificial Intelligence & ML specializations",
                },
            ],
        },
        {
            "title": "Electrical & Electronics",
            "rows": [
                {
                    "id": "ece_info",
                    "title": "B.E. Electronics & Comm",
                    "description": "ECE core circuits and embedded systems",
                },
                {
                    "id": "eee_info",
                    "title": "B.E. Electrical & Electronics",
                    "description": "EEE power systems and automation",
                },
            ],
        },
        {
            "title": "Mechanical & Civil",
            "rows": [
                {
                    "id": "mech_info",
                    "title": "B.E. Mechanical Engg",
                    "description": "Robotics, CAD, and manufacturing",
                },
                {
                    "id": "civil_info",
                    "title": "B.E. Civil Engineering",
                    "description": "Structural and environmental engineering",
                },
            ],
        },
    ]


def get_college_list_menu_sections() -> List[dict]:
    """Structure college selection sections for WhatsApp List Menus."""
    return [
        {
            "title": "Coimbatore Autonomous",
            "rows": [
                {
                    "id": "col_skcet",
                    "title": "SKCET (Code: 2718)",
                    "description": "Sri Krishna College of Engg, Kuniamuthur",
                },
                {
                    "id": "col_psg",
                    "title": "PSG Tech (Code: 2006)",
                    "description": "PSG College of Technology, Peelamedu",
                },
                {
                    "id": "col_cit",
                    "title": "CIT (Code: 2007)",
                    "description": "Coimbatore Institute of Technology",
                },
                {
                    "id": "col_kct",
                    "title": "Kumaraguru (Code: 2712)",
                    "description": "Kumaraguru College of Tech, Saravanampatti",
                },
                {
                    "id": "col_gct",
                    "title": "GCT (Code: 2005)",
                    "description": "Govt College of Technology, Coimbatore",
                },
            ],
        },
        {
            "title": "Premier Chennai Colleges",
            "rows": [
                {
                    "id": "col_ceg",
                    "title": "CEG Anna Univ (Code: 0001)",
                    "description": "College of Engg Guindy, Chennai",
                },
                {
                    "id": "col_mit",
                    "title": "MIT Anna Univ (Code: 0004)",
                    "description": "Madras Institute of Tech, Chromepet",
                },
                {
                    "id": "col_ssn",
                    "title": "SSN (Code: 1315)",
                    "description": "SSN College of Engineering, Kalavakkam",
                },
            ],
        },
    ]


def calculate_tnea_cutoff(text: str) -> Optional[float]:
    """TNEA cutoff out of 200 from a student message, or None.

    Thin wrapper kept for existing callers: delegates to the single parser in
    api.services.agent.math_evaluator (Maths + Physics/2 + Chemistry/2, or a
    directly stated cutoff).
    """
    from api.services.agent.math_evaluator import cutoff_from_text

    return cutoff_from_text(text)


def convert_markdown_tables_to_whatsapp(text: str) -> str:
    """Convert Markdown tables (| col1 | col2 |) into clean, mobile-friendly WhatsApp card blocks.

    WhatsApp cannot render Markdown tables. Tables render with broken vertical
    pipes (|) and awkward line wrapping on mobile screens. This function converts
    tables into structured, mobile-native bullet cards.
    """
    lines = text.split("\n")
    output_lines: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        # Check if line looks like table header (contains | and next line is markdown table divider)
        if (
            "|" in line
            and i + 1 < len(lines)
            and re.match(r"^\s*\|?\s*[-:]+[-| :]*\|?\s*$", lines[i + 1])
        ):
            header_cells = [c.strip() for c in line.strip().strip("|").split("|")]
            i += 2  # Skip header and divider

            rows: list[list[str]] = []
            while (
                i < len(lines)
                and "|" in lines[i]
                and not lines[i].strip().startswith("```")
            ):
                row_cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.match(r"^[-:]+$", c) for c in row_cells if c):
                    rows.append(row_cells)
                i += 1

            if not rows:
                continue

            h0_clean = header_cells[0].strip("*_# ")
            is_index_col = h0_clean.lower() in ("", "#", "no", "s.no", "sl.no", "sno")
            has_tier = any("tier" in h.lower() for h in header_cells)

            # Case 1: 2-column key-value table (e.g. Profile Summary, Detail/Info)
            if len(header_cells) == 2:
                for row in rows:
                    if len(row) >= 2:
                        k = row[0].strip("*_")
                        v = row[1].strip("*_")
                        output_lines.append(f"• *{k}*: {v}")
                    elif len(row) == 1:
                        output_lines.append(f"• {row[0].strip('*_')}")
                output_lines.append("")

            # Case 2: 3+ columns with index (#) as first column
            elif is_index_col and len(header_cells) >= 3:
                for row in rows:
                    if len(row) >= 3:
                        title = row[1].strip("*_")
                        val = row[2].strip("*_")
                        extras = [
                            f"{header_cells[j].strip('*_')}: {row[j].strip('*_')}"
                            for j in range(3, len(row))
                            if j < len(header_cells) and row[j]
                        ]
                        extra_str = f" ({', '.join(extras)})" if extras else ""
                        output_lines.append(f"• *{title}*: *{val}*{extra_str}")
                    elif len(row) >= 2:
                        output_lines.append(f"• *{row[1].strip('*_')}*")
                output_lines.append("")

            # Case 3: 3-Tier recommendation table
            elif has_tier:
                for row in rows:
                    if len(row) >= 3:
                        tier = row[0].strip("*_")
                        col = row[1].strip("*_")
                        branch = row[2].strip("*_") if len(row) > 2 else ""
                        cutoff = row[3].strip("*_") if len(row) > 3 else ""
                        output_lines.append(f"• *{tier}* – *{col}*")
                        if branch:
                            output_lines.append(f"  - *Branch:* {branch}")
                        if cutoff:
                            output_lines.append(f"  - *Cutoff:* {cutoff}")
                    else:
                        output_lines.append(
                            f"• {' | '.join(c.strip('*_') for c in row)}"
                        )
                output_lines.append("")

            # Case 4: General multi-column table (e.g. College comparison)
            else:
                for row in rows:
                    if not row or not any(row):
                        continue
                    first_col = row[0].strip("*_")
                    output_lines.append(f"*{first_col}*")
                    for j in range(1, len(row)):
                        if j < len(header_cells) and row[j]:
                            h_label = header_cells[j].strip("*_")
                            v_clean = row[j].strip("*_")
                            output_lines.append(f"  • *{h_label}:* {v_clean}")
                output_lines.append("")
        else:
            output_lines.append(line)
            i += 1

    return "\n".join(output_lines)


EMOJI_PATTERN = re.compile(
    r"[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]|[\u3030\u303d]|[\u2190-\u21ff]"
)


def strip_emojis(text: str) -> str:
    """Strip all emojis from message text."""
    return EMOJI_PATTERN.sub("", text)


def format_whatsapp_response(query: str, answer: str, sources: List[str]) -> str:
    """Dynamically enhance WhatsApp response formatting based on query intent.

    Applies WhatsApp rich text styling (bold headers, bullet styling, and source tags).
    """
    cleaned_answer = strip_emojis(answer.strip())

    # 0. Convert any Markdown tables to clean mobile-native WhatsApp cards
    cleaned_answer = convert_markdown_tables_to_whatsapp(cleaned_answer)

    # Convert markdown double asterisks (**text**) to WhatsApp single asterisks (*text*)
    cleaned_answer = re.sub(r"\*\*(.*?)\*\*", r"*\1*", cleaned_answer)
    # Collapse multiple consecutive asterisks (e.g. ***text***) to single asterisks
    cleaned_answer = re.sub(r"\*{2,}", "*", cleaned_answer)

    lower_query = query.lower()

    # 1. Automatic Cutoff Calculation if student typed marks
    calculated_cutoff = calculate_tnea_cutoff(query)
    if calculated_cutoff is not None:
        calc_header = f"*Calculated TNEA Cutoff*: *{calculated_cutoff} / 200*\n\n"
        cleaned_answer = calc_header + cleaned_answer

    # 1b. Comparative Analysis Formatting
    elif any(
        k in lower_query for k in ("compare", "versus", "vs", "difference", "better")
    ):
        if "*Branch & Cutoff Comparative Analysis*" not in cleaned_answer:
            cleaned_answer = (
                f"*Branch & Cutoff Comparative Analysis*\n\n{cleaned_answer}"
            )

    # 2. Format Cutoff Query Responses
    elif any(k in lower_query for k in ("cutoff", "cut-off", "mark", "marks", "rank")):
        if ("tnea" in lower_query or "mark" in lower_query) and not any(
            neg in cleaned_answer.lower()
            for neg in ("don't have", "not available", "missing", "sorry")
        ):
            hint = "\n\n*TNEA Cutoff Formula*: `Maths + (Physics / 2) + (Chemistry / 2)` (Max 200)"
            if "TNEA Cutoff Formula" not in cleaned_answer:
                cleaned_answer += hint

    # 3. Format Fee Query Responses (only if answer is actually about fees)
    elif any(
        k in lower_query for k in ("fee", "fees", "tuition", "hostel")
    ) and not any(c in cleaned_answer for c in ("Cutoff", "cutoff")):
        if "*Fee Structure & Details*" not in cleaned_answer:
            cleaned_answer = f"*Fee Structure & Details*\n\n{cleaned_answer}"

    # 4. Format Location / Travel Queries
    elif any(
        k in lower_query
        for k in ("location", "where", "address", "reach", "bus", "direction")
    ):
        if "*Campus Location & Transportation*" not in cleaned_answer:
            cleaned_answer = f"*Campus Location & Transportation*\n\n{cleaned_answer}"

    # 5. Format Course / Branch Queries
    elif any(
        k in lower_query
        for k in ("course", "branch", "cse", "ece", "mech", "eee", "it", "aids")
    ):
        if "*Academic Branch Details*" not in cleaned_answer:
            cleaned_answer = f"*Academic Branch Details*\n\n{cleaned_answer}"

    return strip_emojis(cleaned_answer)


def compare_with_closing_mark(mark: float, closing: float) -> str:
    """Where a mark stands against a closing mark. A fact, not a chance."""
    gap = round(mark - closing, 2)
    if gap == 0:
        return "the same as the closing mark"
    return f"{abs(gap):g} {'above' if gap > 0 else 'below'} the closing mark"


def card_followups(cards: dict[str, dict]) -> list[str]:
    """What to ask next after a card. Empty if there is no card."""
    if "cost" in cards:
        return [*cards["cost"]["ask"], "Show the counselling calendar"][:3]
    if "compare" in cards:
        # Only a college whose fees are known can be worked out.
        cost = [
            f"What will 4 years at {c['name']} cost me with hostel?"
            for c in cards["compare"]["colleges"]
            if any(f["topic"] == "Fees" for f in c["facts"])
        ]
        return [
            *cost[:1],
            "What help can I get with the fees?",
            "Show the counselling calendar",
        ]
    if "seats" in cards:
        several = len({r["college_code"] for r in cards["seats"]["rows"]}) > 1
        return [
            "Compare the first two colleges"
            if several
            else "Which other colleges can I get?",
            "What help can I get with the fees?",
            "Make my choice list as a PDF",
        ]
    if "calendar" in cards or "file" in cards:
        return [
            "How does upward movement work?",
            "What documents do I need for TNEA?",
            "What help can I get with the fees?",
        ]
    return []


def get_suggested_followups(query: str, answer: str) -> list[str]:
    """Generate 3 contextual follow-up questions tailored to student interest."""
    lowered = f"{query} {answer}".lower()

    if any(k in lowered for k in ("cutoff", "mark", "rank", "admission chance")):
        return [
            "Which colleges can I get?",
            "What help can I get with the fees?",
            "Show the counselling calendar",
        ]
    if any(k in lowered for k in ("fee", "fees", "tuition", "cost", "scholarship")):
        return [
            "What are the cutoff marks required?",
            "Are government scholarships available?",
            "What is the average placement salary package?",
        ]
    if any(
        k in lowered for k in ("placement", "salary", "package", "recruiter", "company")
    ):
        return [
            "What is the closing cutoff for CSE and IT?",
            "Which companies offer internships?",
            "Download college brochure",
        ]
    if any(
        k in lowered for k in ("hostel", "room", "food", "transport", "bus", "campus")
    ):
        return [
            "What are the hostel fees per year?",
            "What is the fee structure for courses?",
            "Check my admission cutoff eligibility",
        ]
    return [
        "Check my TNEA cutoff eligibility",
        "Compare top engineering colleges",
        "What are the most popular branches?",
    ]


def is_brochure_query(text: str) -> bool:
    """Return True if student query requests a brochure or prospectus."""
    cleaned = text.strip().lower()
    return any(
        k in cleaned
        for k in (
            "brochure",
            "prospectus",
            "handbook",
            "booklet",
            "pdf",
            "btn_brochure",
            "download brochure",
            "send brochure",
        )
    )
