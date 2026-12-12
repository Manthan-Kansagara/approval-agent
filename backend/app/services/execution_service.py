import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import utc_now
from app.models.execution import Execution, ExecutionStatus
from app.models.run import Run, RunState
from app.services.state_machine import transition_run_state, validate_transition
from app.tools.registry import ToolRegistry, build_default_registry


def build_execution_key(run_id: uuid.UUID) -> str:
    """Return the deterministic unique execution key for a workflow run."""
    return f"exec:{run_id}"


def execute_approved_run(
    db: Session,
    *,
    run_id: uuid.UUID,
    settings: Settings,
    registry: ToolRegistry | None = None,
) -> Execution:
    """Execute an approved run's final action at most once using row locks and unique keys."""
    run = db.scalar(select(Run).where(Run.id == run_id).with_for_update())
    if run is None:
        raise AppError(
            status_code=404,
            code="RUN_NOT_FOUND",
            message="Workflow run not found.",
        )

    existing = db.scalar(select(Execution).where(Execution.run_id == run.id))
    if existing is not None:
        return existing

    validate_transition(run.state, RunState.EXECUTING)

    if run.final_action is None:
        raise AppError(
            status_code=409,
            code="MISSING_FINAL_ACTION",
            message="Approved run is missing final_action.",
        )

    action_type = str(run.final_action.get("action_type", ""))
    raw_arguments = run.final_action.get("arguments")
    arguments: dict[str, Any] = dict(raw_arguments) if isinstance(raw_arguments, dict) else {}

    # Persist the executing checkpoint before invoking the side-effect handler.
    transition_run_state(run, RunState.EXECUTING)
    db.commit()

    run = db.scalar(select(Run).where(Run.id == run_id).with_for_update())
    if run is None:
        raise AppError(
            status_code=404,
            code="RUN_NOT_FOUND",
            message="Workflow run not found.",
        )

    existing_after_lock = db.scalar(select(Execution).where(Execution.run_id == run.id))
    if existing_after_lock is not None:
        return existing_after_lock

    active_registry = registry or build_default_registry(settings)
    exec_result = active_registry.execute_approved_action(action_type, arguments)
    now = utc_now()
    execution_key = build_execution_key(run.id)

    if exec_result.status == "success":
        execution = Execution(
            run_id=run.id,
            action_type=action_type,
            payload=arguments,
            execution_key=execution_key,
            status=ExecutionStatus.SUCCEEDED.value,
            result=exec_result.output,
            executed_at=now,
        )
        transition_run_state(run, RunState.COMPLETED, completed_at=now)
    else:
        reason = exec_result.error_message or "Approved action execution failed."
        execution = Execution(
            run_id=run.id,
            action_type=action_type,
            payload=arguments,
            execution_key=execution_key,
            status=ExecutionStatus.FAILED.value,
            result={"error": reason},
            executed_at=now,
        )
        transition_run_state(run, RunState.FAILED, failure_reason=reason)

    db.add(execution)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        winner = db.scalar(select(Execution).where(Execution.run_id == run.id))
        if winner is not None:
            return winner
        raise

    db.refresh(execution)
    return execution
