from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.access import (
    AccessLevel,
    AccessScope,
    Module,
    UserStatus,
    bind_scope,
)
from api.core.database import get_db
from api.core.exceptions import NotAuthenticatedError, NotAuthorizedError
from api.core.security import decode_access_token
from api.models import User

bearer_scheme = HTTPBearer(auto_error=False)
# Named for this app: cookies are shared between ports on localhost.
ACCESS_COOKIE = "coligo_access"
REFRESH_COOKIE = "coligo_refresh"


@dataclass
class AuthenticatedUser:
    role: str  # "admin"
    email: str


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedUser:
    """Decode the bearer token and return the authenticated principal.

    Raises NotAuthenticatedError if the token is missing, malformed, or expired —
    handled globally in main.py and mapped to HTTP 401.
    """
    if credentials is None:
        raise NotAuthenticatedError("Missing authentication token")

    payload = decode_access_token(credentials.credentials)
    if payload is None:
        raise NotAuthenticatedError("Invalid or expired authentication token")

    role = payload.get("role")
    email = payload.get("email")
    if role != "admin" or not email:
        raise NotAuthenticatedError("Malformed authentication token")

    return AuthenticatedUser(role=role, email=email)


async def get_current_admin(
    user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    """Require the caller to be the platform admin."""
    if user.role != "admin":
        raise NotAuthorizedError("This action requires an admin account")
    return user


# ── Staff portal ─────────────────────────────────────────────────────────────
# The functions above serve service tokens (ingestion scripts and the
# evaluation kit). People sign in to the portal and use the ones below.


async def get_portal_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """The signed-in person, re-read from the database on every request so a
    deactivated or expired account stops working at once."""
    token = request.cookies.get(ACCESS_COOKIE)
    if not token and credentials:
        token = credentials.credentials
    payload = decode_access_token(token) if token else None
    if payload is None or payload.get("kind") != "portal":
        raise NotAuthenticatedError("Please sign in")
    user = await db.get(User, int(payload["sub"]))
    if (
        user is None
        or user.deleted_at is not None
        or user.status != UserStatus.ACTIVE
        or user.access_expired(datetime.now(timezone.utc))
    ):
        raise NotAuthenticatedError("This account is no longer active")
    return user


async def get_scope(
    request: Request,
    user: User = Depends(get_portal_user),
    db: AsyncSession = Depends(get_db),
) -> AccessScope:
    """Work out which colleges the person can reach and enforce it on ``db``."""
    from api.services.portal.colleges import reachable_college_ids

    if user.must_change_password:
        raise NotAuthorizedError("Choose a new password before continuing")
    ids: frozenset[int] = frozenset()
    if user.college_id is not None:
        ids = await reachable_college_ids(db, user.college_id)
    scope = AccessScope(
        user_id=user.id,
        role=user.role,
        user_name=user.name,
        college_id=user.college_id,
        college_ids=ids,
        module_access={m.module: m.access for m in user.module_access},
        ip_address=client_ip(request),
    )
    bind_scope(db, scope)
    return scope


def require(
    module: Module, level: AccessLevel = AccessLevel.VIEW
) -> Callable[..., Coroutine[None, None, AccessScope]]:
    async def checker(scope: AccessScope = Depends(get_scope)) -> AccessScope:
        scope.assert_module(module, level)
        return scope

    return checker


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None
