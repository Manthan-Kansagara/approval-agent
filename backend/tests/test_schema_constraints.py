import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.approval import Approval, ApprovalDecision
from app.models.audit_log import AuditActorType, AuditLog
from app.models.execution import Execution, ExecutionStatus
from app.models.run import Run, RunState
from app.models.tool_call import ToolCall, ToolCallStatus
from app.models.user import User


def test_all_expected_tables_exist(db_session: Session) -> None:
    table_names = set(inspect(db_session.connection()).get_table_names())
    assert {
        "users",
        "refresh_tokens",
        "runs",
        "tool_calls",
        "approvals",
        "executions",
        "audit_log",
    }.issubset(table_names)


def test_run_idempotency_key_unique_per_requester(
    db_session: Session,
    requester_user: User,
    reviewer_user: User,
) -> None:
    first = Run(
        requester_id=requester_user.id,
        input_text="Issue credit for order ORD-100",
        idempotency_key="req-key-1",
    )
    db_session.add(first)
    db_session.commit()

    # Different requester may reuse the same client key string without conflict.
    other_user_run = Run(
        requester_id=reviewer_user.id,
        input_text="Another request",
        idempotency_key="req-key-1",
    )
    db_session.add(other_user_run)
    db_session.commit()

    # Same requester + same idempotency key must violate the unique constraint.
    duplicate = Run(
        requester_id=requester_user.id,
        input_text="Duplicate submission",
        idempotency_key="req-key-1",
    )
    db_session.add(duplicate)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_approval_and_execution_unique_constraints_prevent_duplicates(
    db_session: Session,
    requester_user: User,
    reviewer_user: User,
) -> None:
    run = Run(
        requester_id=requester_user.id,
        input_text="Reset access for user",
        state=RunState.AWAITING_APPROVAL.value,
        idempotency_key="run-unique-check",
    )
    db_session.add(run)
    db_session.commit()

    db_session.add(
        Approval(
            run_id=run.id,
            reviewer_id=reviewer_user.id,
            decision=ApprovalDecision.APPROVED.value,
            comment="Looks valid",
        )
    )
    db_session.commit()

    db_session.add(
        Approval(
            run_id=run.id,
            reviewer_id=reviewer_user.id,
            decision=ApprovalDecision.REJECTED.value,
            comment="Conflicting second decision",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    db_session.add(
        Execution(
            run_id=run.id,
            action_type="create_ticket",
            payload={"summary": "Access reset", "priority": "medium"},
            execution_key=f"exec:{run.id}",
            status=ExecutionStatus.SUCCEEDED.value,
            result={"ticket_id": "TCK-1"},
        )
    )
    db_session.commit()

    db_session.add(
        Execution(
            run_id=run.id,
            action_type="create_ticket",
            payload={"summary": "Duplicate run", "priority": "medium"},
            execution_key="exec:other-key",
            status=ExecutionStatus.SUCCEEDED.value,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_tool_call_and_audit_log_constraints(
    db_session: Session,
    requester_user: User,
) -> None:
    run = Run(
        requester_id=requester_user.id,
        input_text="Check order ORD-200",
        idempotency_key="audit-tool-check",
    )
    db_session.add(run)
    db_session.commit()

    db_session.add(
        ToolCall(
            run_id=run.id,
            tool_name="check_order_status",
            input={"order_id": "ORD-200"},
            output={"status": "shipped"},
            status=ToolCallStatus.SUCCESS.value,
            duration_ms=12,
            attempt=1,
        )
    )
    db_session.add(
        AuditLog(
            run_id=run.id,
            actor_type=AuditActorType.USER.value,
            actor_id=requester_user.id,
            event="run_created",
            details={"state": "received"},
        )
    )
    db_session.commit()

    bad_audit = AuditLog(
        run_id=run.id,
        actor_type="unknown_actor",
        actor_id=None,
        event="invalid",
        details={},
    )
    db_session.add(bad_audit)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
