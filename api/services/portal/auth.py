"""Sign-in, token rotation and passwords (ported from InvoAI's AuthService)."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.access import UserStatus
from api.core.config import settings
from api.core.exceptions import (
    AccountLockedError,
    BadRequestError,
    InvalidCredentialsError,
    NotAuthenticatedError,
)
from api.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from api.models import RefreshToken, User
from api.services.portal.audit import record

MAX_FAILED = 5
LOCK_MINUTES = 15
MSG_BAD_LOGIN = "Incorrect email or password"
MSG_LOCKED = "Too many failed attempts. Try again in 15 minutes."
# Checked when the email is unknown, so both cases take the same time.
_DUMMY_HASH = hash_password("no-such-account")


@dataclass
class Session:
    user: User
    access_token: str
    refresh_token: str


def check_password_rules(password: str) -> None:
    if (
        len(password) < 8
        or not any(c.isalpha() for c in password)
        or not any(c.isdigit() for c in password)
    ):
        raise BadRequestError(
            "Use at least 8 characters, with both letters and numbers"
        )
    if len(password.encode()) > 72:
        raise BadRequestError("Use a password of at most 72 characters")


async def _issue(db: AsyncSession, user: User, now: datetime) -> Session:
    raw, token_hash = generate_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=token_hash,
            created_at=now,
            expires_at=now + timedelta(days=settings.REFRESH_TOKEN_DAYS),
        )
    )
    access = create_access_token(
        {"sub": str(user.id), "kind": "portal"}, settings.ACCESS_TOKEN_MINUTES
    )
    return Session(user, access, raw)


async def revoke_sessions(db: AsyncSession, user_id: int) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        # Backdated past the two-tab allowance in refresh().
        .values(revoked_at=datetime.now(timezone.utc) - timedelta(minutes=1))
    )


async def login(db: AsyncSession, email: str, password: str, ip: str | None) -> Session:
    stmt = select(User).where(
        func.lower(User.email) == email.strip().lower(), User.deleted_at.is_(None)
    )
    user = (await db.execute(stmt)).scalars().first()
    if user is None:
        verify_password(password, _DUMMY_HASH)
        raise InvalidCredentialsError(MSG_BAD_LOGIN)

    now = datetime.now(timezone.utc)
    if user.locked_until and user.locked_until > now:
        raise AccountLockedError(MSG_LOCKED)

    if not verify_password(password, user.password_hash):
        user.failed_login_attempts += 1
        locked = user.failed_login_attempts >= MAX_FAILED
        if locked:
            user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            user.failed_login_attempts = 0
        action = "ACCOUNT_LOCKED" if locked else "LOGIN_FAILED"
        record(
            db,
            user,
            action,
            "user",
            user.id,
            user.name,
            user.college_id,
            ip_address=ip,
        )
        await db.commit()
        if locked:
            raise AccountLockedError(MSG_LOCKED)
        raise InvalidCredentialsError(MSG_BAD_LOGIN)

    if user.status != UserStatus.ACTIVE:
        raise InvalidCredentialsError("This account has been deactivated")
    if user.access_expired(now):
        raise InvalidCredentialsError("Access to this account has ended")

    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    session = await _issue(db, user, now)
    record(
        db, user, "LOGIN", "user", user.id, user.name, user.college_id, ip_address=ip
    )
    await db.commit()
    return session


async def refresh(db: AsyncSession, raw: str | None, ip: str | None) -> Session:
    """Swap a refresh token for a new pair. Reusing an old one ends every
    session of that person, because it means the token was copied."""
    if not raw:
        raise NotAuthenticatedError("Please sign in")
    now = datetime.now(timezone.utc)
    stmt = (
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_token(raw))
        .with_for_update()
    )
    stored = (await db.execute(stmt)).scalars().first()
    if stored is None or stored.expires_at <= now:
        raise NotAuthenticatedError("Your session has ended. Please sign in again.")
    user = await db.get(User, stored.user_id)
    if stored.revoked_at is not None:
        # Two tabs can renew at the same moment; that is not theft.
        if now - stored.revoked_at > timedelta(seconds=20):
            await revoke_sessions(db, stored.user_id)
            if user:
                record(
                    db,
                    user,
                    "TOKEN_REUSE_DETECTED",
                    "user",
                    user.id,
                    user.name,
                    user.college_id,
                    ip_address=ip,
                )
            await db.commit()
            raise NotAuthenticatedError("Your session has ended. Please sign in again.")
    if (
        user is None
        or user.deleted_at is not None
        or user.status != UserStatus.ACTIVE
        or user.access_expired(now)
    ):
        raise NotAuthenticatedError("This account is no longer active")
    stored.revoked_at = stored.revoked_at or now
    session = await _issue(db, user, now)
    await db.commit()
    return session


async def logout(db: AsyncSession, raw: str | None) -> None:
    if raw:
        await db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.token_hash == hash_token(raw),
                RefreshToken.revoked_at.is_(None),
            )
            # Backdated past the two-tab allowance: a signed-out token is dead.
            .values(revoked_at=datetime.now(timezone.utc) - timedelta(minutes=1))
        )
        await db.commit()


async def change_password(
    db: AsyncSession, user: User, current: str, new: str, ip: str | None
) -> Session:
    if not verify_password(current, user.password_hash):
        raise BadRequestError("The current password is incorrect")
    check_password_rules(new)
    if verify_password(new, user.password_hash):
        raise BadRequestError("Choose a password you have not used before")
    now = datetime.now(timezone.utc)
    user.password_hash = hash_password(new)
    user.must_change_password = False
    await revoke_sessions(db, user.id)
    session = await _issue(db, user, now)
    record(
        db,
        user,
        "PASSWORD_CHANGED",
        "user",
        user.id,
        user.name,
        user.college_id,
        ip_address=ip,
    )
    await db.commit()
    return session
