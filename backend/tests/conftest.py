import os
from collections.abc import Callable, Generator

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.api.auth import auth_rate_limiter, refresh_rate_limiter
from app.api.deps import get_llm_client, get_session_factory
from app.api.runs import run_rate_limiter
from app.core.config import Settings, get_settings
from app.core.security import create_access_token, hash_password
from app.db.base import Base
from app.db.session import get_db
from app.llm.base import LLMResult, LLMUnavailableError, Message
from app.main import create_app
from app.models.user import User, UserRole
from app.schemas.workflow import ClassificationOutput, RequestCategory, RequestUrgency

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5436/approval_agent_test",
)


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    return Settings(
        app_env="test",
        langgraph_checkpointer="memory",
        debug=False,
        database_url=TEST_DATABASE_URL,
        jwt_secret="test-only-jwt-secret-minimum-32-bytes-long",
        jwt_algorithm="HS256",
        access_token_expire_minutes=30,
    )


@pytest.fixture(scope="session")
def test_engine() -> Generator[Engine, None, None]:
    engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture(autouse=True)
def reset_rate_limiters() -> Generator[None, None, None]:
    for limiter in (auth_rate_limiter, refresh_rate_limiter, run_rate_limiter):
        limiter.reset()
    yield
    for limiter in (auth_rate_limiter, refresh_rate_limiter, run_rate_limiter):
        limiter.reset()


@pytest.fixture
def db_session(test_engine: Engine) -> Generator[Session, None, None]:
    connection = test_engine.connect()
    transaction = connection.begin()
    # create_savepoint lets service code call db.commit() without ending the outer test transaction.
    testing_session_local = sessionmaker(
        bind=connection,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    session = testing_session_local()
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


class FakeLLMClient:
    """Deterministic in-memory LLM client used in automated tests (no network calls)."""

    def __init__(
        self,
        *,
        canned_payload: BaseModel | None = None,
        responses: list[BaseModel | Exception] | None = None,
        fail_with: str | None = None,
    ) -> None:
        self.canned_payload: BaseModel = canned_payload or ClassificationOutput(
            category=RequestCategory.ORDER_ISSUE,
            urgency=RequestUrgency.MEDIUM,
            confidence=0.92,
            rationale="Customer is reporting a delayed order.",
        )
        self._responses = list(responses) if responses is not None else []
        self.fail_with = fail_with
        self.calls: list[dict[str, object]] = []

    def generate(
        self,
        *,
        system: str,
        messages: list[Message],
        response_schema: type[BaseModel] | None = None,
        timeout_s: float = 30,
    ) -> LLMResult:
        self.calls.append(
            {
                "system": system,
                "messages": list(messages),
                "response_schema": response_schema,
                "timeout_s": timeout_s,
            }
        )
        if self.fail_with is not None:
            raise LLMUnavailableError(self.fail_with)

        item = self._responses.pop(0) if self._responses else self.canned_payload

        if isinstance(item, Exception):
            raise item

        content = item.model_dump_json()
        try:
            parsed = (
                response_schema.model_validate(item.model_dump())
                if response_schema is not None
                else None
            )
        except ValidationError as exc:
            raise LLMUnavailableError("LLM output failed schema validation.") from exc
        return LLMResult(
            content=content,
            model="fake-llm",
            input_tokens=42,
            output_tokens=18,
            latency_ms=4.5,
            parsed=parsed,
        )


@pytest.fixture
def fake_llm_client() -> FakeLLMClient:
    return FakeLLMClient()


@pytest.fixture
def client(
    db_session: Session,
    test_settings: Settings,
    fake_llm_client: FakeLLMClient,
) -> Generator[TestClient, None, None]:
    app = create_app(settings=test_settings)

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    def override_get_settings() -> Settings:
        return test_settings

    def override_get_session_factory() -> Callable[[], Session]:
        return sessionmaker(
            bind=db_session.connection(),
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = override_get_settings

    def override_get_llm_client() -> FakeLLMClient:
        return fake_llm_client

    app.dependency_overrides[get_session_factory] = override_get_session_factory
    app.dependency_overrides[get_llm_client] = override_get_llm_client
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def requester_user(db_session: Session) -> User:
    user = User(
        email="requester@example.com",
        full_name="Requester User",
        password_hash=hash_password("Password123!"),
        role=UserRole.REQUESTER.value,
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def reviewer_user(db_session: Session) -> User:
    user = User(
        email="reviewer@example.com",
        full_name="Reviewer User",
        password_hash=hash_password("ReviewerPassword123!"),
        role=UserRole.REVIEWER.value,
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def admin_user(db_session: Session) -> User:
    user = User(
        email="admin@example.com",
        full_name="Admin User",
        password_hash=hash_password("AdminPassword123!"),
        role=UserRole.ADMIN.value,
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def requester_auth_headers(requester_user: User, test_settings: Settings) -> dict[str, str]:
    token = create_access_token(
        subject=str(requester_user.id),
        role=requester_user.role,
        settings=test_settings,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def reviewer_auth_headers(reviewer_user: User, test_settings: Settings) -> dict[str, str]:
    token = create_access_token(
        subject=str(reviewer_user.id),
        role=reviewer_user.role,
        settings=test_settings,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin_auth_headers(admin_user: User, test_settings: Settings) -> dict[str, str]:
    token = create_access_token(
        subject=str(admin_user.id),
        role=admin_user.role,
        settings=test_settings,
    )
    return {"Authorization": f"Bearer {token}"}
