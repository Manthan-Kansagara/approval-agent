import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_tool_registry
from app.core.config import Settings
from app.core.security import create_access_token, hash_password
from app.llm.base import LLMUnavailableError
from app.models.user import User, UserRole
from app.schemas.workflow import (
    ClassificationOutput,
    GatheringPlanOutput,
    PlannedToolCall,
    RawProposedActionOutput,
    RequestCategory,
    RequestUrgency,
)
from app.tools.registry import ToolRegistry, ToolSpec, TransientToolError
from app.tools.schemas import ActionToolName, CreateTicketInput, ReadOnlyToolName, ToolCategory
from tests.conftest import FakeLLMClient


def _queue_happy_path(fake_llm_client: FakeLLMClient) -> None:
    fake_llm_client._responses = [
        ClassificationOutput(
            category=RequestCategory.ORDER_ISSUE,
            urgency=RequestUrgency.MEDIUM,
            confidence=0.92,
            rationale="Delayed order inquiry.",
        ),
        GatheringPlanOutput(
            tool_calls=[
                PlannedToolCall(
                    tool_name=ReadOnlyToolName.CHECK_ORDER_STATUS.value,
                    arguments={"order_id": "ORD-5002"},
                )
            ],
            reasoning="Verify order status.",
        ),
        RawProposedActionOutput(
            action_type=ActionToolName.ISSUE_CREDIT.value,
            arguments={"customer_id": "CUST-102", "amount": 25.0},
            rationale="Issue $25 courtesy credit.",
            evidence_used=["check_order_status:ORD-5002"],
        ),
    ]


def test_full_happy_path_writes_complete_chronological_audit_trail(
    client: TestClient,
    requester_auth_headers: dict[str, str],
    reviewer_auth_headers: dict[str, str],
    fake_llm_client: FakeLLMClient,
) -> None:
    _queue_happy_path(fake_llm_client)

    create_resp = client.post(
        "/api/v1/runs",
        headers={**requester_auth_headers, "Idempotency-Key": "audit-happy-1"},
        json={"input_text": "My order ORD-5002 is delayed."},
    )
    assert create_resp.status_code == 201
    run_id = create_resp.json()["id"]

    approve_resp = client.post(
        f"/api/v1/runs/{run_id}/approve",
        headers=reviewer_auth_headers,
        json={"comment": "Approved after carrier verification."},
    )
    assert approve_resp.status_code == 200

    audit_resp = client.get(f"/api/v1/runs/{run_id}/audit", headers=requester_auth_headers)
    assert audit_resp.status_code == 200
    body = audit_resp.json()
    events = [item["event"] for item in body["items"]]

    assert events == [
        "run_created",
        "model_classified",
        "state_changed",
        "state_changed",
        "tool_called",
        "model_proposed",
        "state_changed",
        "state_changed",
        "run_approved",
        "state_changed",
        "state_changed",
        "action_executed",
        "state_changed",
    ]
    assert body["total"] == len(events)


