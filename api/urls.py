"""Versioned API composition."""

from django.conf import settings
from ninja import NinjaAPI

from api.auth import AsyncJWTAuth
from api.errors import register_error_handlers
from api.health import router as health_router
from identity.api.router import router as identity_router
from market.api.router import router as market_router

api = NinjaAPI(
    title="Arman Sarmaye API",
    version="1.0.0",
    auth=AsyncJWTAuth(),
    # docs_decorator=protect_docs,
    docs_url="/docs" if settings.API_DOCS_ENABLED else None,
    openapi_url="/openapi.json" if settings.API_DOCS_ENABLED else None,
)
register_error_handlers(api)
api.add_router("", health_router)
api.add_router("/auth", identity_router)
api.add_router("/market", market_router)
