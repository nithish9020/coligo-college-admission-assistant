"""Staff portal: accounts, row-level access, documents to search, escalations.

Runs the real app over HTTP against the throw-away test database; only the
embedding, answer and WhatsApp services are replaced.
"""

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from itertools import product

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from api.core.access import AccessLevel, AccessScope, Module, UserRole, bind_scope
from api.core.exceptions import NotAuthorizedError
from api.core.security import hash_password
from api.models import (
    College,
    Conversation,
    ConversationMessage,
    Document,
    DocumentChunk,
    Escalation,
    RefreshToken,
    TNEACutoff,
    User,
    UserModuleAccess,
)

PASSWORD = "Campus2026"
HASH = hash_password(PASSWORD)
sent_messages: list[tuple[str, str]] = []
whatsapp_up = True


@pytest.fixture(autouse=True)
def outside_services(monkeypatch):
    async def embeddings(texts):
        return [[0.01 * ((len(t) + i) % 9 + 1) for i in range(768)] for t in texts]

    async def answer(prompt):
        return "Answer [1]"

    async def send(to, body):
        if whatsapp_up:
            sent_messages.append((to, body))
        return whatsapp_up

    monkeypatch.setattr("api.services.document_service.get_embeddings", embeddings)
    monkeypatch.setattr("api.services.portal.assistant.get_embeddings", embeddings)
    monkeypatch.setattr(
        "api.services.portal.assistant.generate_response_from_llm", answer
    )
    monkeypatch.setattr("api.services.portal.escalations.send_text", send)
    sent_messages.clear()


def user(name, role, college_id, level=AccessLevel.EDIT, **extra):
    return User(
        name=name,
        email=f"{name}@example.com",
        employee_id=name,
        role=role,
        college_id=college_id,
        password_hash=HASH,
        must_change_password=False,
        module_access=[UserModuleAccess(module=m, access=level) for m in Module],
        **extra,
    )


class World:
    """Trust > (North, South); North > North CSE. South is a stranger to North."""

    def __init__(self, db):
        self.db = db
        self.sessions = async_sessionmaker(db.bind, expire_on_commit=False)

    async def build(self):
        db = self.db
        trust = College(college_name="Green Trust", entity_type="GROUP")
        db.add(trust)
        await db.flush()
        north = College(
            college_name="North Engineering College",
            short_name="NEC",
            code="2711",
            parent_id=trust.id,
        )
        south = College(college_name="South Arts College", parent_id=trust.id)
        db.add_all([north, south])
        await db.flush()
        cse = College(
            college_name="North CSE", entity_type="DEPARTMENT", parent_id=north.id
        )
        db.add(cse)
        await db.flush()
        self.trust, self.north, self.south, self.cse = (
            trust.id,
            north.id,
            south.id,
            cse.id,
        )
        db.add(user("root", UserRole.SUPER_ADMIN, None))
        boss = user("north_admin", UserRole.ADMIN, north.id)
        db.add_all([boss, user("trust_admin", UserRole.ADMIN, trust.id)])
        await db.flush()
        head = user("north_head", UserRole.MANAGER, north.id, manager_id=boss.id)
        db.add(head)
        await db.flush()
        db.add_all(
            [
                user("north_staff", UserRole.STAFF, north.id, manager_id=head.id),
                user("south_staff", UserRole.STAFF, south.id),
                user("north_auditor", UserRole.AUDITOR, north.id),
            ]
        )
        await db.commit()
        self.ids = {
            r.name: r.id for r in (await db.execute(select(User.name, User.id))).all()
        }
        return self

    @asynccontextmanager
    async def client(self, name=None):
        from api.core.database import get_db
        from api.main import app
        from api.routers.portal.documents import get_sessions

        async def db():
            async with self.sessions() as session:
                yield session

        app.dependency_overrides[get_db] = db
        app.dependency_overrides[get_sessions] = lambda: self.sessions
        transport = httpx.ASGITransport(app=app)
        try:
            async with httpx.AsyncClient(
                transport=transport, base_url="http://test"
            ) as c:
                if name:
                    r = await c.post(
                        "/api/auth/login",
                        json={"email": f"{name}@example.com", "password": PASSWORD},
                    )
                    assert r.status_code == 200, r.text
                yield c
        finally:
            app.dependency_overrides.clear()


def scenario(fn):
    """Turn `async def test(w)` into a test with a fresh database and World."""

    def test(run_db):
        async def go(db):
            await fn(await World(db).build())

        run_db(go)

    test.__name__, test.__doc__ = fn.__name__, fn.__doc__
    return test


def form(college_id, title="Hostel fees 2026", **extra):
    return {
        "title": title,
        "college_id": str(college_id),
        "category": "HOSTEL",
        "visibility": "PUBLIC",
        **extra,
    }


def text_file(body="The hostel fee is Rs 85,000 a year, mess included."):
    return {"file": ("fees.txt", body.encode(), "text/plain")}


# ── row-level guard ──────────────────────────────────────────────────────────


@scenario
async def test_scope_filters_every_statement(w):
    """Lists, counts, updates and lookups by id all stop at the college."""
    async with w.sessions() as db:
        db.add_all(
            [
                Escalation(sender="web:a", query_text="n", college_id=w.north),
                Escalation(sender="web:b", query_text="s", college_id=w.south),
                Escalation(sender="web:c", query_text="unrouted"),
            ]
        )
        await db.commit()
        south_id = (
            await db.execute(
                select(Escalation.id).where(Escalation.college_id == w.south)
            )
        ).scalar()
    scope = AccessScope(
        user_id=1,
        role=UserRole.STAFF,
        user_name="n",
        college_id=w.north,
        college_ids=frozenset({w.north}),
    )
    async with w.sessions() as db:
        bind_scope(db, scope)
        rows = (await db.execute(select(Escalation.query_text))).scalars().all()
        assert rows == ["n"]
        assert (await db.execute(select(func.count(Escalation.id)))).scalar() == 1
        counted = select(func.count()).select_from(Escalation)
        assert (await db.execute(counted)).scalar() == 1
        assert await db.get(Escalation, south_id) is None
        await db.execute(update(Escalation).values(query_text="changed"))
        db.add(Escalation(sender="x", query_text="x", college_id=w.south))
        with pytest.raises(NotAuthorizedError):
            await db.flush()
        await db.rollback()
        await db.execute(update(Escalation).values(query_text="changed"))
        await db.commit()
    async with w.sessions() as db:
        texts = (await db.execute(select(Escalation.query_text))).scalars().all()
        assert sorted(texts) == ["changed", "s", "unrouted"]


# ── sign-in ──────────────────────────────────────────────────────────────────


