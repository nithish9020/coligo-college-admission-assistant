"""Bring an existing database up to the portal's schema, safely and repeatedly.

This project has no migration tool: new tables come from ``create_all``. Columns
added to tables that already exist are listed here. Every statement is
idempotent and none of them removes data.
"""

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from api.core.access import AccessLevel, Module, UserRole
from api.core.config import Settings, settings
from api.core.logging import get_logger
from api.core.security import hash_password

logger = get_logger(__name__)

_COLUMNS = {
    "colleges": (
        "parent_id INTEGER REFERENCES colleges(id)",
        "managed_by_id INTEGER REFERENCES colleges(id)",
        "entity_type VARCHAR(20) NOT NULL DEFAULT 'COLLEGE'",
        "code VARCHAR(20)",
        "short_name VARCHAR(60)",
        "deleted_at TIMESTAMPTZ",
    ),
    "documents": (
        "college_id INTEGER REFERENCES colleges(id)",
        "visibility VARCHAR(20) NOT NULL DEFAULT 'PUBLIC'",
    ),
    "conversations": ("college_id INTEGER REFERENCES colleges(id) ON DELETE SET NULL",),
    "conversation_messages": ("helpful BOOLEAN",),
    "college_documents": (
        "times_used INTEGER NOT NULL DEFAULT 0",
        "last_used_at TIMESTAMPTZ",
    ),
    "escalations": (
        "college_id INTEGER REFERENCES colleges(id) ON DELETE SET NULL",
        "reason VARCHAR(200)",
        "priority VARCHAR(10) NOT NULL DEFAULT 'NORMAL'",
        "assigned_to_id INTEGER REFERENCES portal_users(id) ON DELETE SET NULL",
        "due_at TIMESTAMPTZ",
        "first_reply_at TIMESTAMPTZ",
        "level INTEGER NOT NULL DEFAULT 1",
    ),
}

_STATEMENTS = (
    "ALTER TABLE colleges ALTER COLUMN email DROP NOT NULL",
    "ALTER TABLE colleges ALTER COLUMN hashed_password DROP NOT NULL",
    "CREATE INDEX IF NOT EXISTS ix_colleges_parent_id ON colleges (parent_id)",
    "CREATE INDEX IF NOT EXISTS ix_documents_college_id ON documents (college_id)",
    "CREATE INDEX IF NOT EXISTS ix_conversations_college_id "
    "ON conversations (college_id)",
    "CREATE INDEX IF NOT EXISTS ix_escalations_college_id ON escalations (college_id)",
    "CREATE INDEX IF NOT EXISTS ix_conversation_messages_created "
    "ON conversation_messages (created_at)",
)


async def upgrade_schema(conn: AsyncConnection) -> None:
    """Run after ``create_all`` (the new tables must exist for the references)."""
    for table, columns in _COLUMNS.items():
        for column in columns:
            await conn.execute(
                text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column}")
            )
    for statement in _STATEMENTS:
        await conn.execute(text(statement))


def _full_access() -> list:  # type: ignore[type-arg]
    from api.models import UserModuleAccess

    return [UserModuleAccess(module=m, access=AccessLevel.EDIT) for m in Module]


async def bootstrap_accounts(db: AsyncSession) -> None:
    """Create the first super admin, and move old college logins to accounts."""
    from api.models import College, User

    email = settings.ADMIN_EMAIL.strip().lower()
    admins = select(func.count(User.id)).where(
        User.role == UserRole.SUPER_ADMIN, User.deleted_at.is_(None)
    )
    if not (await db.execute(admins)).scalar():
        password = settings.ADMIN_PASSWORD
        is_hash = password.startswith(("$2a$", "$2b$"))
        db.add(
            User(
                college_id=None,
                employee_id="ADMIN",
                name="Platform admin",
                email=email,
                password_hash=password if is_hash else hash_password(password),
                role=UserRole.SUPER_ADMIN,
                # The published default must be replaced at the first sign-in.
                must_change_password=password
                == Settings.model_fields["ADMIN_PASSWORD"].default,
                module_access=_full_access(),
            )
        )
        logger.info("super_admin_created")

    # Includes deleted accounts, so a removed login never comes back.
    taken = {e for (e,) in (await db.execute(select(func.lower(User.email)))).all()}
    legacy = select(College).where(
        College.email.is_not(None), College.hashed_password.is_not(None)
    )
    for college in (await db.execute(legacy)).scalars():
        login = (college.email or "").strip().lower()
        if not login or login in taken or login == email:
            continue
        taken.add(login)
        db.add(
            User(
                college_id=college.id,
                employee_id="ADMIN",
                name=college.contact_person or f"{college.college_name} admin",
                email=login,
                phone_number=college.contact_phone,
                password_hash=college.hashed_password or "",
                role=UserRole.ADMIN,
                must_change_password=False,
                module_access=_full_access(),
            )
        )
        logger.info("college_login_moved_to_account", college_id=college.id)
    await db.commit()
