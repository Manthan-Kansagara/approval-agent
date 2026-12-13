from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Human-Approved Workflow Agent"
    app_version: str = "0.1.0"
    app_env: str = "development"
    debug: bool = True
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5436/approval_agent"
    jwt_secret: str = "dev-only-insecure-secret-change-in-production-32bytes"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    refresh_cookie_name: str = "refresh_token"
    refresh_cookie_secure: bool | None = None
    refresh_cookie_samesite: Literal["lax", "strict", "none"] | None = None

    llm_provider: str = "groq"
    llm_model: str = "openai/gpt-oss-20b"
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    llm_timeout_seconds: float = 30.0

    langgraph_checkpointer: Literal["postgres", "memory"] = "postgres"

    mcp_enabled: bool = False
    mcp_server_url: str = "http://localhost:8010/mcp"
    mcp_timeout_seconds: float = 10.0

    langfuse_enabled: bool = False
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    max_tool_calls_per_run: int = 4
    credit_approval_admin_threshold: float = 100.0
    max_credit_amount: float = 500.0

    auth_rate_limit_max_requests: int = 10
    auth_rate_limit_window_seconds: int = 60
    refresh_rate_limit_max_requests: int = 60
    refresh_rate_limit_window_seconds: int = 60
    run_rate_limit_max_requests: int = 20
    run_rate_limit_window_seconds: int = 60
    max_request_body_bytes: int = 65536
    cors_origins: str = "http://localhost:5173"

    @property
    def postgres_conninfo(self) -> str:
        """Return a libpq-compatible PostgreSQL URI for LangGraph PostgresSaver."""
        return self.database_url.replace("postgresql+psycopg://", "postgresql://", 1)

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def effective_cookie_secure(self) -> bool:
        if self.refresh_cookie_secure is not None:
            return self.refresh_cookie_secure
        return self.app_env.lower() == "production"

    @property
    def effective_cookie_samesite(self) -> Literal["lax", "strict", "none"]:
        if self.refresh_cookie_samesite is not None:
            return self.refresh_cookie_samesite
        # Cross-origin deployments (for example Vercel -> Render over HTTPS) require SameSite=None.
        return "none" if self.effective_cookie_secure else "lax"


def validate_startup_settings(settings: Settings) -> None:
    """Fail fast at startup if required configuration is missing or unsafe."""
    if not settings.database_url.strip():
        raise RuntimeError("DATABASE_URL must be set and non-empty.")
    if not settings.jwt_secret.strip():
        raise RuntimeError("JWT_SECRET must be set and non-empty.")
    if settings.mcp_timeout_seconds <= 0:
        raise RuntimeError("MCP_TIMEOUT_SECONDS must be positive.")
    if settings.mcp_enabled and not settings.mcp_server_url.strip():
        raise RuntimeError("MCP_SERVER_URL must be set when MCP_ENABLED=true.")
    if settings.max_tool_calls_per_run <= 0:
        raise RuntimeError("MAX_TOOL_CALLS_PER_RUN must be positive.")
    if settings.credit_approval_admin_threshold < 0:
        raise RuntimeError("CREDIT_APPROVAL_ADMIN_THRESHOLD must be non-negative.")
    if (
        settings.max_credit_amount <= 0
        or settings.max_credit_amount < settings.credit_approval_admin_threshold
    ):
        raise RuntimeError(
            "MAX_CREDIT_AMOUNT must be positive and >= CREDIT_APPROVAL_ADMIN_THRESHOLD."
        )
    if (
        settings.auth_rate_limit_max_requests <= 0
        or settings.auth_rate_limit_window_seconds <= 0
        or settings.refresh_rate_limit_max_requests <= 0
        or settings.refresh_rate_limit_window_seconds <= 0
        or settings.run_rate_limit_max_requests <= 0
        or settings.run_rate_limit_window_seconds <= 0
    ):
        raise RuntimeError("Rate limit counts and windows must be positive.")
    if settings.effective_cookie_samesite == "none" and not settings.effective_cookie_secure:
        raise RuntimeError("REFRESH_COOKIE_SAMESITE='none' requires REFRESH_COOKIE_SECURE=true.")

    if settings.app_env.lower() == "production":
        if settings.debug:
            raise RuntimeError("DEBUG must be false in production.")
        if "postgres:postgres@localhost" in settings.database_url:
            raise RuntimeError("DATABASE_URL cannot use the local dev default in production.")
        if "dev-only-insecure-secret" in settings.jwt_secret or len(settings.jwt_secret) < 32:
            raise RuntimeError("JWT_SECRET must be a strong 32+ character secret in production.")
        origins = settings.cors_origins_list
        if not origins or "*" in origins:
            raise RuntimeError(
                "CORS_ORIGINS must specify explicit origins (not '*') in production."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
