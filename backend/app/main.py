"""FastAPI application factory and process health endpoints."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1 import router as api_v1_router
from app.config import Settings, get_settings
from app.core.exceptions import ApiError
from app.core.logging import configure_logging
from app.core.request_context import RequestContextMiddleware, current_request_id
from app.database.session import create_database_engine, create_session_factory

logger = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    status: str


class ReadinessResponse(BaseModel):
    status: str
    database: str


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create an application instance with isolated settings and database resources."""
    configure_logging()
    app_settings = settings or get_settings()
    engine = create_database_engine(app_settings.database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        engine.dispose()

    app = FastAPI(
        title="AI E-commerce Operations Brain API",
        version="0.2.0",
        lifespan=lifespan,
    )
    app.state.settings = app_settings
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.add_middleware(RequestContextMiddleware)
    app.include_router(api_v1_router)

    @app.exception_handler(ApiError)
    async def handle_api_error(_: Request, error: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            headers=error.headers,
            content={
                "error": {
                    "code": error.code,
                    "message": error.message,
                    "details": [],
                    "request_id": current_request_id(),
                }
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(_: Request, error: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            headers=error.headers,
            content={
                "error": {
                    "code": f"HTTP_{error.status_code}",
                    "message": "The request could not be processed.",
                    "details": [],
                    "request_id": current_request_id(),
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "The request could not be processed.",
                    "details": [],
                    "request_id": current_request_id(),
                }
            },
        )

    @app.get("/health", response_model=HealthResponse, tags=["health"])
    def health_check() -> HealthResponse:
        """Report process liveness without depending on external services."""
        return HealthResponse(status="ok")

    @app.get("/health/ready", response_model=ReadinessResponse, tags=["health"])
    def readiness_check(request: Request) -> ReadinessResponse | JSONResponse:
        """Report readiness only when PostgreSQL accepts a lightweight query."""
        try:
            with request.app.state.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            logger.error("database_readiness_failed")
            return JSONResponse(
                status_code=503,
                content={
                    "error": {
                        "code": "DATABASE_UNAVAILABLE",
                        "message": "The service is not ready.",
                        "details": [],
                        "request_id": current_request_id(),
                    }
                },
            )
        return ReadinessResponse(status="ready", database="ok")

    return app


app = create_app()