@scenario
async def test_sign_in_rotation_and_reuse(w):
    async with w.client() as c:
        assert (await c.get("/api/auth/me")).status_code == 401
    async with w.client("north_staff") as c:
        me = (await c.get("/api/auth/me")).json()
        assert me["college_name"] == "North Engineering College"
        old = c.cookies["coligo_refresh"]
        assert (await c.post("/api/auth/refresh")).status_code == 200
        assert c.cookies["coligo_refresh"] != old
        async with w.sessions() as db:
            await db.execute(
                update(RefreshToken)
                .where(RefreshToken.revoked_at.is_not(None))
                .values(revoked_at=datetime.now(timezone.utc) - timedelta(minutes=5))
            )
            await db.commit()
        current = c.cookies["coligo_refresh"]
        for token in (old, current):  # replaying the old one ends every session
            c.cookies.clear()
            r = await c.post(
                "/api/auth/refresh", headers={"Cookie": f"coligo_refresh={token}"}
            )
            assert r.status_code == 401


@scenario
async def test_account_locks_after_five_failures(w):
    async with w.client() as c:
        bad = {"email": "north_staff@example.com", "password": "wrong"}
        codes = [
            (await c.post("/api/auth/login", json=bad)).status_code for _ in "12345"
        ]
        assert codes == [401, 401, 401, 401, 429]
        good = {**bad, "password": PASSWORD}
        assert (await c.post("/api/auth/login", json=good)).status_code == 429


@scenario
async def test_new_account_must_choose_a_password(w):
    async with w.client("north_admin") as c:
        body = {
            "name": "New",
            "email": "new@example.com",
            "employee_id": "N1",
            "password": PASSWORD,
            "role": "STAFF",
            "module_access": [{"module": "DOCUMENTS", "access": "VIEW"}],
        }
        made = await c.post("/api/users", json=body)
        assert made.status_code == 201, made.text
        assert made.json()["college_id"] == w.north
        assert (await c.post("/api/users", json=body)).status_code == 409
    async with w.client("new") as c:
        assert (await c.get("/api/documents")).status_code == 403
        change = {"current_password": PASSWORD, "new_password": "Different2026"}
        r = await c.post("/api/auth/change-password", json=change)
        assert r.status_code == 200
        assert (await c.get("/api/documents")).status_code == 200
        assert (await c.get("/api/escalations")).status_code == 403
        r = await c.post("/api/documents", data=form(w.north), files=text_file())
        assert r.status_code == 403


# ── accounts and colleges ────────────────────────────────────────────────────


@scenario
async def test_who_can_manage_whom(w):
    async with w.client("north_admin") as c:
        people = (await c.get("/api/users", params={"size": 100})).json()["items"]
        names = {p["name"] for p in people}
        assert names == {"north_admin", "north_head", "north_staff", "north_auditor"}
        south = w.ids["south_staff"]
        r = await c.patch(f"/api/users/{south}", json={"name": "x"})
        assert r.status_code == 404
        for path in (f"/api/users/{south}", f"/api/users/{w.ids['root']}"):
            assert (await c.delete(path)).status_code == 404
        me = w.ids["north_admin"]
        assert (await c.delete(f"/api/users/{me}")).status_code == 403
        new = {
            "name": "Boss",
            "email": "b@example.com",
            "employee_id": "B",
            "password": PASSWORD,
        }
        for role, college, code in (
            ("SUPER_ADMIN", None, 403),
            ("ADMIN", w.north, 403),  # no peers
            ("STAFF", w.south, 403),
            ("ADMIN", w.cse, 201),
        ):
            r = await c.post(
                "/api/users", json={**new, "role": role, "college_id": college}
            )
            assert r.status_code == code, (role, r.text)
    async with w.client("north_staff") as c:
        r = await c.post("/api/users", json={**new, "role": "STAFF"})
        assert r.status_code == 403


@scenario
async def test_nobody_grants_more_than_they_have(w):
    async with w.sessions() as db:
        await db.execute(
            update(UserModuleAccess)
            .where(
                UserModuleAccess.user_id == w.ids["north_head"],
                UserModuleAccess.module == Module.MONITORING,
            )
            .values(access=AccessLevel.NONE)
        )
        await db.commit()
    async with w.client("north_head") as c:
        new = {
            "name": "S",
            "email": "s@example.com",
            "employee_id": "S",
            "password": PASSWORD,
            "role": "STAFF",
        }
        grant = [{"module": "MONITORING", "access": "VIEW"}]
        r = await c.post("/api/users", json={**new, "module_access": grant})
        assert r.status_code == 403
        assert (await c.post("/api/users", json=new)).status_code == 201


@scenario
async def test_college_tree_rules(w):
    async with w.client("north_admin") as c:
        seen = {x["college_name"] for x in (await c.get("/api/colleges")).json()}
        assert seen == {"North Engineering College", "North CSE"}
        new = {"college_name": "North ECE", "entity_type": "DEPARTMENT"}
        for parent, code in ((None, 403), (w.south, 403), (w.north, 201)):
            r = await c.post("/api/colleges", json={**new, "parent_id": parent})
            assert r.status_code == code, r.text
        # moving your own unit would change your own reach
        url = f"/api/colleges/{w.north}"
        assert (await c.patch(url, json={"parent_id": w.cse})).status_code == 403
        assert (await c.patch(url, json={"city": "Erode"})).json()["city"] == "Erode"
    async with w.client("root") as c:
        r = await c.patch(f"/api/colleges/{w.north}", json={"parent_id": w.cse})
        assert r.status_code == 400  # a loop
        assert (await c.delete(f"/api/colleges/{w.north}")).status_code == 400
        # managing a college opens it to the manager's staff
        await c.patch(f"/api/colleges/{w.south}", json={"managed_by_id": w.cse})
    async with w.client("trust_admin") as c:
        assert len((await c.get("/api/colleges")).json()) == 5


@scenario
async def test_auditor_reads_but_never_writes(w):
    async with w.client("north_auditor") as c:
        for path in ("dashboard", "documents", "escalations", "monitoring", "audit"):
            assert (await c.get(f"/api/{path}")).status_code == 200, path
        r = await c.post("/api/documents", data=form(w.north), files=text_file())
        assert r.status_code == 403
        body = {"college_name": "North Civil", "parent_id": w.north}
        assert (await c.post("/api/colleges", json=body)).status_code == 403


# ── documents ────────────────────────────────────────────────────────────────


