"""Cards in the chat: comparing colleges, the cost of four years, the calendar."""

import re
from datetime import date, datetime

import pytest

from api.services.cost_helper import amounts_in, cost_card, cost_text, schemes
from api.services.faq_router import match_instant_faq
from api.services.numeric_verifier import validate_numeric_facts
from api.services.rank_predictor import predict_tnea_rank
from api.services.tnea_2026 import EVENTS, ROUNDS, calendar_card, round_for, span
from tests.test_portal import _seats, scenario

SCHEDULE = open("data/tnea_2026_schedule.txt", encoding="utf-8").read()
TODAY = date(2026, 7, 21)


@pytest.mark.parametrize("r", ROUNDS, ids=lambda r: f"round {r.number}")
def test_rounds_are_those_of_the_official_schedule(r):
    line = next(
        text
        for text in SCHEDULE.splitlines()
        if text.startswith(f"TNEA 2026 general counselling, academic, Round {r.number}")
    )
    marks = re.search(r"mark ([\d.]+) to ([\d.]+), general rank (\d+) to (\d+)", line)
    assert marks and [float(v) for v in marks.groups()] == [
        r.high,
        r.low,
        r.first_rank,
        r.last_rank,
    ]
    days = {
        datetime.strptime(d, "%d.%m.%Y").date()
        for d in re.findall(r"\d\d\.\d\d\.\d{4}", line)
    }
    ours = {d for e in EVENTS if e.round == r.number for d in (e.start, e.end)}
    assert ours == days


def test_dates_before_the_rounds_are_in_the_schedule():
    for event in EVENTS:
        for d in (event.start, event.end):
            assert f"{d:%d.%m.%Y}" in SCHEDULE


@pytest.mark.parametrize(
    ("mark", "number"), [(200, 1), (171.333, 1), (171, 2), (135.5, 3), (77.5, 3)]
)
def test_round_of_a_mark(mark, number):
    found = round_for(mark)
    assert found and found.number == number


def test_rank_gives_only_official_ranges():
    assert round_for(70) is None and predict_tnea_rank(70) is None
    found = predict_tnea_rank(185)
    assert found and (found["overall_rank_min"], found["overall_rank_max"]) == (
        1,
        37976,
    )
    assert not any("community" in key for key in found)


def test_calendar_shows_the_students_round_only():
    card = calendar_card(TODAY, 185)
    assert card["round"] == 1 and not card["over"]
    assert {e["round"] for e in card["events"]} == {None, 1}
    assert calendar_card(date(2027, 1, 1))["over"]
    assert span(EVENTS[3]) == "8 to 29 June"


def test_instant_replies_follow_the_brochure():
    upward, _ = match_instant_faq("how does upward movement work") or ("", [])
    assert "you lose the seat" in upward and "NEVER" not in upward
    assert "6. *Upward or move to next round" in upward
    dates, _ = match_instant_faq("show the counselling calendar") or ("", [])
    assert "1,31,093" in dates and "171.333" in dates


def test_amounts_as_students_write_them():
    said = "income 2 lakh, tuition 50,000 and hostel 72k, 1.5 lakhs"
    assert {200000, 50000, 72000, 150000} <= amounts_in(said)


def _status(**facts):
    base = dict.fromkeys(
        (
            "community",
            "income",
            "first_graduate",
            "government_school",
            "family_used_concession",
        )
    )
    return [s["status"] for s in schemes(**(base | facts))]


def test_schemes_follow_the_rules():
    yes, no, ask = "may qualify", "does not fit", "need to know"
    assert _status() == [ask, ask, ask, ask]
    assert _status(income=200_000, community="SC") == [ask, ask, yes, yes]
    assert _status(income=200_000, community="BC")[3] == no
    assert _status(income=250_000, community="ST")[2:] == [yes, no]
    assert _status(income=800_000)[2] == no
    assert _status(first_graduate=True)[1] == yes
    assert _status(first_graduate=True, family_used_concession=True)[1] == no
    assert _status(government_school=False)[0] == no


@scenario
async def test_cost_uses_only_amounts_that_were_given(w):
    async with w.sessions() as db:
        await _seats(db)
        said = "SKCET tuition is 50,000 and hostel 70,000 a year. Income 2 lakh"
        card = await cost_card(
            db,
            said=said,
            college="SKCET",
            tuition=50000,
            hostel=70000,
            income=200000,
            government_school=True,
        )
        assert card["totals"] == [
            {"label": "Without any help", "amount": 480000},
            {"label": "With a tuition fee waiver seat", "amount": 280000},
            {"label": "Under the 7.5% quota", "amount": 0},
        ]
        text = cost_text(card)
        answer = "4 years cost Rs 4,80,000, or Rs 2,80,000 with a waiver seat."
        assert validate_numeric_facts(answer, text) == (True, [])
        # The model made these up: nobody said them.
        made_up = await cost_card(
            db, said="cost of SKCET?", college="SKCET", tuition=85000, income=100000
        )
        assert made_up["totals"] == [] and made_up["tuition"] is None
        assert made_up["schemes"][2]["status"] == "need to know"
        assert "Do not guess a fee" in cost_text(made_up)


