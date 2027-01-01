import re
from datetime import date
from typing import Optional, Tuple

from api.core.logging import get_logger
from api.services.tnea_2026 import EVENTS, ROUNDS, YEAR, indian, span
from api.services.upward_movement_simulator import OPTIONS_TEXT

logger = get_logger(__name__)

COLLEGE_CODES: dict[str, dict[str, str]] = {
    "skcet": {
        "name": "Sri Krishna College of Engineering and Technology (Autonomous)",
        "code": "2718",
        "location": "Kuniamuthur, Coimbatore",
    },
    "psg": {
        "name": "PSG College of Technology (Autonomous)",
        "code": "2006",
        "location": "Peelamedu, Coimbatore",
    },
    "psg tech": {
        "name": "PSG College of Technology (Autonomous)",
        "code": "2006",
        "location": "Peelamedu, Coimbatore",
    },
    "cit": {
        "name": "Coimbatore Institute of Technology (Autonomous)",
        "code": "2007",
        "location": "Civil Aerodrome Post, Coimbatore",
    },
    "gct": {
        "name": "Government College of Technology (Autonomous)",
        "code": "2005",
        "location": "Thadagam Road, Coimbatore",
    },
    "kct": {
        "name": "Kumaraguru College of Technology (Autonomous)",
        "code": "2712",
        "location": "Saravanampatti, Coimbatore",
    },
    "kumaraguru": {
        "name": "Kumaraguru College of Technology (Autonomous)",
        "code": "2712",
        "location": "Saravanampatti, Coimbatore",
    },
    "bannari": {
        "name": "Bannari Amman Institute of Technology (Autonomous)",
        "code": "2702",
        "location": "Sathyamangalam, Erode",
    },
    "kongu": {
        "name": "Kongu Engineering College (Autonomous)",
        "code": "2711",
        "location": "Perundurai, Erode",
    },
    "psg itech": {
        "name": "PSG Institute of Technology and Applied Research",
        "code": "2377",
        "location": "Neelambur, Coimbatore",
    },
    "tce": {
        "name": "Thiagarajar College of Engineering (Autonomous)",
        "code": "5008",
        "location": "Thiruparankundram, Madurai",
    },
}

TNEA_FORMULA_REPLY = (
    "*Official TNEA Cutoff Calculation (Out of 200 Marks):*\n\n"
    "Cutoff = *Mathematics* + (*Physics* ÷ 2) + (*Chemistry* ÷ 2)\n\n"
    "• Mathematics: Max 100 marks (weightage: 100%)\n"
    "• Physics: Max 50 marks (Score out of 100 ÷ 2)\n"
    "• Chemistry: Max 50 marks (Score out of 100 ÷ 2)\n\n"
    "*Example:*\n"
    "If you scored Maths 96, Physics 90, Chemistry 88:\n"
    "- 96 + (90 ÷ 2) + (88 ÷ 2) = 96 + 45 + 44 = *185.0 / 200.0*\n\n"
    "Simply reply with your subject marks (e.g. *Maths 95, Physics 90, Chemistry 88*) "
    "and I will calculate it and check your college chances!"
)

TNEA_DOCS_REPLY = (
    "*Official TNEA Certificate Verification Checklist:*\n\n"
    "1. *10th Standard Mark Sheet* (Proof of Date of Birth)\n"
    "2. *11th & 12th (+2) Mark Sheets / Internet Copy*\n"
    "3. *Transfer Certificate (TC)* from last studied school\n"
    "4. *Permanent Community Certificate* (Card or e-Certificate) for "
    "BC, BCM, MBC & DNC, SC, SCA, ST\n"
    "5. *Nativity Certificate* (Electronic form / Digitally signed), "
    "if applicable\n"
    "6. *First Graduate Certificate & Joint Declaration*, if claiming "
    "FG tuition fee waiver\n"
    "7. *Special Reservation Certificate* (Sports, Ex-Servicemen, "
    "Differently Abled, or 7.5% Govt School Quota), if applicable."
)

TNEA_PROCESS_REPLY = (
    "*TNEA Engineering Admissions Step-by-Step Procedure:*\n\n"
    "1. *Online Registration & Document Upload:* Register on tneaonline.org\n"
    "2. *Random Number & Rank List Publication:* State overall & community rank list\n"
    "3. *Online Choice Filling (3 Days):* Add preferred colleges and "
    "branches in order\n"
    "4. *Tentative Allotment & Decision Confirmation:* Accept / "
    "Accept with Upward / Decline\n"
    "5. *Final Allotment Order:* Download allotment letter and report to "
    "college within deadline."
)


def schedule_reply(today: date) -> str:
    lines = [f"*TNEA {YEAR} counselling rounds (official schedule)*", ""]
    if today > max(e.end for e in EVENTS):
        lines += [
            f"These dates are over. The {YEAR + 1} dates will be on tneaonline.org.",
            "",
        ]
    for r in ROUNDS:
        choices, result = (
            next(e for e in EVENTS if e.round == r.number and e.title == title)
            for title in ("Fill your choices", "Tentative allotment")
        )
        lines += [
            f"*Round {r.number}:* marks {r.high:g} to {r.low:g}, general rank "
            f"{indian(r.first_rank)} to {indian(r.last_rank)}",
            f"• Fill choices: {span(choices)}",
            f"• Tentative allotment: {span(result)}",
            "",
        ]
    lines += [
        "You have 3 days to fill choices, and must confirm a seat within 2 days of "
        "the allotment.",
    ]
    return "\n".join(lines)


