"""The staff portal API. Everything here needs a portal sign-in."""

from fastapi import APIRouter

from api.routers.portal import auth, documents, knowledge, operations, people

portal_router = APIRouter(prefix="/api")
portal_router.include_router(auth.router)
portal_router.include_router(people.router)
portal_router.include_router(documents.router)
portal_router.include_router(operations.router)
portal_router.include_router(knowledge.router)
