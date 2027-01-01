from fastapi import APIRouter, Cookie, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.config import settings
from api.core.database import get_db
from api.core.deps import (
    ACCESS_COOKIE,
    REFRESH_COOKIE,
    client_ip,
    get_portal_user,
)
from api.models import College, User
from api.schemas.portal import ChangePasswordBody, LoginBody, Message, SessionUser
from api.services.portal import auth as service

router = APIRouter(prefix="/auth", tags=["Portal: sign-in"])


def _set_cookies(
    request: Request, response: Response, session: service.Session
) -> None:
    secure = (
        request.url.scheme == "https" or settings.ENVIRONMENT.lower() == "production"
    )
    for name, value, age in (
        (ACCESS_COOKIE, session.access_token, settings.ACCESS_TOKEN_MINUTES * 60),
        (REFRESH_COOKIE, session.refresh_token, settings.REFRESH_TOKEN_DAYS * 86400),
    ):
        response.set_cookie(
            name,
            value,
            max_age=age,
            httponly=True,
            samesite="lax",
            secure=secure,
            path="/api",
        )


async def _user(db: AsyncSession, user: User) -> SessionUser:
    item = SessionUser.model_validate(user)
    if user.college_id:
        college = await db.get(College, user.college_id)
        item.college_name = college.college_name if college else None
    return item


@router.post("/login", response_model=SessionUser)
async def login(
    body: LoginBody,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> SessionUser:
    session = await service.login(db, body.email, body.password, client_ip(request))
    _set_cookies(request, response, session)
    return await _user(db, session.user)


@router.post("/refresh", response_model=SessionUser)
async def refresh(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    token: str | None = Cookie(None, alias=REFRESH_COOKIE),
) -> SessionUser:
    session = await service.refresh(db, token, client_ip(request))
    _set_cookies(request, response, session)
    return await _user(db, session.user)


@router.post("/logout", response_model=Message)
async def logout(
    response: Response,
    db: AsyncSession = Depends(get_db),
    token: str | None = Cookie(None, alias=REFRESH_COOKIE),
) -> Message:
    await service.logout(db, token)
    for name in (ACCESS_COOKIE, REFRESH_COOKIE):
        response.delete_cookie(name, path="/api")
    return Message(message="Signed out")


@router.get("/me", response_model=SessionUser)
async def me(
    user: User = Depends(get_portal_user), db: AsyncSession = Depends(get_db)
) -> SessionUser:
    return await _user(db, user)


@router.post("/change-password", response_model=SessionUser)
async def change_password(
    body: ChangePasswordBody,
    request: Request,
    response: Response,
    user: User = Depends(get_portal_user),
    db: AsyncSession = Depends(get_db),
) -> SessionUser:
    session = await service.change_password(
        db, user, body.current_password, body.new_password, client_ip(request)
    )
    _set_cookies(request, response, session)
    return await _user(db, session.user)