def test_audit_records_edit_reject_manual_review_and_retry_events(
    client: TestClient,
    requester_auth_headers: dict[str, str],
    reviewer_auth_headers: dict[str, str],
    admin_auth_headers: dict[str, str],
    fake_llm_client: FakeLLMClient,
) -> None:
    # 1. LLM failure -> run_manual_review_required
    fake_llm_client._responses = [LLMUnavailableError("groq 503")]
    manual_resp = client.post(
        "/api/v1/runs",
        headers={**requester_auth_headers, "Idempotency-Key": "audit-manual-1"},
        json={"input_text": "Please review my billing."},
    )
    manual_run_id = manual_resp.json()["id"]
    manual_events = [
        item["event"]
        for item in client.get(
            f"/api/v1/runs/{manual_run_id}/audit",
            headers=reviewer_auth_headers,
        ).json()["items"]
    ]
    assert "run_manual_review_required" in manual_events

    # 2. Failed execution + reviewer retry -> action_executed(failed), run_failed, run_retried
    should_fail = True

    def flaky_ticket(args: CreateTicketInput) -> dict[str, object]:
        if should_fail:
            raise TransientToolError("ticketing unavailable")
        return {"executed": True, "mock": True, "ticket_id": "TCK-1111"}

    flaky_registry = ToolRegistry(
        max_retries=1,
        sleep_fn=lambda _s: None,
        action_overrides={
            ActionToolName.CREATE_TICKET.value: ToolSpec(
                name=ActionToolName.CREATE_TICKET.value,
                category=ToolCategory.SIDE_EFFECT,
                description="Flaky ticket.",
                input_model=CreateTicketInput,
                handler=flaky_ticket,
            )
        },
    )
    client.app.dependency_overrides[get_tool_registry] = lambda: flaky_registry  # type: ignore[union-attr]

    fake_llm_client._responses = [
        ClassificationOutput(
            category=RequestCategory.TECHNICAL_SUPPORT,
            urgency=RequestUrgency.HIGH,
            confidence=0.9,
            rationale="Technical issue.",
        ),
        GatheringPlanOutput(tool_calls=[], reasoning="No lookup needed."),
        RawProposedActionOutput(
            action_type=ActionToolName.CREATE_TICKET.value,
            arguments={"summary": "Investigate issue", "priority": "high"},
            rationale="Create ticket.",
            evidence_used=[],
        ),
    ]
    retry_run_resp = client.post(
        "/api/v1/runs",
        headers={**requester_auth_headers, "Idempotency-Key": "audit-retry-1"},
        json={"input_text": "Dashboard is returning 500."},
    )
    retry_run_id = retry_run_resp.json()["id"]

    client.post(
        f"/api/v1/runs/{retry_run_id}/approve",
        headers=reviewer_auth_headers,
        json={
            "edited_action": {
                "action_type": "create_ticket",
                "arguments": {"summary": "Urgent dashboard fix", "priority": "urgent"},
            }
        },
    )
    should_fail = False
    client.post(f"/api/v1/runs/{retry_run_id}/retry", headers=reviewer_auth_headers)

    retry_events = [
        item["event"]
        for item in client.get(
            f"/api/v1/runs/{retry_run_id}/audit",
            headers=admin_auth_headers,
        ).json()["items"]
    ]
    assert "run_edited_approved" in retry_events
    assert "run_failed" in retry_events
    assert "run_retried" in retry_events
    assert retry_events.count("action_executed") == 2


def test_audit_endpoints_enforce_ownership_and_admin_filters(
    client: TestClient,
    db_session: Session,
    test_settings: Settings,
    requester_auth_headers: dict[str, str],
    reviewer_auth_headers: dict[str, str],
    admin_auth_headers: dict[str, str],
    fake_llm_client: FakeLLMClient,
) -> None:
    _queue_happy_path(fake_llm_client)
    created = client.post(
        "/api/v1/runs",
        headers={**requester_auth_headers, "Idempotency-Key": "audit-perm-1"},
        json={"input_text": "Check order ORD-5002."},
    )
    run_id = created.json()["id"]

    other_requester = User(
        email="audit.other@example.com",
        full_name="Other User",
        password_hash=hash_password("Password123!"),
        role=UserRole.REQUESTER.value,
        is_active=True,
    )
    db_session.add(other_requester)
    db_session.commit()
    db_session.refresh(other_requester)
    other_token = create_access_token(
        subject=str(other_requester.id),
        role=other_requester.role,
        settings=test_settings,
    )
    other_headers = {"Authorization": f"Bearer {other_token}"}

    # Per-run audit checks
    assert client.get(f"/api/v1/runs/{run_id}/audit").status_code == 401
    assert client.get(f"/api/v1/runs/{run_id}/audit", headers=other_headers).status_code == 403
    assert (
        client.get(f"/api/v1/runs/{uuid.uuid4()}/audit", headers=admin_auth_headers).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/runs/{run_id}/audit", headers=reviewer_auth_headers).status_code == 200
    )

    # Global /audit is strictly admin-only
    assert client.get("/api/v1/audit").status_code == 401
    assert client.get("/api/v1/audit", headers=requester_auth_headers).status_code == 403
    assert client.get("/api/v1/audit", headers=reviewer_auth_headers).status_code == 403

    filtered = client.get(
        f"/api/v1/audit?run_id={run_id}&event=model_classified&actor_type=model",
        headers=admin_auth_headers,
    )
    assert filtered.status_code == 200
    body = filtered.json()
    assert body["total"] == 1
    assert body["items"][0]["event"] == "model_classified"
    assert body["items"][0]["actor_type"] == "model"
