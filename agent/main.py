"""FastAPI application factory and entrypoint."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from agent.api.routes import (
    admin,
    auth,
    candidate,
    documents,
    processing,
    reports,
    verification,
)
from agent.core.config import get_settings
from agent.core.exceptions import AppError
from agent.core.logging import configure_logging, sanitize_mapping
from agent.database.session import check_db_connection
from agent.schemas.common import ErrorResponse, HealthResponse


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure local storage directories exist on startup."""
    settings = get_settings()
    logger = configure_logging(settings.log_level)
    settings.storage_path.mkdir(parents=True, exist_ok=True)
    settings.reports_path.mkdir(parents=True, exist_ok=True)
    logger.info("Starting %s v%s (%s)", settings.app_name, settings.app_version, settings.app_env)
    yield


def _register_exception_handlers(app: FastAPI) -> None:
    logger = configure_logging(get_settings().log_level)

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        payload = ErrorResponse(
            error_code=exc.error_code,
            message=exc.message,
            details=sanitize_mapping(exc.details),
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump())

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        payload = ErrorResponse(
            error_code="validation_error",
            message="Request validation failed",
            details={"errors": sanitize_mapping(exc.errors())},
        )
        return JSONResponse(status_code=422, content=payload.model_dump())

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, _exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception")
        payload = ErrorResponse(
            error_code="internal_error",
            message="An unexpected error occurred",
        )
        return JSONResponse(status_code=500, content=payload.model_dump())


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    logger = configure_logging(settings.log_level)

    application = FastAPI(
        title=settings.app_name,
        description="Candidate Background Verification Platform",
        version=settings.app_version,
        lifespan=lifespan,
    )

    _register_exception_handlers(application)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(auth.router)
    application.include_router(candidate.router)
    application.include_router(documents.router)
    application.include_router(processing.router)
    application.include_router(verification.router)
    application.include_router(reports.router)
    application.include_router(admin.router)

    @application.get("/")
    async def home():
        return {
            "status": "success",
            "message": "Candidate Background Verification Agent is running!",
        }

    @application.get("/health", response_model=HealthResponse)
    async def health_check() -> HealthResponse:
        """Verify application and database readiness."""
        try:
            check_db_connection()
            db_status = "connected"
        except Exception:
            logger.exception("Database health check failed")
            db_status = "unavailable"
        return HealthResponse(
            status="ok" if db_status == "connected" else "degraded",
            database=db_status,
            environment=settings.app_env,
            storage_backend=settings.storage_backend,
        )

    return application


app = create_app()
