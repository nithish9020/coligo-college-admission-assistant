"""Lists as CSV files that open in Excel."""

import csv
import io
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Response
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.access import AccessScope
from api.models.escalation import EscalationPriority
from api.services.portal import insights
from api.services.portal.audit import record
from api.services.portal.escalations import list_escalations

MAX_ROWS = 10_000
IST = timezone(timedelta(hours=5, minutes=30))


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.astimezone(IST).strftime("%Y-%m-%d %H:%M")
    text = str(value)
    # Student text must never run as a formula in the spreadsheet.
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def csv_file(name: str, head: list[str], rows: Iterable[list[Any]]) -> Response:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(head)
    writer.writerows([_cell(v) for v in row] for row in rows)
    today = datetime.now(IST).date().isoformat()
    return Response(
        out.getvalue().encode("utf-8-sig"),  # the mark makes Excel read Tamil
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}-{today}.csv"',
            "Cache-Control": "private, no-store",
        },
    )


async def _note(
    db: AsyncSession, scope: AccessScope, what: str, college_id: int | None, n: int
) -> None:
    college = college_id or scope.college_id
    record(db, scope, "LIST_EXPORTED", "export", None, f"{what}, {n} rows", college)
    await db.commit()


async def escalations_csv(
    db: AsyncSession,
    scope: AccessScope,
    college_id: int | None,
    status: str | None,
    priority: EscalationPriority | None,
    mine: bool,
    overdue: bool,
    search: str | None,
) -> Response:
    page = await list_escalations(
        db, scope, 1, MAX_ROWS, college_id, status, priority, mine, overdue, search
    )
    await _note(db, scope, "Escalations", college_id, len(page.items))
    return csv_file(
        "escalations",
        [
            "Number",
            "Student",
            "Channel",
            "Question",
            "Reason",
            "College",
            "Status",
            "Priority",
            "Assigned to",
            "Asked",
            "Due",
            "First reply",
            "Resolved",
        ],
        (
            [
                e.id,
                e.sender,
                e.channel,
                e.query_text,
                e.reason,
                e.college_name,
                e.status.replace("_", " "),
                e.priority.value.lower(),
                e.assigned_to_name,
                e.created_at,
                e.due_at,
                e.first_reply_at,
                e.resolved_at,
            ]
            for e in page.items
        ),
    )


async def audit_csv(
    db: AsyncSession,
    scope: AccessScope,
    college_id: int | None,
    target_type: str | None,
    search: str | None,
) -> Response:
    page = await insights.list_audit(
        db, scope, 1, MAX_ROWS, college_id, target_type, search
    )
    await _note(db, scope, "Activity log", college_id, len(page.items))
    return csv_file(
        "activity-log",
        ["When", "Who", "Role", "Action", "Record", "College", "Changes", "Address"],
        (
            [
                a.created_at,
                a.actor_name,
                a.actor_role,
                a.action.replace("_", " ").capitalize(),
                a.target_name,
                a.college_name,
                "; ".join(
                    f"{k}: {v[0]} > {v[1]}" for k, v in (a.changes or {}).items()
                ),
                a.ip_address,
            ]
            for a in page.items
        ),
    )