@scenario
async def test_upload_reaches_search(w):
    async with w.client("north_staff") as c:
        r = await c.post("/api/documents", data=form(w.north), files=text_file())
        assert r.status_code == 201, r.text
        doc = (await c.get(f"/api/documents/{r.json()['id']}")).json()
        assert (doc["status"], doc["chunk_count"]) == ("READY", 1)
        passage = (await c.get(f"/api/documents/{doc['id']}/passages")).json()[0]
        assert passage["text_content"].startswith(
            "[North Engineering College (NEC, code 2711) · Hostel fees 2026 · Hostel]"
        )
        asked = (await c.post("/api/ask", json={"question": "hostel fee?"})).json()
        assert asked["sources"][0]["title"] == "Hostel fees 2026"
        again = await c.post("/api/documents", data=form(w.north), files=text_file())
        assert again.status_code == 409
        # renaming rewrites the passages; replacing keeps one searchable copy
        await c.patch(f"/api/documents/{doc['id']}", json={"title": "Hostel 2027"})
        passage = (await c.get(f"/api/documents/{doc['id']}/passages")).json()[0]
        assert "Hostel 2027" in passage["text_content"]
        r = await c.put(
            f"/api/documents/{doc['id']}/file", files=text_file("Now Rs 90,000.")
        )
        assert r.json()["version"] == 2
        passages = (await c.get(f"/api/documents/{doc['id']}/passages")).json()
        assert len(passages) == 1 and "90,000" in passages[0]["text_content"]
        file = await c.get(f"/api/documents/{doc['id']}/file")
        assert file.text == "Now Rs 90,000."
        assert file.headers["content-disposition"].startswith("attachment")
        async with w.sessions() as db:
            assert (await db.execute(select(func.count(Document.id)))).scalar() == 1
        assert (await c.delete(f"/api/documents/{doc['id']}")).status_code == 200
        async with w.sessions() as db:
            assert (await db.execute(select(func.count(Document.id)))).scalar() == 0


@scenario
async def test_documents_stay_in_their_college(w):
    async with w.client("north_staff") as c:
        r = await c.post("/api/documents", data=form(w.south), files=text_file())
        assert r.status_code == 403
        r = await c.post("/api/documents", data=form(w.north), files=text_file())
        doc = r.json()["id"]
    async with w.client("south_staff") as c:
        assert (await c.get("/api/documents")).json()["total"] == 0
        assert (
            await c.get("/api/documents", params={"college_id": w.north})
        ).status_code == 403
        for method, path, kwargs in (
            ("get", "", {}),
            ("get", "/file", {}),
            ("get", "/passages", {}),
            ("patch", "", {"json": {"title": "Mine now"}}),
            ("put", "/file", {"files": text_file("x")}),
            ("post", "/retry", {}),
            ("delete", "", {}),
        ):
            r = await getattr(c, method)(f"/api/documents/{doc}{path}", **kwargs)
            assert r.status_code == 404, (method, path)


@scenario
async def test_internal_documents_never_reach_students_or_other_colleges(w):
    from api.services.agent.nodes.retriever import _fetch_college_chunks
    from api.services.agent.tools import _list_colleges_impl
    from api.services.hybrid_search import dense_search, keyword_search

    async with w.client("north_staff") as c:
        secret = form(w.north, "Salary register", visibility="INTERNAL")
        r = await c.post(
            "/api/documents", data=secret, files=text_file("Salary of the dean: 9")
        )
        doc = r.json()["id"]
        found = (await c.post("/api/ask", json={"question": "dean salary"})).json()
        assert found["sources"][0]["visibility"] == "INTERNAL"
    async with w.client("south_staff") as c:
        found = (await c.post("/api/ask", json={"question": "dean salary"})).json()
        assert found["sources"] == []

    async def public_hits():
        async with w.sessions() as db:
            vector = [0.1] * 768
            return [
                len(await dense_search(db, vector, None, 5)),
                len(await keyword_search(db, "dean salary", None, 5)),
                len(await _fetch_college_chunks(db, vector, [])),
                len(await _fetch_college_chunks(db, vector, ["north", "south"])),
                int("Salary Register" in await _list_colleges_impl(db)),
            ]

    assert await public_hits() == [0, 0, 0, 0, 0]
    async with w.client("north_staff") as c:
        await c.patch(f"/api/documents/{doc}", json={"visibility": "PUBLIC"})
    assert await public_hits() == [1, 1, 1, 1, 1]


@scenario
async def test_unreadable_files_fail_visibly(w):
    async with w.client("north_staff") as c:
        for name, body in (("a.exe", b"x"), ("a.pdf", b"not a pdf"), ("a.txt", b"")):
            r = await c.post(
                "/api/documents", data=form(w.north), files={"file": (name, body)}
            )
            assert r.status_code == 422, name
        r = await c.post(
            "/api/documents", data=form(w.north), files={"file": ("a.txt", b"  \n ")}
        )
        doc = (await c.get(f"/api/documents/{r.json()['id']}")).json()
        assert doc["status"] == "FAILED" and "No readable text" in doc["error"]
        r = await c.put(f"/api/documents/{doc['id']}/file", files=text_file())
        doc = (await c.get(f"/api/documents/{doc['id']}")).json()
        assert doc["status"] == "READY" and doc["error"] is None


def test_word_tables_are_read_in_order():
    import io

    import docx

    from api.services.portal.documents import extract_text

    word = docx.Document()
    word.add_paragraph("Hostel fees")
    table = word.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Single room", "Rs 90,000"
    word.add_paragraph("Mess is extra")
    out = io.BytesIO()
    word.save(out)
    text = extract_text("fees.docx", out.getvalue())
    assert text == "Hostel fees\nSingle room | Rs 90,000\nMess is extra"


# ── escalations ──────────────────────────────────────────────────────────────


async def ask_student(w, sender, text):
    from api.services.portal.routing import open_escalation

    async with w.sessions() as db:
        escalation = await open_escalation(db, sender, text, "Needs a person")
        await db.commit()
        return escalation


@scenario
async def test_questions_are_routed_by_college_name(w):
    from api.services.conversation_service import (
        append_turn,
        get_or_create_conversation,
    )

    for text, expected in (
        ("Fees at NEC please", w.north),
        ("Is south arts college good?", w.south),
        ("College code 2711 hostel?", w.north),
        ("2711 students joined", None),  # a bare number is not a code
        ("connect me", None),
    ):
        assert (await ask_student(w, "web:z", text)).college_id == expected, text
    # with no name in the question, the chat's college is used
    async with w.sessions() as db:
        chat = await get_or_create_conversation(db, "whatsapp:919876543210")
        await append_turn(db, chat, "user", "Tell me about North Engineering College")
        await db.commit()
    routed = await ask_student(w, "whatsapp:919876543210", "I want a person")
    assert routed.college_id == w.north and routed.due_at is not None


