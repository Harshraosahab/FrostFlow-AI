"""FastAPI application entry point and MongoDB lifecycle management."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings
from app.core.database import DatabaseManager
from app.core.exceptions import register_exception_handlers


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Initialize and cleanly tear down shared application resources."""
    settings = get_settings()
    db_manager = DatabaseManager(settings)
    application.state.db_manager = db_manager
    await db_manager.connect()
    try:
        yield
    finally:
        await db_manager.close()


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    settings = get_settings()

    application = FastAPI(
        title=settings.app_name,
        version="0.3.0",
        description=(
            "FrostFlow AI winter relief demand forecasting and resource allocation API."
        ),
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    register_exception_handlers(application)
    application.include_router(api_router)

    return application


app = create_app()
