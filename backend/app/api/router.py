"""Top-level API router aggregating versioned or domain routes."""

from fastapi import APIRouter

from app.api.health import router as health_router

api_router = APIRouter(prefix="/api")
api_router.include_router(health_router)