@scenario
async def test_reply_reaches_the_student(w):
    global whatsapp_up
    question = await ask_student(w, "whatsapp:919876543210", "NEC hostel?")
    url = f"/api/escalations/{question.id}"
    async with w.client("south_staff") as c:
        assert (await c.get("/api/escalations")).json()["total"] == 0
        assert (await c.get(url)).status_code == 404
        r = await c.post(f"{url}/reply", json={"message": "hi"})
        assert r.status_code == 404
    async with w.client("north_staff") as c:
        detail = (await c.get(url)).json()
        assert detail["sender"] == "+91 •••••• 3210"
        await c.post(f"{url}/reply", json={"message": "ask warden", "kind": "NOTE"})
        assert sent_messages == []
        whatsapp_up = False
        try:
            r = await c.post(f"{url}/reply", json={"message": "Yes", "resolve": True})
        finally:
            whatsapp_up = True
        assert r.json()["status"] == "pending"
        assert r.json()["thread"][-1]["delivered"] is False
        r = (
            await c.post(f"{url}/reply", json={"message": "Yes", "resolve": True})
        ).json()
        assert (r["status"], r["assigned_to_name"]) == ("resolved", "north_staff")
        assert r["thread"][-1]["delivered"] is True
    assert sent_messages[0][0] == "919876543210"
    assert "North Engineering College" in sent_messages[0][1]
    async with w.sessions() as db:
        turns = (await db.execute(select(ConversationMessage.content))).scalars().all()
        assert turns == ["[Counselor Reply]: Yes"]


@scenario
async def test_passing_up_follows_line_managers_then_the_hierarchy(w):
    question = await ask_student(w, "web:abcd", "NEC refund?")
    url = f"/api/escalations/{question.id}"
    for who, expected in (
        ("north_staff", "north_head"),
        ("north_head", "north_admin"),
        ("north_admin", "trust_admin"),
        ("trust_admin", "root"),
    ):
        async with w.client(who) as c:
            r = await c.post(f"{url}/escalate", json={"note": f"from {who}"})
            assert r.json()["assigned_to_name"] == expected, (who, r.text)
    async with w.client("root") as c:
        r = await c.post(f"{url}/escalate", json={})
        assert r.status_code == 400
        detail = (await c.get(url)).json()
        assert (detail["level"], detail["priority"]) == (5, "HIGH")
    async with w.client("north_staff") as c:
        people = (await c.get(f"{url}/assignees")).json()
        assert {p["name"] for p in people} == {
            "north_staff",
            "north_head",
            "north_admin",
            "trust_admin",
        }
        bad = {"assigned_to_id": w.ids["south_staff"]}
        assert (await c.patch(url, json=bad)).status_code == 400


@scenario
async def test_web_student_sees_staff_replies(w):
    session = "0f8fad5b-d9cb-469f-a165-70867728950e"
    question = await ask_student(w, f"web:{session}", "NEC refund?")
    async with w.client("north_staff") as c:
        url = f"/api/escalations/{question.id}/reply"
        await c.post(url, json={"message": "Internal", "kind": "NOTE"})
        await c.post(url, json={"message": "Refunds take 7 days"})
    async with w.client() as c:
        r = await c.get("/chat/replies", params={"session_id": session})
        assert [m["body"] for m in r.json()] == ["Refunds take 7 days"]
        r = await c.get("/chat/replies", params={"session_id": "short"})
        assert r.status_code == 422


# ── dashboard, audit, upgrade ────────────────────────────────────────────────


@scenario
async def test_dashboard_counts_only_own_college(w):
    now = datetime.now(timezone.utc)
    async with w.sessions() as db:
        for college, n in ((w.north, 2), (w.south, 5), (None, 1)):
            chat = Conversation(session_key=f"web:{college}", college_id=college)
            db.add(chat)
            await db.flush()
            for _ in range(n):
                db.add(
                    ConversationMessage(
                        conversation_id=chat.id, role="user", content="hostel fees?"
                    )
                )
        db.add(
            Escalation(
                sender="web:q",
                query_text="q",
                college_id=w.north,
                created_at=now - timedelta(days=2),
                due_at=now - timedelta(days=1),
            )
        )
        await db.commit()
    for who, questions, escalations in (
        ("north_staff", 2, 1),
        ("south_staff", 5, 0),
        ("trust_admin", 7, 1),
        ("root", 8, 1),
    ):
        async with w.client(who) as c:
            data = (await c.get("/api/dashboard")).json()
            assert data["kpis"]["questions"] == questions, who
            assert sum(d["questions"] for d in data["daily"]) == questions
            assert sum(h["count"] for h in data["heatmap"]) == questions
            assert sum(t["count"] for t in data["topics"]) == questions
            assert data["topics"][0]["key"] == "Hostel"
            assert data["kpis"]["overdue_escalations"] == escalations
            assert len(data["attention"]) == escalations
            total = (await c.get("/api/conversations")).json()["total"]
            assert total == {"root": 3, "trust_admin": 2}.get(who, 1)


@scenario
async def test_audit_trail_is_scoped(w):
    async with w.client("south_staff") as c:
        await c.post("/api/documents", data=form(w.south), files=text_file())
        rows = (await c.get("/api/audit")).json()["items"]
        assert {r["action"] for r in rows} == {"LOGIN", "DOCUMENT_UPLOADED"}
    async with w.client("north_staff") as c:
        rows = (await c.get("/api/audit")).json()["items"]
        assert {r["actor_name"] for r in rows} == {"north_staff"}


@scenario
async def test_old_database_is_upgraded_once(w):
    from api.core.schema_upgrade import bootstrap_accounts, upgrade_schema

    async with w.sessions() as db:
        db.add(
            College(
                college_name="Old College",
                email="old@example.com",
                hashed_password=HASH,
            )
        )
        await db.commit()
    for _ in range(2):
        async with w.db.bind.begin() as conn:
            await upgrade_schema(conn)
        async with w.sessions() as db:
            await bootstrap_accounts(db)
    async with w.sessions() as db:
        moved = select(func.count(User.id)).where(User.email == "old@example.com")
        assert (await db.execute(moved)).scalar() == 1
    async with w.client("old") as c:
        assert (await c.get("/api/auth/me")).json()["role"] == "ADMIN"


def test_old_columns_are_all_listed():
    """Each column the models add to an old table has an ALTER statement."""
    from api.core.schema_upgrade import _COLUMNS

    listed = {(t, c.split()[0]) for t, cols in _COLUMNS.items() for c in cols}
    for table, name in listed:
        from api.core.database import Base

        assert name in Base.metadata.tables[table].columns


