"""Top-level API router aggregating domain route modules."""

from fastapi import APIRouter

from app.api.ai import router as ai_router
from app.api.allocations import router as allocations_router
from app.api.analytics import router as analytics_router
from app.api.cloud import router as cloud_router
from app.api.geo import router as geo_router
from app.api.health import router as health_router
from app.api.inventory import router as inventory_router
from app.api.requests import router as requests_router

api_router = APIRouter(prefix="/api")
api_router.include_router(health_router)
api_router.include_router(cloud_router)
api_router.include_router(requests_router)
api_router.include_router(inventory_router)
api_router.include_router(allocations_router)
api_router.include_router(ai_router)
api_router.include_router(analytics_router)
api_router.include_router(geo_router)