@scenario
async def test_compare_two_colleges(w):
    from api.services.college_compare import compare_card, compare_text

    async with w.sessions() as db:
        await _seats(db)
        card = await compare_card(db, ["SKCET", "PSG Tech"], "CSE", "BC", 190)
        assert card and [c["code"] for c in card["colleges"]] == ["2718", "2006"]
        skcet, psg = card["rows"][0]["cells"]
        assert skcet["marks"] == [187.0, 188.0, 189.0]
        assert skcet["label"] == "Very likely" and psg["closing"] == 198.0
        text = compare_text(card)
        assert "No public document yet on: Fees, Hostel, Placements" in text
        no_mark = await compare_card(db, ["SKCET", "PSG Tech"], None, "BC", None)
        assert no_mark and no_mark["rows"][0]["cells"][0]["label"] is None
        assert await compare_card(db, ["SKCET", "nowhere"], None, "BC", None) is None


@scenario
async def test_compare_quotes_public_documents_only(w):
    from api.models.college_document import CollegeDocument
    from api.models.document import Document, DocumentChunk
    from api.services.college_compare import compare_card

    async with w.sessions() as db:
        from sqlalchemy import select

        from api.models.college import College

        found = await db.scalars(
            select(College).where(College.entity_type == "COLLEGE").order_by(College.id)
        )
        one, two = list(found)[:2]
        for visibility, line in (
            ("PUBLIC", "The tuition fee is Rs 50,000 a year."),
            ("INTERNAL", "The secret discount is Rs 9,999 a year."),
        ):
            source = Document(document_ref=f"fee {visibility}", visibility=visibility)
            db.add(source)
            await db.flush()
            db.add(
                DocumentChunk(
                    document_id=source.id,
                    chunk_index=0,
                    text_content=f"[{one.college_name} · Fees]\n{line}",
                    embedding=[0.0] * 768,
                    sha256=visibility,
                )
            )
            db.add(
                CollegeDocument(
                    college_id=one.id,
                    title="Fees",
                    category="FEES",
                    visibility=visibility,
                    filename="f.txt",
                    content_type="text/plain",
                    size_bytes=1,
                    sha256=visibility,
                    status="READY",
                    rag_document_id=source.id,
                )
            )
        await db.commit()
        names = [one.college_name, two.college_name]
        card = await compare_card(db, names, None, "BC", None)
        assert card
        facts = [f["text"] for c in card["colleges"] for f in c["facts"]]
        assert facts == ["The tuition fee is Rs 50,000 a year."]


@scenario
async def test_recommendations_are_grouped_by_chance(w):
    from api.services.choice_list_service import generate_tnea_choice_list
    from api.services.cutoff_service import generate_choice_filling_recommendations

    async with w.sessions() as db:
        await _seats(db)
        recs = await generate_choice_filling_recommendations(
            db, 185, "BC", colleges=["SKCET", "Filler"]
        )
        assert {r["label"] for r in recs["safe"]} == {"Very likely"}
        # Every mark rose by 1, so a seat that closed at 185 is out of reach.
        every = [r["cutoff_mark"] for tier in recs.values() for r in tier]
        assert every and max(every) == 184.0
        text = await generate_tnea_choice_list(db, 185, "BC")
        assert "Guaranteed" not in text and "Very likely" in text


@scenario
async def test_chat_returns_the_calendar_card(w):
    async with w.client() as c:
        body = {"message": "show the counselling calendar"}
        data = (await c.post("/chat", json=body)).json()
        assert [card["kind"] for card in data["cards"]] == ["calendar"]
        assert data["suggested_followups"]


def test_only_the_students_own_words_count():
    from api.services.conversation_service import said_by_student

    history = (
        "User: income 2 lakh\nAssistant: Are you SC, SCA or ST?\n185 is good\nUser: BC"
    )
    assert said_by_student(history) == "income 2 lakh\nBC"


@scenario
async def test_a_community_nobody_named_is_dropped(w):
    async with w.sessions() as db:
        facts = {"income": 200000, "community": "SCA"}
        card = await cost_card(db, said="we earn 2 lakh", **facts)
        assert card["schemes"][3]["status"] == "need to know"
        card = await cost_card(db, said="we earn 2 lakh, sca", **facts)
        assert card["schemes"][3]["status"] == "may qualify"


def test_upward_question_with_a_mark_goes_to_the_assistant():
    assert match_instant_faq("I got ECE with 187, accept and upward for CSE?") is None


def test_yearly_fee_is_read_only_from_a_plain_line():
    from api.services.cost_helper import _yearly

    def fee(text, topic="Fees", word="tuition"):
        return _yearly([{"topic": topic, "text": text}], topic, word)

    assert fee("The tuition fee is Rs 50,000 a year.") == 50000
    assert fee("Management quota tuition is Rs 85,000 a year.") is None
    assert fee("Tuition is Rs 50,000 or Rs 60,000 a year.") is None
    assert fee("The tuition fee is Rs 50,000.") is None
    assert fee("A deposit of Rs 5,000 a year.", "Hostel", "") is None
    assert fee("Shared room: Rs 72,000 a year.", "Hostel", "") == 72000


@scenario
async def test_colleges_are_found_by_their_full_name(w):
    from api.services.chance_service import load_history
    from api.services.choice_review import ListReader

    async with w.sessions() as db:
        await _seats(db)
        reader = ListReader(await load_history(db, "BC"))
        for text, code in (
            ("Sri Krishna College of Engineering and Technology", "2718"),
            ("Sri Krishna College of Technology", "2722"),
            ("P.S.G. College of Technology", "2006"),
        ):
            assert reader.colleges(text)[0][0] == code
