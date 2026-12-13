import uuid
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.observability import build_tracing_recorder
from app.core.security import decode_access_token
from app.db.session import SessionLocal, get_db
from app.llm.base import LLMClient
from app.llm.provider import OpenAICompatibleLLMClient
from app.llm.traced import TracedLLMClient
from app.mcp.bridge import build_phase2_registry
from app.models.user import User, UserRole
from app.services.auth_service import get_user_by_id
from app.tools.registry import ToolRegistry

# auto_error=False lets our global AppError handler return a consistent 401 JSON body.
bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> User:
    """Validate the Bearer JWT and return the active authenticated user."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(
            status_code=401,
            code="NOT_AUTHENTICATED",
            message="Authentication credentials were not provided.",
        )

    payload = decode_access_token(credentials.credentials, settings)
    subject = payload.get("sub")
    if not isinstance(subject, str):
        raise AppError(
            status_code=401,
            code="INVALID_TOKEN",
            message="Invalid or expired access token.",
        )

    try:
        user_id = uuid.UUID(subject)
    except ValueError as exc:
        raise AppError(
            status_code=401,
            code="INVALID_TOKEN",
            message="Invalid or expired access token.",
        ) from exc

    user = get_user_by_id(db, user_id)
    if user is None:
        raise AppError(
            status_code=401,
            code="INVALID_TOKEN",
            message="Invalid or expired access token.",
        )

    if not user.is_active:
        raise AppError(
            status_code=403,
            code="ACCOUNT_INACTIVE",
            message="This account is inactive.",
        )

    # Store only user_id (never email) so request logs stay free of PII.
    request.state.user_id = str(user.id)
    return user


def require_reviewer(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Require an authenticated reviewer or admin user."""
    if current_user.role not in {UserRole.REVIEWER.value, UserRole.ADMIN.value}:
        raise AppError(
            status_code=403,
            code="FORBIDDEN",
            message="Reviewer privileges are required.",
        )
    return current_user


def require_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Require an authenticated admin user."""
    if current_user.role != UserRole.ADMIN.value:
        raise AppError(
            status_code=403,
            code="FORBIDDEN",
            message="Admin privileges are required.",
        )
    return current_user


def get_session_factory() -> Callable[[], Session]:
    """Return a factory creating independent DB sessions for background tasks."""
    return SessionLocal


def get_llm_client(settings: Annotated[Settings, Depends(get_settings)]) -> LLMClient:
    """Build the configured chat completion LLM provider with optional Langfuse tracing."""
    provider = OpenAICompatibleLLMClient(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
    )
    return TracedLLMClient(
        provider,
        tracer=build_tracing_recorder(settings),
        fallback_model_name=settings.llm_model,
    )


def get_tool_registry(settings: Annotated[Settings, Depends(get_settings)]) -> ToolRegistry:
    """Build the configured tool allowlist registry (bridged via MCP when enabled)."""
    return build_phase2_registry(settings, tracer=build_tracing_recorder(settings))
