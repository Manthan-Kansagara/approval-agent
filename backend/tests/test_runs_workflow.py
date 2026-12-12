import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import create_access_token, hash_password
from app.llm.base import LLMUnavailableError
from app.models.run import Run, RunState
from app.models.user import User, UserRole
from app.schemas.workflow import (
    ClassificationOutput,
    GatheringPlanOutput,
    PlannedToolCall,
    RawProposedActionOutput,
    RequestCategory,
    RequestUrgency,
)
from app.services.workflow_service import resume_incomplete_runs
from tests.conftest import FakeLLMClient


def _queue_happy_path(fake_llm_client: FakeLLMClient) -> None:
    fake_llm_client._responses = [
        ClassificationOutput(
            category=RequestCategory.ORDER_ISSUE,
            urgency=RequestUrgency.MEDIUM,
            confidence=0.91,
            rationale="Order ORD-5002 delay inquiry.",
        ),
        GatheringPlanOutput(
            tool_calls=[
                PlannedToolCall(
                    tool_name="lookup_customer",
                    arguments={"customer_id": "CUST-102"},
                ),
                PlannedToolCall(
                    tool_name="check_order_status",
                    arguments={"order_id": "ORD-5002"},
                ),
            ],
            reasoning="Check customer and order delay status.",
        ),
        RawProposedActionOutput(
            action_type="issue_credit",
            arguments={"customer_id": "CUST-102", "amount": 25.0},
            rationale="Issue $25 courtesy credit for delayed shipment.",
            evidence_used=["lookup_customer:CUST-102", "check_order_status:ORD-5002"],
        ),
    ]


