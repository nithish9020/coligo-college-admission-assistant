"""Accounts, colleges, programmes and facilities."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from api.core.access import AccessLevel, AccessScope, Module, UserRole, UserStatus
from api.core.database import get_db
from api.core.deps import get_scope, require
from api.models import Course, Facility
from api.schemas.brochure_extraction import ApplyBrochureExtractionRequest
from api.schemas.course import CourseCreate, CourseResponse, CourseUpdate
from api.schemas.facility import FacilityCreate, FacilityResponse, FacilityUpdate
from api.schemas.portal import (
    CollegeCreate,
    CollegeResponse,
    CollegeUpdate,
    Message,
    Page,
    PasswordBody,
    UserCreate,
    UserResponse,
    UserUpdate,
)
from api.services import course_service, facility_service
from api.services.portal import colleges, users

router = APIRouter(tags=["Portal: people and colleges"])

view_users = require(Module.USERS)
edit_users = require(Module.USERS, AccessLevel.EDIT)
view_colleges = require(Module.COLLEGES)
edit_colleges = require(Module.COLLEGES, AccessLevel.EDIT)


# ── Users ────────────────────────────────────────────────────────────────────


@router.get("/users", response_model=Page[UserResponse])
async def list_users(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    search: str | None = Query(None, max_length=100),
    college_id: int | None = None,
    role: UserRole | None = None,
    user_status: UserStatus | None = Query(None, alias="status"),
    scope: AccessScope = Depends(view_users),
    db: AsyncSession = Depends(get_db),
) -> Page[UserResponse]:
    return await users.list_users(
        db, scope, page, size, search, college_id, role, user_status
    )


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: UserCreate,
    scope: AccessScope = Depends(edit_users),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    return await users.create_user(db, scope, body)


@router.patch("/users/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: int,
    body: UserUpdate,
    scope: AccessScope = Depends(edit_users),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    return await users.update_user(db, scope, user_id, body)


@router.post("/users/{user_id}/password", response_model=Message)
async def reset_password(
    user_id: int,
    body: PasswordBody,
    scope: AccessScope = Depends(edit_users),
    db: AsyncSession = Depends(get_db),
) -> Message:
    await users.reset_password(db, scope, user_id, body.password)
    return Message(message="Password reset")


@router.delete("/users/{user_id}", response_model=Message)
async def delete_user(
    user_id: int,
    scope: AccessScope = Depends(edit_users),
    db: AsyncSession = Depends(get_db),
) -> Message:
    await users.delete_user(db, scope, user_id)
    return Message(message="Account removed")


# ── Colleges ─────────────────────────────────────────────────────────────────


async def _one(
    db: AsyncSession, scope: AccessScope, college_id: int
) -> CollegeResponse:
    await colleges.get_college(db, scope, college_id)
    return next(
        c for c in await colleges.list_colleges(db, scope) if c.id == college_id
    )


@router.get("/colleges", response_model=list[CollegeResponse])
async def list_colleges(
    # Every page needs the college picker, so this needs no module access; the
    # list itself is limited to the person's own reach.
    scope: AccessScope = Depends(get_scope),
    db: AsyncSession = Depends(get_db),
) -> list[CollegeResponse]:
    return await colleges.list_colleges(db, scope)


@router.post(
    "/colleges", response_model=CollegeResponse, status_code=status.HTTP_201_CREATED
)
async def create_college(
    body: CollegeCreate,
    scope: AccessScope = Depends(edit_colleges),
    db: AsyncSession = Depends(get_db),
) -> CollegeResponse:
    return await colleges.create_college(db, scope, body)


@router.patch("/colleges/{college_id}", response_model=CollegeResponse)
async def update_college(
    college_id: int,
    body: CollegeUpdate,
    scope: AccessScope = Depends(edit_colleges),
    db: AsyncSession = Depends(get_db),
) -> CollegeResponse:
    await colleges.update_college(db, scope, college_id, body)
    return await _one(db, scope, college_id)


@router.delete("/colleges/{college_id}", response_model=Message)
async def delete_college(
    college_id: int,
    scope: AccessScope = Depends(edit_colleges),
    db: AsyncSession = Depends(get_db),
) -> Message:
    await colleges.delete_college(db, scope, college_id)
    return Message(message="Unit removed")


@router.post("/colleges/{college_id}/apply-extraction", response_model=CollegeResponse)
async def apply_extraction(
    college_id: int,
    body: ApplyBrochureExtractionRequest,
    scope: AccessScope = Depends(edit_colleges),
    db: AsyncSession = Depends(get_db),
) -> CollegeResponse:
    await colleges.apply_extraction(db, scope, college_id, body)
    return await _one(db, scope, college_id)


# ── Programmes and facilities of a college ───────────────────────────────────


@router.get("/colleges/{college_id}/courses", response_model=list[CourseResponse])
async def list_courses(
    college_id: int,
    scope: AccessScope = Depends(view_colleges),
    db: AsyncSession = Depends(get_db),
) -> list[Course]:
    scope.assert_can_access(college_id)
    return await course_service.list_courses(db, college_id)


@router.post(
    "/colleges/{college_id}/courses",
    response_model=CourseResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_course(
    college_id: int,
    body: CourseCreate,
    scope: AccessScope = Depends(edit_colleges),
    db: AsyncSession = Depends(get_db),
) -> Course:
    await colleges.get_college(db, scope, college_id)
    return await course_service.create_course(db, college_id, body)


@router.patch(
    "/colleges/{college_id}/courses/{course_id}", response_model=CourseResponse
)
async def update_course(
    college_id: int,
    course_id: int,
    body: CourseUpdate,
    scope: AccessScope = Depends(edit_colleges),
    db: AsyncSession = Depends(get_db),
) -> Course:
    scope.assert_can_access(college_id)
    return await course_service.update_course(db, college_id, course_id, body)


@router.delete("/colleges/{college_id}/courses/{course_id}", response_model=Message)
async def delete_course(
    college_id: int,
    course_id: int,
    scope: AccessScope = Depends(edit_colleges),
    db: AsyncSession = Depends(get_db),
) -> Message:
    scope.assert_can_access(college_id)
    await course_service.delete_course(db, college_id, course_id)
    return Message(message="Programme removed")


@router.get("/colleges/{college_id}/facilities", response_model=list[FacilityResponse])
async def list_facilities(
    college_id: int,
    scope: AccessScope = Depends(view_colleges),
    db: AsyncSession = Depends(get_db),
) -> list[Facility]:
    scope.assert_can_access(college_id)
    return await facility_service.list_facilities(db, college_id)


@router.post(
    "/colleges/{college_id}/facilities",
    response_model=FacilityResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_facility(
    college_id: int,
    body: FacilityCreate,
    scope: AccessScope = Depends(edit_colleges),
    db: AsyncSession = Depends(get_db),
) -> Facility:
    await colleges.get_college(db, scope, college_id)
    return await facility_service.create_facility(db, college_id, body)


@router.patch(
    "/colleges/{college_id}/facilities/{facility_id}", response_model=FacilityResponse
)
async def update_facility(
    college_id: int,
    facility_id: int,
    body: FacilityUpdate,
    scope: AccessScope = Depends(edit_colleges),
    db: AsyncSession = Depends(get_db),
) -> Facility:
    scope.assert_can_access(college_id)
    return await facility_service.update_facility(db, college_id, facility_id, body)


@router.delete(
    "/colleges/{college_id}/facilities/{facility_id}", response_model=Message
)
async def delete_facility(
    college_id: int,
    facility_id: int,
    scope: AccessScope = Depends(edit_colleges),
    db: AsyncSession = Depends(get_db),
) -> Message:
    scope.assert_can_access(college_id)
    await facility_service.delete_facility(db, college_id, facility_id)
    return Message(message="Facility removed")
