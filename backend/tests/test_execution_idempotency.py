import threading
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import get_tool_registry
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.security import create_access_token, hash_password
from app.db.session import get_db
from app.main import create_app
from app.models.approval import Approval
from app.models.execution import Execution
from app.models.run import Run, RunState
from app.models.user import User, UserRole
from app.services.execution_service import build_execution_key, execute_approved_run
from app.tools.registry import ToolRegistry, ToolSpec
from app.tools.schemas import ActionToolName, CreateTicketInput, ToolCategory


def _make_approved_run(db_session: Session, *, requester: User) -> Run:
    run = Run(
        requester_id=requester.id,
        input_text="Create high priority ticket for outage.",
        state=RunState.APPROVED.value,
        final_action={
            "action_type": "create_ticket",
            "arguments": {"summary": "Investigate outage", "priority": "high"},
            "rationale": "Escalate to engineering.",
            "evidence_used": [],
            "requires_admin_approval": False,
        },
        idempotency_key=f"exec-test-{uuid.uuid4()}",
    )
    db_session.add(run)
    db_session.commit()
    db_session.refresh(run)
    return run


def test_execute_approved_run_is_idempotent_across_repeated_calls(
    db_session: Session,
    requester_user: User,
    test_settings: Settings,
) -> None:
    run = _make_approved_run(db_session, requester=requester_user)
    call_count = 0

    def spy_ticket(args: CreateTicketInput) -> dict[str, object]:
        nonlocal call_count
        call_count += 1
        return {
            "executed": True,
            "mock": True,
            "ticket_id": "TCK-9001",
            "summary": args.summary,
            "priority": args.priority,
        }

    spy_registry = ToolRegistry(
        action_overrides={
            ActionToolName.CREATE_TICKET.value: ToolSpec(
                name=ActionToolName.CREATE_TICKET.value,
                category=ToolCategory.SIDE_EFFECT,
                description="Spy ticket handler.",
                input_model=CreateTicketInput,
                handler=spy_ticket,
            )
        }
    )

    first = execute_approved_run(
        db_session,
        run_id=run.id,
        settings=test_settings,
        registry=spy_registry,
    )
    second = execute_approved_run(
        db_session,
        run_id=run.id,
        settings=test_settings,
        registry=spy_registry,
    )

    assert call_count == 1
    assert first.id == second.id
    assert first.execution_key == build_execution_key(run.id)
    assert first.status == "succeeded"
    assert first.result is not None
    assert first.result["ticket_id"] == "TCK-9001"
    db_session.refresh(run)
    assert run.state == RunState.COMPLETED.value
    assert run.completed_at is not None


@pytest.mark.parametrize(
    "bad_state",
    [RunState.RECEIVED, RunState.AWAITING_APPROVAL, RunState.REJECTED],
)
def test_unapproved_run_cannot_execute(
    db_session: Session,
    requester_user: User,
    test_settings: Settings,
    bad_state: RunState,
) -> None:
    run = Run(
        requester_id=requester_user.id,
        input_text="Unapproved test run",
        state=bad_state.value,
        final_action={
            "action_type": "create_ticket",
            "arguments": {"summary": "Should not run", "priority": "low"},
        },
        idempotency_key=f"unapproved-{bad_state.value}-{uuid.uuid4()}",
    )
    db_session.add(run)
    db_session.commit()

    with pytest.raises(AppError) as exc_info:
        execute_approved_run(db_session, run_id=run.id, settings=test_settings)
    assert exc_info.value.status_code == 409
    assert exc_info.value.code == "INVALID_STATE_TRANSITION"