def test_create_run_executes_pipeline_and_pauses_at_awaiting_approval(
    client: TestClient,
    requester_auth_headers: dict[str, str],
    fake_llm_client: FakeLLMClient,
) -> None:
    _queue_happy_path(fake_llm_client)

    create_resp = client.post(
        "/api/v1/runs",
        headers={**requester_auth_headers, "Idempotency-Key": "run-happy-1"},
        json={"input_text": "My order ORD-5002 for CUST-102 is delayed."},
    )
    assert create_resp.status_code == 201
    run_id = create_resp.json()["id"]

    detail_resp = client.get(f"/api/v1/runs/{run_id}", headers=requester_auth_headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()

    assert detail["state"] == "awaiting_approval"
    assert detail["classification"]["category"] == "order_issue"
    assert detail["proposed_action"]["action_type"] == "issue_credit"
    assert detail["proposed_action"]["requires_admin_approval"] is False
    assert len(detail["tool_calls"]) == 2
    assert all(tc["status"] == "success" for tc in detail["tool_calls"])
    assert detail["approval"] is None
    assert detail["execution"] is None
    assert len(fake_llm_client.calls) == 3


def test_create_run_idempotency_key_prevents_duplicates_per_requester(
    client: TestClient,
    requester_auth_headers: dict[str, str],
    reviewer_auth_headers: dict[str, str],
    fake_llm_client: FakeLLMClient,
) -> None:
    _queue_happy_path(fake_llm_client)

    first = client.post(
        "/api/v1/runs",
        headers={**requester_auth_headers, "Idempotency-Key": "shared-key-1"},
        json={"input_text": "Order ORD-5002 is delayed."},
    )
    assert first.status_code == 201
    first_id = first.json()["id"]
    calls_after_first = len(fake_llm_client.calls)

    replay = client.post(
        "/api/v1/runs",
        headers={**requester_auth_headers, "Idempotency-Key": "shared-key-1"},
        json={"input_text": "Order ORD-5002 is delayed."},
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == first_id
    assert len(fake_llm_client.calls) == calls_after_first

    # Different user with the same Idempotency-Key gets their own run.
    _queue_happy_path(fake_llm_client)
    other_user_run = client.post(
        "/api/v1/runs",
        headers={**reviewer_auth_headers, "Idempotency-Key": "shared-key-1"},
        json={"input_text": "Different user request."},
    )
    assert other_user_run.status_code == 201
    assert other_user_run.json()["id"] != first_id


def test_create_run_requires_idempotency_key_and_valid_input(
    client: TestClient,
    requester_auth_headers: dict[str, str],
) -> None:
    missing_key = client.post(
        "/api/v1/runs",
        headers=requester_auth_headers,
        json={"input_text": "Order ORD-5002 is delayed."},
    )
    assert missing_key.status_code == 422

    short_text = client.post(
        "/api/v1/runs",
        headers={**requester_auth_headers, "Idempotency-Key": "short-text"},
        json={"input_text": "hi"},
    )
    assert short_text.status_code == 422


def test_runs_auth_and_ownership_isolation(
    client: TestClient,
    db_session: Session,
    test_settings: Settings,
    requester_auth_headers: dict[str, str],
    reviewer_auth_headers: dict[str, str],
    admin_auth_headers: dict[str, str],
    fake_llm_client: FakeLLMClient,
) -> None:
    assert client.get("/api/v1/runs").status_code == 401
    assert (
        client.post(
            "/api/v1/runs",
            headers={"Idempotency-Key": "anon"},
            json={"input_text": "Anonymous request"},
        ).status_code
        == 401
    )

    _queue_happy_path(fake_llm_client)
    created = client.post(
        "/api/v1/runs",
        headers={**requester_auth_headers, "Idempotency-Key": "owner-only-1"},
        json={"input_text": "My private billing request."},
    )
    assert created.status_code == 201
    run_id = created.json()["id"]

    other_requester = User(
        email="other.requester@example.com",
        full_name="Other Requester",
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

    assert client.get(f"/api/v1/runs/{run_id}", headers=other_headers).status_code == 403
    assert client.get("/api/v1/runs", headers=other_headers).json()["total"] == 0

    assert client.get(f"/api/v1/runs/{run_id}", headers=reviewer_auth_headers).status_code == 200
    assert client.get("/api/v1/runs", headers=reviewer_auth_headers).json()["total"] == 1
    assert client.get("/api/v1/runs", headers=admin_auth_headers).json()["total"] == 1

    missing = client.get(f"/api/v1/runs/{uuid.uuid4()}", headers=requester_auth_headers)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "RUN_NOT_FOUND"


def test_llm_failure_moves_run_to_needs_manual_review(
    client: TestClient,
    requester_auth_headers: dict[str, str],
    fake_llm_client: FakeLLMClient,
) -> None:
    fake_llm_client._responses = [
        ClassificationOutput(
            category=RequestCategory.BILLING,
            urgency=RequestUrgency.HIGH,
            confidence=0.9,
            rationale="Billing issue.",
        ),
        GatheringPlanOutput(tool_calls=[], reasoning="No tools needed."),
        LLMUnavailableError("upstream 503"),
    ]

    resp = client.post(
        "/api/v1/runs",
        headers={**requester_auth_headers, "Idempotency-Key": "llm-fail-1"},
        json={"input_text": "I was charged twice on my invoice."},
    )
    assert resp.status_code == 201
    run_id = resp.json()["id"]

    detail = client.get(f"/api/v1/runs/{run_id}", headers=requester_auth_headers).json()
    assert detail["state"] == "needs_manual_review"
    assert detail["failure_reason"] == "Proposal generation unavailable; manual review required."


def test_resume_incomplete_runs_continues_from_saved_state_after_restart(
    db_session: Session,
    requester_user: User,
    test_settings: Settings,
) -> None:
    saved_classification = ClassificationOutput(
        category=RequestCategory.ORDER_ISSUE,
        urgency=RequestUrgency.MEDIUM,
        confidence=0.88,
        rationale="Order status question.",
    ).model_dump(mode="json")

    run_from_classified = Run(
        requester_id=requester_user.id,
        input_text="Order ORD-5002 delay check",
        state=RunState.CLASSIFIED.value,
        classification=saved_classification,
        idempotency_key="resume-classified-1",
    )
    run_from_proposed = Run(
        requester_id=requester_user.id,
        input_text="Already proposed run before crash",
        state=RunState.PROPOSED.value,
        classification=saved_classification,
        gathered_context={"evidence": []},
        proposed_action={
            "action_type": "create_ticket",
            "arguments": {"summary": "Follow up", "priority": "low"},
            "rationale": "Create follow-up ticket.",
            "evidence_used": [],
            "requires_admin_approval": False,
        },
        idempotency_key="resume-proposed-1",
    )
    db_session.add_all([run_from_classified, run_from_proposed])
    db_session.commit()

    # Only gathering + proposal responses needed for run_from_classified;
    # run_from_proposed needs zero LLM calls.
    resume_client = FakeLLMClient(
        responses=[
            GatheringPlanOutput(
                tool_calls=[
                    PlannedToolCall(
                        tool_name="check_order_status",
                        arguments={"order_id": "ORD-5002"},
                    )
                ],
                reasoning="Check order ORD-5002.",
            ),
            RawProposedActionOutput(
                action_type="send_reply_draft",
                arguments={"request_id": "req-5002", "text": "Your order is delayed +48h."},
                rationale="Inform customer of weather delay.",
                evidence_used=["check_order_status:ORD-5002"],
            ),
        ]
    )

    resumed = resume_incomplete_runs(
        db=db_session,
        llm_client=resume_client,
        settings=test_settings,
    )

    assert len(resumed) == 2
    db_session.refresh(run_from_classified)
    db_session.refresh(run_from_proposed)
    assert run_from_classified.state == RunState.AWAITING_APPROVAL.value
    assert run_from_proposed.state == RunState.AWAITING_APPROVAL.value
    # Classification was skipped on run_from_classified, and proposed run made 0 LLM calls.
    assert len(resume_client.calls) == 2
