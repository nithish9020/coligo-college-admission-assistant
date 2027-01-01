from api.routers.auth import router as auth_router
from api.routers.chat import router as chat_router
from api.routers.cutoff import router as cutoff_router
from api.routers.document import router as document_router
from api.routers.health import router as health_router
from api.routers.portal import portal_router
from api.routers.whatsapp import router as whatsapp_router

__all__ = [
    "auth_router",
    "chat_router",
    "cutoff_router",
    "document_router",
    "health_router",
    "portal_router",
    "whatsapp_router",
]