def test_concurrent_double_approve_executes_exactly_once(
    test_engine: Engine,
    test_settings: Settings,
) -> None:
    concurrent_session_factory = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    with concurrent_session_factory() as setup_db:
        requester = User(
            email=f"conc-req-{uuid.uuid4()}@example.com",
            full_name="Concurrent Requester",
            password_hash=hash_password("Password123!"),
            role=UserRole.REQUESTER.value,
            is_active=True,
        )
        reviewer = User(
            email=f"conc-rev-{uuid.uuid4()}@example.com",
            full_name="Concurrent Reviewer",
            password_hash=hash_password("ReviewerPassword123!"),
            role=UserRole.REVIEWER.value,
            is_active=True,
        )
        setup_db.add_all([requester, reviewer])
        setup_db.flush()

        run = Run(
            requester_id=requester.id,
            input_text="Concurrent double-approve test request",
            state=RunState.AWAITING_APPROVAL.value,
            classification={
                "category": "order_issue",
                "urgency": "medium",
                "confidence": 0.9,
                "rationale": "Order delay.",
            },
            gathered_context={"evidence": []},
            proposed_action={
                "action_type": "create_ticket",
                "arguments": {"summary": "Concurrent test ticket", "priority": "medium"},
                "rationale": "Create ticket once.",
                "evidence_used": [],
                "requires_admin_approval": False,
            },
            idempotency_key=f"conc-key-{uuid.uuid4()}",
        )
        setup_db.add(run)
        setup_db.commit()
        run_id = run.id
        requester_id = requester.id
        reviewer_id = reviewer.id

    call_lock = threading.Lock()
    handler_calls = 0

    def spy_ticket(args: CreateTicketInput) -> dict[str, object]:
        nonlocal handler_calls
        with call_lock:
            handler_calls += 1
        return {
            "executed": True,
            "mock": True,
            "ticket_id": "TCK-7777",
            "summary": args.summary,
            "priority": args.priority,
        }

    spy_registry = ToolRegistry(
        action_overrides={
            ActionToolName.CREATE_TICKET.value: ToolSpec(
                name=ActionToolName.CREATE_TICKET.value,
                category=ToolCategory.SIDE_EFFECT,
                description="Thread-safe spy ticket handler.",
                input_model=CreateTicketInput,
                handler=spy_ticket,
            )
        }
    )

    app = create_app(settings=test_settings)

    def override_get_db() -> Generator[Session, None, None]:
        db = concurrent_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_tool_registry] = lambda: spy_registry

    reviewer_token = create_access_token(
        subject=str(reviewer_id),
        role=UserRole.REVIEWER.value,
        settings=test_settings,
    )
    headers = {"Authorization": f"Bearer {reviewer_token}"}

    barrier = threading.Barrier(2)

    def send_approve() -> int:
        with TestClient(app) as local_client:
            barrier.wait(timeout=5)
            resp = local_client.post(
                f"/api/v1/runs/{run_id}/approve",
                headers=headers,
                json={"comment": "Concurrent click"},
            )
            return resp.status_code

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(lambda _i: send_approve(), range(2)))

        assert sorted(statuses) == [200, 409]
        assert handler_calls == 1

        with concurrent_session_factory() as verify_db:
            approvals = list(
                verify_db.scalars(select(Approval).where(Approval.run_id == run_id)).all()
            )
            executions = list(
                verify_db.scalars(select(Execution).where(Execution.run_id == run_id)).all()
            )
            final_run = verify_db.get(Run, run_id)
            assert len(approvals) == 1
            assert len(executions) == 1
            assert executions[0].execution_key == build_execution_key(run_id)
            assert executions[0].status == "succeeded"
            assert final_run is not None
            assert final_run.state == RunState.COMPLETED.value
    finally:
        with concurrent_session_factory() as cleanup_db:
            run_row = cleanup_db.get(Run, run_id)
            if run_row is not None:
                cleanup_db.delete(run_row)
                cleanup_db.commit()
            for uid in (requester_id, reviewer_id):
                user_row = cleanup_db.get(User, uid)
                if user_row is not None:
                    cleanup_db.delete(user_row)
            cleanup_db.commit()