@pytest.mark.parametrize(
    "text",
    [
        "I want to talk to a human counsellor about the hostel",
        "can I speak with someone",
        "Connect me to the admission office",
        "please call with your staff",
        "yaar kitta pesanum?",
        "counsellor venum",
    ],
)
def test_asking_for_a_person_is_recognised(text: str) -> None:
    from api.services.agent.nodes.router import HUMAN_REQUEST

    assert HUMAN_REQUEST.search(text)


@pytest.mark.parametrize(
    "text",
    [
        "When does TNEA counselling start?",
        "how many staff are in the CSE department",
        "Is there a human resources course?",
        "Can one person apply for two colleges?",
        "My friend will talk to me about cutoffs",
        "hostel venum, fees evlo?",
    ],
)
def test_ordinary_questions_do_not_call_a_person(text: str) -> None:
    from api.services.agent.nodes.router import HUMAN_REQUEST

    assert not HUMAN_REQUEST.search(text)


# ── knowledge gaps, saved answers, notifications, charts ─────────────────────

NO_ANSWER = "I don't have that information right now."


async def note(w, sender, question, answer=NO_ANSWER):
    from api.services.portal.gaps import note_answer

    async with w.sessions() as db:
        await note_answer(db, sender, question, answer)


@scenario
async def test_unanswered_questions_become_gaps(w):
    await note(w, "web:a", "What is the NEC hostel fee?")
    await note(w, "web:b", "hostel fee at NEC?")  # the same question
    await note(w, "web:c", "NEC bus to Erode? call me on 98765 43210")
    await note(w, "web:d", "NEC library?", "The library opens at 8.")
    await note(w, "web:e", "Is there a swimming pool")  # names no college
    async with w.client("north_staff") as c:
        page = (await c.get("/api/gaps")).json()
        assert [(g["times"], g["question"]) for g in page["items"]] == [
            (2, "What is the NEC hostel fee?"),
            (1, "NEC bus to Erode? call me on …"),
        ]
        hostel, bus = (g["id"] for g in page["items"])
        topics = (await c.get("/api/dashboard")).json()["unanswered"]
        assert {t["key"] for t in topics} >= {"Hostel"}
        # an upload for the question closes it
        r = await c.post(
            "/api/documents", data=form(w.north, gap_id=str(hostel)), files=text_file()
        )
        assert r.status_code == 201
        r = await c.patch(f"/api/gaps/{bus}", json={"status": "DISMISSED"})
        assert r.status_code == 200
        counts = (await c.get("/api/gaps")).json()["status_counts"]
        assert counts == {"ANSWERED": 1, "DISMISSED": 1}
    # asked again without an answer: the document did not help
    await note(w, "web:f", "NEC hostel fee")
    await note(w, "web:f", "NEC bus to Erode? call me on 98765 43211")
    async with w.client("north_staff") as c:
        counts = (await c.get("/api/gaps")).json()["status_counts"]
        assert counts == {"OPEN": 1, "DISMISSED": 1}
    async with w.client("south_staff") as c:
        assert (await c.get("/api/gaps")).json()["total"] == 0
        url = f"/api/gaps/{hostel}"
        assert (await c.patch(url, json={"status": "DISMISSED"})).status_code == 404
        data = form(w.south, gap_id=str(hostel))
        r = await c.post("/api/documents", data=data, files=text_file())
        assert r.status_code == 404
        assert (await c.get("/api/documents")).json()["total"] == 0
    async with w.client("north_auditor") as c:
        assert (await c.patch(url, json={"status": "DISMISSED"})).status_code == 403
    async with w.client("root") as c:
        assert (await c.get("/api/gaps")).json()["total"] == 3


@scenario
async def test_gaps_are_collected_from_earlier_chats_once(w):
    from api.services.portal.gaps import backfill

    async with w.sessions() as db:
        chat = Conversation(session_key="web:old", college_id=w.north)
        db.add(chat)
        await db.flush()
        for role, text in (
            ("user", "Bus from Erode?"),
            ("assistant", NO_ANSWER),
            ("user", "Hostel?"),
            ("assistant", "Yes, there is one."),
        ):
            db.add(
                ConversationMessage(conversation_id=chat.id, role=role, content=text)
            )
            await db.flush()
        await db.commit()
    for _ in range(2):
        await backfill(w.sessions)
    async with w.client("north_staff") as c:
        items = (await c.get("/api/gaps")).json()["items"]
        assert [(g["question"], g["times"]) for g in items] == [("Bus from Erode?", 1)]


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("I don't have the exact details for this at the moment.", True),
        ("• KCT: 180\n• CIT: I do not have that information.", True),
        ("I couldn’t find the bus timings.", True),
        ("The 2024 mark is not available in the provided data.", True),
        ("There is no mention of a swimming pool in the brochures.", True),
        ("The provided documents do not mention bus timings.", True),
        ("The IT cutoff is not listed in the official data.", True),
        ("There is no fee for SC students.", False),
        ("The fee does not include mess charges.", False),
        ("Seats are not available in round 3.", False),
        ("You do not have to produce a nativity certificate.", False),
        ("The hostel fee is Rs 85,000.", False),
        ("As an assistant I do not have a direct line, but staff will reply.", False),
    ],
)
def test_answers_without_an_answer_are_recognised(answer, expected):
    from api.services.portal.gaps import is_unanswered

    assert is_unanswered(answer) is expected


@scenario
async def test_a_reply_becomes_knowledge(w):
    body = {
        "question": "Is there a bus from Erode?",
        "answer": "Yes, bus 14 leaves Erode at 7:10.",
        "college_id": w.north,
        "category": "OTHER",
    }
    async with w.client("north_staff") as c:
        r = await c.post("/api/answers", json=body)
        assert r.status_code == 201, r.text
        doc = (await c.get(f"/api/documents/{r.json()['id']}")).json()
        assert (doc["status"], doc["title"]) == ("READY", body["question"])
        text = (await c.get(f"/api/documents/{doc['id']}/passages")).json()[0]
        assert "bus 14 leaves Erode" in text["text_content"]
    async with w.client("south_staff") as c:
        assert (await c.post("/api/answers", json=body)).status_code == 403
    async with w.client("north_auditor") as c:
        assert (await c.post("/api/answers", json=body)).status_code == 403


