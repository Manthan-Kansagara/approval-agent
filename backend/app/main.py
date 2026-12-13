from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.audit import router as audit_router
from app.api.auth import router as auth_router
from app.api.health import health_router, root_router
from app.api.runs import router as runs_router
from app.core.config import Settings, get_settings, validate_startup_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, get_logger, request_logging_middleware
from app.core.security_headers import (
    make_body_size_middleware,
    make_security_headers_middleware,
)
from app.services.langgraph_workflow import ensure_postgres_checkpointer_setup

logger = get_logger("app.main")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    app_settings = settings or get_settings()
    configure_logging(app_settings.log_level)
    validate_startup_settings(app_settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if app_settings.app_env.lower() != "test":
            try:
                ensure_postgres_checkpointer_setup(app_settings)
            except Exception as exc:
                logger.warning("checkpointer_startup_setup_skipped err=%s", type(exc).__name__)
        yield

    application = FastAPI(
        title=app_settings.app_name,
        version=app_settings.app_version,
        debug=app_settings.debug,
        lifespan=lifespan,
    )

    # Middleware registered last runs outermost, so CORS and security headers wrap all responses.
    application.middleware("http")(
        make_body_size_middleware(max_bytes=app_settings.max_request_body_bytes)
    )
    application.middleware("http")(request_logging_middleware)
    application.middleware("http")(
        make_security_headers_middleware(is_production=app_settings.app_env.lower() == "production")
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
    )

    register_exception_handlers(application)

    application.include_router(root_router)
    application.include_router(health_router, prefix="/api/v1")
    application.include_router(auth_router, prefix="/api/v1")
    application.include_router(runs_router, prefix="/api/v1")
    application.include_router(audit_router, prefix="/api/v1")

    return application


app = create_app()