SCHEDULE_SOURCES = ["TNEA 2026 Official Schedule"]

# From the TNEA 2026 information brochure, section 10 (data/tnea_2026_brochure.txt).
TNEA_UPWARD_MOVEMENT_REPLY = (
    "*Upward movement (TNEA 2026 brochure)*\n\n"
    "When seats are left empty, students who asked for upward movement can move to "
    "a choice higher on their own list. After an allotment you choose one of "
    "these:\n\n"
    f"{OPTIONS_TEXT}\n\n"
    "*Accept and Upward* suits you if you would take this seat but want a higher "
    "choice, and you can report to the TFC in time. If nothing better comes, you "
    "keep the seat you have."
)

# From the TNEA 2026 information brochure, section 10 (data/tnea_2026_brochure.txt).
TNEA_UPWARD_REFUND_REPLY = (
    "*Refund after Accept and Upward (TNEA 2026 brochure):*\n\n"
    "• To hold the seat you pay the tuition fee and hand in your original "
    "certificates at the nearest TFC.\n"
    "• If you then do not want to join the college you were provisionally "
    "allotted, go to the same TFC in person with an undertaking letter. You get "
    "your original certificates back there.\n"
    "• *75% of the fees you paid at the TFC is refunded*, after the whole "
    "approval process is over.\n\n"
    "Money paid directly to a college follows other rules. Ask the college, or "
    "check tneaonline.org."
)
_REFUND = re.compile(
    r"\b(?:refund\w*|money back|fees? back|(?:get|return) (?:\w+ ){0,3}(?:money|fees?)"
    r"|(?:panam|kaasu|fees?) (?:thirumb|thirup|return)\w*)\b"
)


def _has_phrase(text: str, phrases: tuple[str, ...]) -> bool:
    """True if any phrase occurs as whole words (\\b...\\b), not as a substring.

    "dates" must not fire on "candidates", "upward" not on "upwards-compatible",
    and the "cit" code entry not on "city".
    """
    return any(re.search(rf"\b{re.escape(p)}\b", text) for p in phrases)


def match_instant_faq(query: str) -> Optional[Tuple[str, list[str]]]:
    """Check if query matches a deterministic institutional FAQ for sub-50ms reply."""
    q = query.strip().lower()

    # Before the general reply on upward movement, which does not cover money.
    if _REFUND.search(q) and _has_phrase(q, ("upward", "upward movement", "tfc")):
        logger.info("instant_faq_hit", topic="upward_refund")
        return TNEA_UPWARD_REFUND_REPLY, ["TNEA 2026 Information Brochure"]

    # 1. College Code queries
    code_match = re.search(r"\b(?:code|counselling code|tnea code)\b", q)
    if code_match:
        for key, data in COLLEGE_CODES.items():
            if _has_phrase(q, (key,)):
                ans = (
                    f"*{data['name']}*\n\n"
                    f"• *TNEA College Code:* *{data['code']}*\n"
                    f"• *Location:* {data['location']}\n\n"
                    f"Reply with *{key.upper()} cutoffs* or *fees* "
                    "to view detailed records!"
                )
                logger.info("instant_faq_hit", topic="college_code", college=key)
                return ans, [f"TNEA Official College Code Directory ({data['code']})"]

    # 2. Cutoff calculation formula
    if _has_phrase(
        q,
        (
            "how to calculate cutoff",
            "calculate cutoff",
            "cutoff formula",
            "formula for cutoff",
            "how is cutoff calculated",
            "how cutoff is calculated",
            "cutoff calculation",
        ),
    ):
        logger.info("instant_faq_hit", topic="cutoff_formula")
        return TNEA_FORMULA_REPLY, [
            "Directorate of Technical Education (DTE) Guidelines"
        ]

    # 3. Documents required
    if _has_phrase(
        q,
        (
            "documents required",
            "certificates required",
            "documents needed",
            "certificates needed",
            "document verification",
            "what documents",
            "certificate list",
        ),
    ):
        logger.info("instant_faq_hit", topic="documents_required")
        return TNEA_DOCS_REPLY, ["TNEA Official Verification Information Brochure"]

    # 4. Counselling stages
    if _has_phrase(
        q,
        (
            "counselling process",
            "counseling process",
            "how counselling works",
            "counselling steps",
            "counselling stages",
            "tnea procedure",
        ),
    ):
        logger.info("instant_faq_hit", topic="counselling_procedure")
        return TNEA_PROCESS_REPLY, ["TNEA Online Portal Handbook"]

    # 5. Counselling Round Schedule & Timeline
    if _has_phrase(
        q,
        (
            "schedule",
            "calendar",
            "timeline",
            "dates",
            "round 1",
            "round 2",
            "round 3",
            "counselling dates",
            "counselling schedule",
            "when is round",
        ),
    ):
        logger.info("instant_faq_hit", topic="counselling_schedule")
        return schedule_reply(date.today()), SCHEDULE_SOURCES

    # 6. Upward Movement Explanation. A mark means the question is about the
    # student's own seat, which the assistant works out.
    if not re.search(r"\b\d{3}\b", q) and _has_phrase(
        q,
        (
            "upward movement",
            "upward",
            "what is upward",
            "accept and upward",
            "how upward works",
            "upward option",
        ),
    ):
        logger.info("instant_faq_hit", topic="upward_movement")
        return TNEA_UPWARD_MOVEMENT_REPLY, ["TNEA Candidate Choice-Filling Guidance"]

    return None