@scenario
async def test_suggested_reply_uses_public_documents_only(w):
    import api.services.portal.assistant as assistant

    prompts = []

    async def write(prompt):
        prompts.append(prompt)
        return "Rs 85,000 a year.\nUSED: 1" if "85,000" in prompt else "NO_ANSWER"

    assistant.generate_response_from_llm = write  # undone by the fixture
    async with w.sessions() as db:
        chat = Conversation(session_key="web:a", college_id=w.north)
        db.add(chat)
        await db.flush()
        db.add(
            ConversationMessage(
                conversation_id=chat.id, role="user", content="Is the mess included?"
            )
        )
        await db.commit()
    question = await ask_student(w, "web:a", "NEC hostel fee?")
    url = f"/api/escalations/{question.id}/draft"
    async with w.client("north_staff") as c:
        secret = form(w.north, title="Secret", visibility="INTERNAL")
        await c.post("/api/documents", data=secret, files=text_file("Secret 77,000"))
        assert (await c.post(url)).json() == {"draft": None, "sources": []}
        await c.post("/api/documents", data=form(w.north), files=text_file())
        async with w.client("south_staff") as s:
            await s.post(
                "/api/documents",
                data=form(w.south, title="South"),
                files=text_file("South 66,000"),
            )
            assert (await s.post(url)).status_code == 404
    async with w.client("north_staff") as c:
        r = (await c.post(url)).json()
        assert r == {"draft": "Rs 85,000 a year.", "sources": ["Hostel fees 2026"]}
        # nothing was sent or saved in the thread
        kinds = (await c.get(url.removesuffix("/draft"))).json()["thread"]
        assert [m["kind"] for m in kinds] == ["STUDENT"]
    assert sent_messages == []
    assert not any("77,000" in p or "66,000" in p for p in prompts)
    assert prompts and all("Is the mess included?" in p for p in prompts)


@scenario
async def test_new_questions_are_shared_out(w):
    async with w.sessions() as db:
        db.add(user("north_two", UserRole.STAFF, w.north))
        db.add(user("north_viewer", UserRole.STAFF, w.north, AccessLevel.VIEW))
        await db.commit()
    got = [await ask_student(w, f"web:{i}", f"NEC fees {i}?") for i in range(4)]
    async with w.sessions() as db:
        names = {
            r.id: r.name for r in (await db.execute(select(User.id, User.name))).all()
        }
    people = [names[e.assigned_to_id] for e in got]
    assert sorted(people) == ["north_staff", "north_staff", "north_two", "north_two"]
    # a department without staff: the nearest unit above answers
    from api.services.portal.assignees import next_responder

    async with w.sessions() as db:
        assert (await next_responder(db, w.cse)).college_id == w.north
    # no college: nobody is picked, the platform admin is told
    lost = await ask_student(w, "web:x", "connect me")
    assert lost.assigned_to_id is None
    async with w.client("root") as c:
        box = (await c.get("/api/notifications")).json()
        assert [n["target_id"] for n in box["items"]] == [lost.id]


@scenario
async def test_notifications_are_private_and_sent_once(w):
    from api.services.portal.notifications import sweep

    question = await ask_student(w, "web:a", "NEC fees?")
    async with w.sessions() as db:
        late = datetime.now(timezone.utc) - timedelta(hours=1)
        await db.execute(update(Escalation).values(due_at=late))
        await db.commit()
    async with w.client("north_staff") as c:
        soon = (datetime.now(timezone.utc) + timedelta(days=3)).date().isoformat()
        data = form(w.north, valid_until=soon)
        await c.post("/api/documents", data=data, files=text_file())
        for _ in range(2):
            async with w.sessions() as db:
                await sweep(db)
        box = (await c.get("/api/notifications")).json()
        assert box["unread"] == 3
        assert [n["title"] for n in box["items"]] == [
            "A document is about to expire",
            "A student is still waiting",
            "New question from a student",
        ]
        one = box["items"][0]["id"]
        await c.post("/api/notifications/read", params={"id": one})
        assert (await c.get("/api/notifications")).json()["unread"] == 2
    async with w.client("south_staff") as c:
        assert (await c.get("/api/notifications")).json()["items"] == []
        await c.post("/api/notifications/read")
    async with w.client("north_head") as c:  # the line manager hears about it
        items = (await c.get("/api/notifications")).json()["items"]
        assert [n["target_id"] for n in items] == [question.id]
    async with w.client("north_staff") as c:
        await c.post("/api/notifications/read")
        assert (await c.get("/api/notifications")).json()["unread"] == 0
    # losing access to escalations hides what was sent before
    async with w.sessions() as db:
        await db.execute(
            update(UserModuleAccess)
            .where(
                UserModuleAccess.user_id == w.ids["north_staff"],
                UserModuleAccess.module == Module.ESCALATIONS,
            )
            .values(access=AccessLevel.NONE)
        )
        await db.commit()
    async with w.client("north_staff") as c:
        items = (await c.get("/api/notifications")).json()["items"]
        assert {n["module"] for n in items} == {"DOCUMENTS"}


@scenario
async def test_demand_and_service_charts(w):
    now = datetime.now(timezone.utc)
    async with w.sessions() as db:
        for college, texts in (
            (w.north, ["NEC CSE or ECE?", "PSG cse cutoff", "is it good"]),
            (w.south, ["KCT mechanical fees"]),
        ):
            chat = Conversation(session_key=f"web:{college}", college_id=college)
            db.add(chat)
            await db.flush()
            for text in texts:
                db.add(
                    ConversationMessage(
                        conversation_id=chat.id, role="user", content=text
                    )
                )

        def question(hours_ago, answered_after=None, **extra):
            asked = now - timedelta(hours=hours_ago)
            replied = (
                asked + timedelta(hours=answered_after) if answered_after else None
            )
            return Escalation(
                sender="web:q",
                query_text="q",
                college_id=w.north,
                assigned_to_id=w.ids["north_staff"],
                created_at=asked,
                due_at=asked + timedelta(hours=24),
                first_reply_at=replied,
                **extra,
            )

        db.add_all(
            [
                question(50, 2, status="resolved"),  # in time
                question(50, 30),  # answered late
                question(100),  # late, no answer
                question(1),  # not due yet: not counted
            ]
        )
        await db.commit()
    async with w.client("north_staff") as c:
        data = (await c.get("/api/dashboard")).json()
    demand = {d["college"]: d["counts"] for d in data["demand"]}
    assert demand == {
        "North Engineering College": {"CSE": 1, "ECE": 1},
        "PSG": {"CSE": 1},
    }
    rate = {"on_time": 1, "total": 3}
    assert data["on_time_by_person"] == [{"name": "north_staff", **rate}]
    assert data["on_time_by_college"] == [{"name": "North Engineering College", **rate}]
    assert [a["count"] for a in data["ageing"]] == [1, 1, 1, 0]
    async with w.client("south_staff") as c:
        data = (await c.get("/api/dashboard")).json()
        assert [d["college"] for d in data["demand"]] == ["Kumaraguru"]
        assert data["on_time_by_college"] == data["on_time_by_person"] == []


