import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_tool_registry
from app.models.run import Run, RunState
from app.models.user import User
from app.schemas.workflow import (
    ClassificationOutput,
    GatheringPlanOutput,
    PlannedToolCall,
    RawProposedActionOutput,
    RequestCategory,
    RequestUrgency,
)
from app.tools.registry import ToolRegistry, ToolSpec, TransientToolError
from app.tools.schemas import (
    ActionToolName,
    CreateTicketInput,
    LookupCustomerInput,
    ReadOnlyToolName,
    ToolCategory,
)
from tests.conftest import FakeLLMClient


def _queue_lookup_and_ticket(fake_llm_client: FakeLLMClient) -> None:
    fake_llm_client._responses = [
        ClassificationOutput(
            category=RequestCategory.ORDER_ISSUE,
            urgency=RequestUrgency.MEDIUM,
            confidence=0.9,
            rationale="Order lookup needed.",
        ),
        GatheringPlanOutput(
            tool_calls=[
                PlannedToolCall(
                    tool_name=ReadOnlyToolName.LOOKUP_CUSTOMER.value,
                    arguments={"customer_id": "CUST-101"},
                )
            ],
            reasoning="Look up customer first.",
        ),
        RawProposedActionOutput(
            action_type=ActionToolName.CREATE_TICKET.value,
            arguments={"summary": "Follow up with Maya", "priority": "medium"},
            rationale="Create follow-up ticket.",
            evidence_used=["lookup_customer:CUST-101"],
        ),
    ]


def test_read_only_tool_recovers_after_transient_errors_with_backoff() -> None:
    attempts = 0
    sleeps: list[float] = []

    def flaky_lookup(args: LookupCustomerInput) -> dict[str, object]:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise TransientToolError("temporary customer directory timeout")
        return {"found": True, "customer_id": args.customer_id, "mock": True}

    registry = ToolRegistry(
        max_retries=2,
        sleep_fn=sleeps.append,
        read_only_overrides={
            ReadOnlyToolName.LOOKUP_CUSTOMER.value: ToolSpec(
                name=ReadOnlyToolName.LOOKUP_CUSTOMER.value,
                category=ToolCategory.READ_ONLY,
                description="Flaky lookup.",
                input_model=LookupCustomerInput,
                handler=flaky_lookup,
            )
        },
    )

    result = registry.execute_read_only(
        ReadOnlyToolName.LOOKUP_CUSTOMER.value,
        {"customer_id": "CUST-101"},
    )

    assert result.status == "success"
    assert result.attempt == 3
    assert attempts == 3
    assert sleeps == [0.25, 0.5]


def test_gathering_tool_exhausting_retries_moves_run_to_failed_and_retries_cleanly(
    client: TestClient,
    requester_auth_headers: dict[str, str],
    reviewer_auth_headers: dict[str, str],
    fake_llm_client: FakeLLMClient,
) -> None:
    attempts = 0
    should_fail = True

    def flaky_lookup(args: LookupCustomerInput) -> dict[str, object]:
        nonlocal attempts
        attempts += 1
        if should_fail:
            raise TransientToolError("customer API unavailable")
        return {"found": True, "customer_id": args.customer_id, "mock": True}

    flaky_registry = ToolRegistry(
        max_retries=2,
        sleep_fn=lambda _s: None,
        read_only_overrides={
            ReadOnlyToolName.LOOKUP_CUSTOMER.value: ToolSpec(
                name=ReadOnlyToolName.LOOKUP_CUSTOMER.value,
                category=ToolCategory.READ_ONLY,
                description="Flaky lookup.",
                input_model=LookupCustomerInput,
                handler=flaky_lookup,
            )
        },
    )
    client.app.dependency_overrides[get_tool_registry] = lambda: flaky_registry  # type: ignore[union-attr]

    _queue_lookup_and_ticket(fake_llm_client)
    created = client.post(
        "/api/v1/runs",
        headers={**requester_auth_headers, "Idempotency-Key": "gather-fail-1"},
        json={"input_text": "Please check customer CUST-101."},
    )
    assert created.status_code == 201
    run_id = created.json()["id"]

    failed_detail = client.get(f"/api/v1/runs/{run_id}", headers=requester_auth_headers).json()
    assert failed_detail["state"] == "failed"
    assert failed_detail["failure_reason"] == "customer API unavailable"
    assert attempts == 3
    assert len(failed_detail["tool_calls"]) == 1
    assert failed_detail["tool_calls"][0]["status"] == "error"
    assert failed_detail["tool_calls"][0]["attempt"] == 3

    # Reviewer retries after upstream recovers.
    should_fail = False
    _queue_lookup_and_ticket(fake_llm_client)
    retry_resp = client.post(
        f"/api/v1/runs/{run_id}/retry",
        headers=reviewer_auth_headers,
    )
    assert retry_resp.status_code == 200
    assert retry_resp.json()["state"] == "received"
    recovered = client.get(f"/api/v1/runs/{run_id}", headers=reviewer_auth_headers).json()
    assert recovered["state"] == "awaiting_approval"
    assert recovered["failure_reason"] is None
    assert len(recovered["tool_calls"]) == 2
    assert recovered["tool_calls"][-1]["status"] == "success"


