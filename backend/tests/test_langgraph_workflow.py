from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.run import RunState
from app.models.user import User
from app.schemas.workflow import (
    ClassificationOutput,
    GatheringPlanOutput,
    PlannedToolCall,
    RawProposedActionOutput,
    RequestCategory,
    RequestUrgency,
)
from app.services.langgraph_workflow import (
    build_workflow_graph,
    reset_memory_checkpointer,
    resume_after_decision_graph,
    run_pre_approval_graph,
)
from app.services.workflow_service import create_or_get_run
from tests.conftest import TEST_DATABASE_URL, FakeLLMClient


def _queue_happy_responses(llm: FakeLLMClient) -> None:
    llm._responses = [
        ClassificationOutput(
            category=RequestCategory.BILLING,
            urgency=RequestUrgency.MEDIUM,
            confidence=0.95,
            rationale="Duplicate billing issue.",
        ),
        GatheringPlanOutput(
            tool_calls=[
                PlannedToolCall(
                    tool_name="lookup_customer",
                    arguments={"customer_id": "CUST-101"},
                )
            ],
            reasoning="Check customer account before credit.",
        ),
        RawProposedActionOutput(
            action_type="issue_credit",
            arguments={"customer_id": "CUST-101", "amount": 40.0},
            rationale="Issue credit under threshold.",
            evidence_used=["lookup_customer"],
        ),
    ]


def test_langgraph_interrupts_at_human_gate_and_resumes_on_approve(
    db_session: Session,
    test_settings: Settings,
    requester_user: User,
    reviewer_user: User,
    fake_llm_client: FakeLLMClient,
) -> None:
    reset_memory_checkpointer()
    checkpointer = InMemorySaver()
    _queue_happy_responses(fake_llm_client)

    run, created = create_or_get_run(
        db_session,
        requester=requester_user,
        input_text="Customer CUST-101 reports duplicate charge.",
        idempotency_key="lg-test-1",
    )
    assert created is True

    paused = run_pre_approval_graph(
        run.id,
        db=db_session,
        llm_client=fake_llm_client,
        settings=test_settings,
        checkpointer=checkpointer,
    )
    assert paused.state == RunState.AWAITING_APPROVAL.value

    graph = build_workflow_graph(
        db=db_session,
        llm_client=fake_llm_client,
        settings=test_settings,
        checkpointer=checkpointer,
    )
    cfg = {"configurable": {"thread_id": str(run.id)}}
    snapshot = graph.get_state(cfg)
    assert snapshot.next == ("human_approval_gate",)

    # Simulate reviewer approval in DB then resume graph via Command(resume=...)
    from app.schemas.run import ApproveRunRequest
    from app.services import approval_service

    approval_service.approve_run(
        db_session,
        run_id=run.id,
        reviewer=reviewer_user,
        payload=ApproveRunRequest(comment="Approved via LangGraph test"),
        settings=test_settings,
    )
    resumed = resume_after_decision_graph(
        run.id,
        decision="approved",
        db=db_session,
        llm_client=fake_llm_client,
        settings=test_settings,
        checkpointer=checkpointer,
    )
    assert resumed.state == RunState.COMPLETED.value
    assert graph.get_state(cfg).next == ()


def test_langgraph_reject_closes_interrupted_thread_without_execution(
    client: TestClient,
    fake_llm_client: FakeLLMClient,
    requester_auth_headers: dict[str, str],
    reviewer_auth_headers: dict[str, str],
) -> None:
    reset_memory_checkpointer()
    _queue_happy_responses(fake_llm_client)

    create_resp = client.post(
        "/api/v1/runs",
        json={"input_text": "Customer CUST-101 requests $40 courtesy credit."},
        headers={**requester_auth_headers, "Idempotency-Key": "lg-reject-1"},
    )
    assert create_resp.status_code == 201
    run_id = create_resp.json()["id"]

    reject_resp = client.post(
        f"/api/v1/runs/{run_id}/reject",
        json={"comment": "Not eligible"},
        headers=reviewer_auth_headers,
    )
    assert reject_resp.status_code == 200
    body = reject_resp.json()
    assert body["state"] == RunState.REJECTED.value
    assert body["execution"] is None


def test_postgres_saver_persists_langgraph_interrupt_checkpoint_across_instances(
    db_session: Session,
    test_settings: Settings,
    requester_user: User,
    fake_llm_client: FakeLLMClient,
) -> None:
    _queue_happy_responses(fake_llm_client)
    run, _ = create_or_get_run(
        db_session,
        requester=requester_user,
        input_text="Customer CUST-101 asks about order ORD-5001 credit.",
        idempotency_key="lg-pg-1",
    )

    pg_conninfo = TEST_DATABASE_URL.replace("postgresql+psycopg://", "postgresql://", 1)
    with PostgresSaver.from_conn_string(pg_conninfo) as saver_one:
        saver_one.setup()
        paused = run_pre_approval_graph(
            run.id,
            db=db_session,
            llm_client=fake_llm_client,
            settings=test_settings,
            checkpointer=saver_one,
        )
        assert paused.state == RunState.AWAITING_APPROVAL.value

    # Open an independent PostgresSaver instance (simulating process restart) and verify checkpoint.
    with PostgresSaver.from_conn_string(pg_conninfo) as saver_two:
        reloaded_graph = build_workflow_graph(
            db=db_session,
            llm_client=fake_llm_client,
            settings=test_settings,
            checkpointer=saver_two,
        )
        snapshot = reloaded_graph.get_state({"configurable": {"thread_id": str(run.id)}})
        assert snapshot.next == ("human_approval_gate",)