@scenario
async def test_cutoff_history_covers_every_year(w):
    async with w.sessions() as db:
        for year, mark in ((2024, 190.0), (2025, None), (2023, 188.5)):
            db.add(
                TNEACutoff(
                    college_code="2711",
                    college_name=f"Kongu {year}",
                    branch_code="CS",
                    branch_name="COMPUTER SCIENCE AND ENGINEERING",
                    community="BC",
                    cutoff_mark=mark,
                    round_no=1,
                    academic_year=f"TNEA {year}",
                )
            )
        await db.commit()
    async with w.client("south_staff") as c:  # public data
        colleges = (await c.get("/api/tools/colleges")).json()
        assert colleges == [{"code": "2711", "name": "Kongu 2025"}]
        rows = (
            await c.get("/api/tools/cutoff-history", params={"college_code": "2711"})
        ).json()
        assert [(r["year"], r["mark"]) for r in rows] == [
            (2023, 188.5),
            (2024, 190.0),
            (2025, None),
        ]
    async with w.client() as c:
        assert (await c.get("/api/tools/colleges")).status_code == 401


# ── ratings, document use, exports ───────────────────────────────────────────


@scenario
async def test_students_rate_their_own_answers(w):
    session = "0f8fad5b-d9cb-469f-a165-70867728950e"
    async with w.sessions() as db:
        chat = Conversation(session_key=f"web:{session}", college_id=w.north)
        db.add(chat)
        await db.flush()
        question = ConversationMessage(
            conversation_id=chat.id, role="user", content="Mess timings?"
        )
        db.add(question)
        await db.flush()
        answer = ConversationMessage(
            conversation_id=chat.id, role="assistant", content="Ask the warden."
        )
        db.add(answer)
        await db.commit()
        asked, answered = question.id, answer.id
    body = {"session_id": session, "message_id": answered, "helpful": False}
    async with w.client() as c:
        for wrong in (
            {"session_id": "f" * 36},  # somebody else's chat
            {"message_id": asked},  # a question, not an answer
        ):
            r = await c.post("/chat/feedback", json={**body, **wrong})
            assert r.status_code == 404
        for _ in range(3):
            assert (await c.post("/chat/feedback", json=body)).status_code == 204
    async with w.client("north_staff") as c:
        data = (await c.get("/api/dashboard")).json()
        assert (data["answers_rated"], data["answers_helpful"]) == (1, 0)
        gaps = (await c.get("/api/gaps")).json()["items"]
        # a thumbs down puts the question on the list, once
        assert [(g["question"], g["times"]) for g in gaps] == [("Mess timings?", 1)]
    async with w.client("south_staff") as c:
        assert (await c.get("/api/dashboard")).json()["answers_rated"] == 0


@scenario
async def test_gap_about_another_college_is_not_ours(w):
    async with w.sessions() as db:
        db.add(Conversation(session_key="web:a", college_id=w.north))
        await db.commit()
    await note(w, "web:a", "And the bus timings?")
    await note(w, "web:a", "PSG Tech hostel fee?")
    async with w.client("north_staff") as c:
        items = (await c.get("/api/gaps")).json()["items"]
        assert [g["question"] for g in items] == ["And the bus timings?"]


@scenario
async def test_document_use_is_counted(w):
    from api.services.portal.usage import count_documents

    async with w.client("north_staff") as c:
        doc = (
            await c.post("/api/documents", data=form(w.north), files=text_file())
        ).json()["id"]
        before = (await c.get(f"/api/documents/{doc}")).json()
        assert (await c.get("/api/dashboard")).json()["unused_documents"] == 1
        async with w.sessions() as db:
            chunk = (await db.execute(select(DocumentChunk.id))).scalar()
            await count_documents(db, [chunk, chunk, 999_999])
            await count_documents(db, [])
        after = (await c.get(f"/api/documents/{doc}")).json()
        assert after["times_used"] == 1 and after["last_used_at"]
        assert after["updated_at"] == before["updated_at"]
        data = (await c.get("/api/dashboard")).json()
        assert data["top_documents"] == [{"key": "Hostel fees 2026", "count": 1}]
        assert data["unused_documents"] == 0


@scenario
async def test_channels_and_languages(w):
    async with w.sessions() as db:
        for key, texts in (
            ("whatsapp:919876543210", ["hostel fees evlo?", "விடுதி கட்டணம்?"]),
            ("web:a", ["Is Anna University good?"]),
        ):
            chat = Conversation(session_key=key, college_id=w.north)
            db.add(chat)
            await db.flush()
            for text in texts:
                db.add(
                    ConversationMessage(
                        conversation_id=chat.id, role="user", content=text
                    )
                )
        await db.commit()
    async with w.client("north_staff") as c:
        data = (await c.get("/api/dashboard")).json()
    assert {x["key"]: x["count"] for x in data["channels"]} == {
        "WhatsApp": 2,
        "Web chat": 1,
    }
    assert {x["key"]: x["count"] for x in data["languages"]} == {
        "Tamil": 1,
        "Tanglish": 1,
        "English": 1,
    }


@scenario
async def test_exports_are_scoped_and_safe(w):
    import csv
    import io

    await ask_student(w, "whatsapp:919876543210", '=HYPERLINK("http://x") NEC')
    await ask_student(w, "web:b", "South Arts College fees")

    async def rows(c, path):
        r = await c.get(path)
        assert r.status_code == 200, r.text
        assert r.headers["content-disposition"].startswith("attachment")
        return list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))

    async with w.client("north_staff") as c:
        (row,) = await rows(c, "/api/escalations/export")
        assert row["Question"].startswith("'=HYPERLINK")  # text, not a formula
        assert row["Student"] == "'+91 •••••• 3210"  # the number stays hidden
        r = await c.get("/api/escalations/export", params={"college_id": w.south})
        assert r.status_code == 403
        log = await rows(c, "/api/audit/export")
        assert {r["Who"] for r in log} == {"north_staff"}
        assert "List exported" in {r["Action"] for r in log}
    async with w.client() as c:
        assert (await c.get("/api/escalations/export")).status_code == 401


# ── chance meter and choice list review ──────────────────────────────────────