def test_execution_failure_moves_to_failed_and_reviewer_retry_completes_run(
    client: TestClient,
    db_session: Session,
    requester_user: User,
    reviewer_auth_headers: dict[str, str],
) -> None:
    run = Run(
        requester_id=requester_user.id,
        input_text="Create ticket for billing outage",
        state=RunState.AWAITING_APPROVAL.value,
        classification={
            "category": "billing",
            "urgency": "high",
            "confidence": 0.9,
            "rationale": "Outage.",
        },
        gathered_context={"evidence": []},
        proposed_action={
            "action_type": "create_ticket",
            "arguments": {"summary": "Billing outage", "priority": "high"},
            "rationale": "Escalate billing outage.",
            "evidence_used": [],
            "requires_admin_approval": False,
        },
        idempotency_key=f"exec-retry-{uuid.uuid4()}",
    )
    db_session.add(run)
    db_session.commit()
    db_session.refresh(run)

    should_fail = True
    exec_attempts = 0

    def flaky_ticket(args: CreateTicketInput) -> dict[str, object]:
        nonlocal exec_attempts
        exec_attempts += 1
        if should_fail:
            raise TransientToolError("ticketing system temporary 503")
        return {
            "executed": True,
            "mock": True,
            "ticket_id": "TCK-4242",
            "summary": args.summary,
            "priority": args.priority,
        }

    flaky_registry = ToolRegistry(
        max_retries=2,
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

    approve_resp = client.post(
        f"/api/v1/runs/{run.id}/approve",
        headers=reviewer_auth_headers,
        json={"comment": "Approved for ticket creation"},
    )
    assert approve_resp.status_code == 200
    failed_body = approve_resp.json()
    assert failed_body["state"] == "failed"
    assert failed_body["failure_reason"] == "ticketing system temporary 503"
    assert failed_body["execution"]["status"] == "failed"
    assert exec_attempts == 3

    # Reviewer retries the failed execution after ticketing recovers.
    should_fail = False
    retry_resp = client.post(
        f"/api/v1/runs/{run.id}/retry",
        headers=reviewer_auth_headers,
    )
    assert retry_resp.status_code == 200
    completed_body = retry_resp.json()
    assert completed_body["state"] == "completed"
    assert completed_body["failure_reason"] is None
    assert completed_body["execution"]["status"] == "succeeded"
    assert completed_body["execution"]["result"]["ticket_id"] == "TCK-4242"

    # Retrying a completed run is rejected with 409.
    second_retry = client.post(
        f"/api/v1/runs/{run.id}/retry",
        headers=reviewer_auth_headers,
    )
    assert second_retry.status_code == 409
    assert second_retry.json()["error"]["code"] == "INVALID_STATE_TRANSITION"


def test_retry_requires_reviewer_and_validates_state_and_existence(
    client: TestClient,
    db_session: Session,
    requester_user: User,
    requester_auth_headers: dict[str, str],
    reviewer_auth_headers: dict[str, str],
) -> None:
    run = Run(
        requester_id=requester_user.id,
        input_text="Failed test run",
        state=RunState.FAILED.value,
        failure_reason="Transient error",
        idempotency_key=f"retry-auth-{uuid.uuid4()}",
    )
    db_session.add(run)
    db_session.commit()

    assert client.post(f"/api/v1/runs/{run.id}/retry").status_code == 401
    assert (
        client.post(f"/api/v1/runs/{run.id}/retry", headers=requester_auth_headers).status_code
        == 403
    )
    assert (
        client.post(f"/api/v1/runs/{uuid.uuid4()}/retry", headers=reviewer_auth_headers).status_code
        == 404
    )
