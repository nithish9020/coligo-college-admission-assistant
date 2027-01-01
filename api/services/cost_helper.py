"""What four years cost, and which help with fees a student may get.

Rules from the TNEA 2026 brochure, section 7 (data/tnea_2026_brochure.txt). The
brochure gives no amount for the first graduate concession or the post matric
scholarship, so none is shown.
"""

import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from api.services.chance_service import load_history
from api.services.choice_review import ListReader, _short_name
from api.services.college_facts import college_facts, portal_college
from api.services.tnea_2026 import indian

YEARS = 4
TFW_INCOME = 800_000
POST_MATRIC_INCOME = 250_000
YES, NO, ASK = "may qualify", "does not fit", "need to know"
_MANY = {"lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000}
_MANY |= {"l": 100_000, "k": 1000, "thousand": 1000}


def amounts_in(text: str) -> set[float]:
    """Every amount in a text, in rupees: "1.5 lakh", "50,000", "50k"."""
    found = set()
    for number, unit in re.findall(
        r"(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|thousand|l|k)?\b", text.lower()
    ):
        value = float(number.replace(",", ""))
        found.add(round(value * _MANY.get(unit, 1), 2))
    return found


def _yearly(facts: list[dict[str, Any]], topic: str, word: str) -> float | None:
    """The first plain yearly fee in the college's documents. A line with two
    amounts, a deposit or the management quota is left for the student to read."""
    for fact in facts:
        text = fact["text"].lower()
        amounts = re.findall(r"(?:rs\.?|₹|inr)\s*(\d[\d,]*)", text)
        if (
            fact["topic"] == topic
            and word in text
            and re.search(r"\b(?:a|per|every|each) (?:year|annum)\b|yearly", text)
            and len(amounts) == 1
            and not re.search(r"deposit|management|once", text)
        ):
            return float(amounts[0].replace(",", ""))
    return None


def _scheme(
    name: str, status: str, covers: str, why: str, papers: str
) -> dict[str, str]:
    return {
        "name": name,
        "status": status,
        "covers": covers,
        "why": why,
        "papers": papers,
    }


def schemes(
    community: str | None,
    income: float | None,
    first_graduate: bool | None,
    government_school: bool | None,
    family_used_concession: bool | None,
) -> list[dict[str, str]]:
    def status(*checks: bool | None) -> str:
        if False in checks:
            return NO
        return ASK if None in checks else YES

    sc_st = community in ("SC", "SCA", "ST") if community else None
    return [
        _scheme(
            "7.5% quota for government school students",
            status(government_school),
            "Tuition, hostel and development fees, paid by the government, if you "
            "are admitted under this quota.",
            "You must have studied in government schools from class 6 to 12.",
            "Proof of study in government schools from class 6 to 12",
        ),
        _scheme(
            "First graduate concession",
            status(
                first_graduate,
                None
                if family_used_concession is None and first_graduate is None
                else not family_used_concession,
            ),
            "A concession on the tuition fee. The brochure does not give the "
            "amount. You pay all other fees.",
            "You must be the first graduate in your family, and no brother or "
            "sister may have used this concession.",
            "First graduate e-certificate and the joint declaration",
        ),
        _scheme(
            "AICTE tuition fee waiver",
            status(None if income is None else income < TFW_INCOME),
            "The tuition fee, waived by the college. Only up to 5% of the seats in "
            "a course have it, in self-financing colleges and courses. You cannot "
            "change the college or course later.",
            f"Your parents must earn less than Rs {indian(TFW_INCOME)} a year.",
            "Income certificate",
        ),
        _scheme(
            "Post matric scholarship",
            status(sc_st, None if income is None else income < POST_MATRIC_INCOME),
            "A scholarship that you get through the college. The brochure does not "
            "give the amount.",
            "For SC, SCA and ST students, and SC or SCA converted Christians, whose "
            f"parents earn less than Rs {indian(POST_MATRIC_INCOME)} a year.",
            "Community certificate and income certificate",
        ),
    ]


def questions(found: list[dict[str, str]], known: dict[str, Any]) -> list[str]:
    """What the student can tap to say next."""
    asks = []
    if known["first_graduate"] is None:
        asks.append("I am the first graduate in my family")
    if known["government_school"] is None:
        asks.append("I studied in a government school from class 6 to 12")
    if known["income"] is None and any(s["status"] == ASK for s in found):
        asks.append("My family earns 2 lakh a year")
    return asks


async def cost_card(
    db: AsyncSession,
    *,
    said: str = "",
    college: str | None = None,
    tuition: float | None = None,
    hostel: float | None = None,
    community: str | None = None,
    income: float | None = None,
    first_graduate: bool | None = None,
    government_school: bool | None = None,
    family_used_concession: bool | None = None,
) -> dict[str, Any]:
    """`said` is what the student wrote. An amount that is neither there nor in
    the college's documents is dropped: the model may not make one up."""
    name, facts = None, []
    if college:
        reader = ListReader(await load_history(db, "OC"))
        listed = reader.colleges(college)
        code = listed[0][0] if listed else None
        own = await portal_college(db, college, code)
        if own:
            name, facts = own.college_name, await college_facts(db, own)
        elif code:
            seat = next(iter(reader.offered[code].values()))
            name = _short_name(seat.college_name)
    facts = [f for f in facts if f["topic"] in ("Fees", "Hostel", "Scholarships")]
    stated = amounts_in(said)
    known = stated.union(*(amounts_in(f["text"]) for f in facts))
    tuition = tuition if tuition in known else _yearly(facts, "Fees", "tuition")
    hostel = hostel if hostel in known else _yearly(facts, "Hostel", "")
    if income is not None and not {income, round(income / 12, 2)} & stated:
        income = None
    community = community.upper() if community else None
    if community and not re.search(rf"\b{community}\b", said, re.IGNORECASE):
        community = None

    found = schemes(
        community, income, first_graduate, government_school, family_used_concession
    )
    fits = {s["name"] for s in found if s["status"] == YES}
    totals = []
    if tuition is not None or hostel is not None:
        full = (tuition or 0) + (hostel or 0)
        totals.append({"label": "Without any help", "amount": round(full * YEARS)})
        if tuition is not None and found[2]["name"] in fits:
            rest = round((hostel or 0) * YEARS)
            totals.append({"label": "With a tuition fee waiver seat", "amount": rest})
        if found[0]["name"] in fits:
            totals.append({"label": "Under the 7.5% quota", "amount": 0})
    return {
        "college": name,
        "tuition": tuition,
        "hostel": hostel,
        "years": YEARS,
        "totals": totals,
        "schemes": found,
        "facts": facts,
        "ask": questions(
            found,
            {
                "first_graduate": first_graduate,
                "government_school": government_school,
                "income": income,
            },
        ),
    }


def cost_text(card: dict[str, Any]) -> str:
    lines = ["Help with fees (TNEA 2026 brochure):"]
    for s in card["schemes"]:
        lines.append(
            f"• {s['name']}: {s['status']}. {s['why']} Covers: {s['covers']} "
            f"Papers: {s['papers']}."
        )
    if card["facts"]:
        lines += ["", f"From the documents of {card['college']}:"]
        lines += [f"• {f['topic']}: {f['text']} ({f['source']})" for f in card["facts"]]
    if card["totals"]:
        parts = [
            f"{label} Rs {indian(round(card[key]))} a year"
            for key, label in (("tuition", "tuition"), ("hostel", "hostel"))
            if card[key] is not None
        ]
        lines += ["", f"Cost over {card['years']} years ({', '.join(parts)}):"]
        lines += [f"• {t['label']}: Rs {indian(t['amount'])}" for t in card["totals"]]
        lines.append(
            "Worked out with the yearly fees named here. This keeps them the same "
            "each year and leaves out other fees. Give these totals, do not add up "
            "your own."
        )
    elif card["facts"]:
        lines.append(
            "Call this tool again with tuition_per_year and hostel_per_year from "
            "these lines (government quota, unless the student says management)."
        )
    else:
        whose = f"for {card['college']} " if card["college"] else ""
        lines += [
            "",
            f"No fee {whose}is in Coligo. Say so, and ask for the yearly tuition "
            "and hostel fee to work out the total. Do not guess a fee.",
        ]
    lines.append(
        "The student sees these schemes, rules and papers as a card below your "
        "answer. In at most 5 short lines: name the ones that fit, give the total "
        "and the saving if there is one, and ask for one missing detail."
    )
    return "\n".join(lines)