async def _seats(db):
    """40 seats a year that each rise by 1, and a few named ones."""

    def add(code, name, branch, branch_name, marks):
        for year, community in product(marks, ("OC", "BC")):
            db.add(
                TNEACutoff(
                    college_code=code,
                    college_name=name,
                    branch_code=branch,
                    branch_name=branch_name,
                    community=community,
                    cutoff_mark=marks[year],
                    academic_year=f"TNEA {year}",
                )
            )

    cse = "COMPUTER SCIENCE AND ENGINEERING"
    for i in range(40):
        low = 150.0 + i
        add(f"{3000 + i}", f"Filler {i}", "CS", cse, {2023: low, 2024: low + 1})
        add(f"{3000 + i}", f"Filler {i}", "CS", cse, {2025: low + 2})
    sri = "Sri Krishna College of Engineering and Technology (Autonomous), Coimbatore"
    add("2718", sri, "CS", cse, {2023: 187.0, 2024: 188.0, 2025: 189.0})
    add("2718", sri, "IT", "INFORMATION TECHNOLOGY", {2025: 180.0})
    psg = "PSG College of Technology (Autonomous) Peelamedu"
    add("2006", psg, "CM", f"{cse} (SS)", {2025: 198.0})
    add("2722", "Sri Krishna College of Technology", "CS", cse, {2024: 170.0})
    add("1", "Anna University - CEG Campus Guindy", "CS", cse, {2025: None})
    await db.commit()


@scenario
async def test_chance_follows_how_marks_moved(w):
    async with w.sessions() as db:
        await _seats(db)
    async with w.client("south_staff") as c:

        async def chance(code, cutoff):
            params = {"college_code": code, "cutoff": cutoff}
            return (await c.get("/api/tools/chance", params=params)).json()

        cse, it = await chance("2718", 189)
        # Every mark rose by 1, so last year's own mark is not enough.
        assert (cse["closing"], cse["year"], cse["label"]) == (
            189.0,
            2025,
            "Very unlikely",
        )
        assert it["label"] == "Very likely" and it["low"] == 1.0
        assert cse["college_name"].endswith("Engineering and Technology")
        assert (await chance("2718", 190))[0]["label"] == "Very likely"
        # Two years have passed since 2024: a rise of 2.
        assert (await chance("2722", 171))[0]["label"] == "Very unlikely"
        assert (await chance("2722", 172))[0]["label"] == "Very likely"
        assert (await chance("0001", 190))[0]["label"] == "No estimate"
        params = {"college_code": "2718", "cutoff": 201}
        assert (await c.get("/api/tools/chance", params=params)).status_code == 422
    async with w.client() as c:
        assert (await c.get("/api/tools/chance", params=params)).status_code == 401


@scenario
async def test_chance_in_the_chat_gives_every_number(w):
    """The number checker flags what the tool did not say, such as the gap."""
    from api.services.choice_review import chance_text, review_text
    from api.services.numeric_verifier import validate_numeric_facts

    async with w.sessions() as db:
        await _seats(db)
        text = await chance_text(db, "SKCET", "CSE", 185, "BC")
        assert "2718" in text and "closed at 189 in 2025, 4 above this mark" in text
        answer = "It closed 4 marks above yours, going by 3 years of lists."
        assert validate_numeric_facts(answer, text) == (True, [])
        assert "no official cutoff data for ECE" in await chance_text(
            db, "PSG Tech", "ECE", 185, "BC"
        )
        review = await review_text(db, "2718 IT\n2718 CS", 185, "BC")
        assert "Better seats are too low on the list" in review


@scenario
async def test_choice_list_review_reads_and_checks(w):
    async with w.sessions() as db:
        await _seats(db)
    async with w.client("south_staff") as c:

        async def review(*lines, cutoff=185):
            body = {"choices": "\n".join(lines), "cutoff": cutoff}
            return (await c.post("/api/tools/review", json=body)).json()

        data = await review(
            "1. 2718 - IT",
            "2) PSG Tech CSE",
            "3 2718 CS",
            "4. 2718 IT",
            "5. 2006 EC",
            "6. 1 CS",
            "7. SKCT computer science and engineering",
            "hello",
        )
        assert [(r["college_code"], r["branch_code"]) for r in data["choices"]] == [
            ("2718", "IT"),
            ("2006", "CM"),
            ("2718", "CS"),
            ("2718", "IT"),
            ("1", "CS"),
            ("2722", "CS"),
        ]
        assert [u["line"] for u in data["unread"]] == ["5. 2006 EC", "hello"]
        found = {f["title"]: f["detail"] for f in data["findings"]}
        assert "Choice 4 is a repeat" in found
        assert "Choices 2 and 3" in found["Better seats are too low on the list"]
        assert "choice 6" in found["No recent mark"]
        assert [r["position"] for r in data["choices"]] == [1, 2, 3, 4, 6, 7]
        assert "Choice 7" in found["Not in the 2025 marks"]
        assert data["suggestions"] == []

        good = await review("2718 CS", "2718 IT")
        assert [f["level"] for f in good["findings"]] == ["good"]
        risky = await review("2006 CSE", "2718 CS")
        assert [f["title"] for f in risky["findings"]] == ["No safe choice"]
        assert risky["suggestions"][0]["closing"] == 184.0
        assert all(s["label"] == "Very likely" for s in risky["suggestions"])

        file = {"file": ("list.txt", b"2718 CS\n2718 IT", "text/plain")}
        read = await c.post("/api/tools/read-list", files=file)
        assert read.json() == {"text": "2718 CS\n2718 IT"}
        # A table in a PDF comes out with every cell on its own line.
        cells = (
            "Code\nBranch\n1\n2718\nSri Krishna College\nCOMPUTER SCIENCE AND\n"
            "ENGINEERING\n189\n2\n2718\nSri Krishna College\nINFORMATION\n"
            "TECHNOLOGY\n180\nLock your choices before 5:00 PM"
        )
        file = {"file": ("table.txt", cells.encode(), "text/plain")}
        read = (await c.post("/api/tools/read-list", files=file)).json()["text"]
        assert [line[:10] for line in read.splitlines()] == ["1. 2718 CS", "2. 2718 IT"]
        again = await review(*read.splitlines())
        assert [r["branch_code"] for r in again["choices"]] == ["CS", "IT"]
        file = {"file": ("list.exe", b"MZ", "application/octet-stream")}
        assert (await c.post("/api/tools/read-list", files=file)).status_code >= 400


def test_refund_after_upward_has_its_own_answer():
    from api.services.faq_router import COLLEGE_CODES, match_instant_faq

    for question in (
        "I chose accept and upward and paid at TFC. Will I get a refund?",
        "upward movement fees refund how much",
        "can I get my money back after upward",
        "upward ku apram fees thirumba kidaikuma",
    ):
        answer, _ = match_instant_faq(question) or ("", [])
        assert "75%" in answer, question
    answer, _ = match_instant_faq("what is upward movement") or ("", [])
    assert "75%" not in answer and "Accept and Upward" in answer
    assert match_instant_faq("hostel fee refund rules") is None
    assert COLLEGE_CODES["skcet"]["code"] == "2718"
