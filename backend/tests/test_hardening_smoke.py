import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, validate_startup_settings
from app.schemas.workflow import (
    ClassificationOutput,
    GatheringPlanOutput,
    PlannedToolCall,
    RawProposedActionOutput,
    RequestCategory,
    RequestUrgency,
)
from tests.conftest import FakeLLMClient


def test_validate_startup_settings_rejects_unsafe_production_defaults() -> None:
    valid_prod = Settings(
        app_env="production",
        debug=False,
        database_url="postgresql+psycopg://app:strongpass@db.example.com:5432/approval_agent",
        jwt_secret="super-strong-production-secret-32-chars-minimum",
        cors_origins="https://approval-agent.vercel.app",
    )
    validate_startup_settings(valid_prod)

    with pytest.raises(RuntimeError, match="DEBUG must be false"):
        validate_startup_settings(valid_prod.model_copy(update={"debug": True}))

    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        validate_startup_settings(valid_prod.model_copy(update={"jwt_secret": "short-secret"}))

    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        validate_startup_settings(
            valid_prod.model_copy(
                update={"database_url": "postgresql+psycopg://postgres:postgres@localhost:5436/db"}
            )
        )

    with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
        validate_startup_settings(valid_prod.model_copy(update={"cors_origins": "*"}))

    with pytest.raises(RuntimeError, match="REFRESH_COOKIE_SECURE"):
        validate_startup_settings(
            valid_prod.model_copy(
                update={"refresh_cookie_samesite": "none", "refresh_cookie_secure": False}
            )
        )


def test_health_and_security_headers(client: TestClient) -> None:
    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert root_resp.headers["x-content-type-options"] == "nosniff"
    assert root_resp.headers["x-frame-options"] == "DENY"
    assert "x-request-id" in root_resp.headers

    health_resp = client.get("/api/v1/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["status"] == "ok"


def test_end_to_end_smoke_requester_reviewer_admin_audit(
    client: TestClient,
    fake_llm_client: FakeLLMClient,
    requester_auth_headers: dict[str, str],
    reviewer_auth_headers: dict[str, str],
    admin_auth_headers: dict[str, str],
) -> None:
    fake_llm_client._responses = [
        ClassificationOutput(
            category=RequestCategory.BILLING,
            urgency=RequestUrgency.MEDIUM,
            confidence=0.95,
            rationale="Duplicate billing claim.",
        ),
        GatheringPlanOutput(
            tool_calls=[
                PlannedToolCall(
                    tool_name="lookup_customer",
                    arguments={"customer_id": "CUS-1001"},
                )
            ],
            reasoning="Look up customer billing profile before proposing credit.",
        ),
        RawProposedActionOutput(
            action_type="issue_credit",
            arguments={
                "customer_id": "CUS-1001",
                "amount": 45.0,
            },
            rationale="Issue refund credit under $100 threshold.",
            evidence_used=["lookup_customer"],
        ),
    ]

    create_resp = client.post(
        "/api/v1/runs",
        json={"input_text": "Customer CUS-1001 was double-billed $45.00 on order ORD-5001."},
        headers={**requester_auth_headers, "Idempotency-Key": "smoke-run-1"},
    )
    assert create_resp.status_code == 201
    run_id = create_resp.json()["id"]

    detail_resp = client.get(f"/api/v1/runs/{run_id}", headers=requester_auth_headers)
    assert detail_resp.status_code == 200
    assert detail_resp.json()["state"] == "awaiting_approval"

    approve_resp = client.post(
        f"/api/v1/runs/{run_id}/approve",
        json={"comment": "Smoke approval"},
        headers=reviewer_auth_headers,
    )
    assert approve_resp.status_code == 200
    approved_body = approve_resp.json()
    assert approved_body["state"] == "completed"
    assert approved_body["execution"]["status"] == "succeeded"

    audit_resp = client.get(
        f"/api/v1/audit?run_id={run_id}",
        headers=admin_auth_headers,
    )
    assert audit_resp.status_code == 200
    assert audit_resp.json()["total"] >= 4
