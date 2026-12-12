import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.base import utc_now
from app.models.audit_log import AuditActorType, AuditLog
from app.models.run import Run, RunState
from app.models.user import User, UserRole
from app.services.state_machine import transition_run_state


def record_audit_event(
    db: Session,
    *,
    run_id: uuid.UUID,
    actor_type: AuditActorType,
    event: str,
    actor_id: uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an immutable audit log entry inside the current transaction."""
    now = utc_now()
    last_ts = db.info.get("_last_audit_ts")
    if isinstance(last_ts, datetime) and now <= last_ts:
        now = last_ts + timedelta(microseconds=1)
    db.info["_last_audit_ts"] = now

    entry = AuditLog(
        run_id=run_id,
        actor_type=actor_type.value,
        actor_id=actor_id,
        event=event,
        details=details or {},
        created_at=now,
    )
    db.add(entry)
    return entry


def transition_and_audit(
    db: Session,
    run: Run,
    target: RunState,
    *,
    actor_type: AuditActorType = AuditActorType.SYSTEM,
    actor_id: uuid.UUID | None = None,
    failure_reason: str | None = None,
    completed_at: datetime | None = None,
    extra_details: dict[str, Any] | None = None,
) -> Run:
    """Transition run state via the state machine and append a state_changed audit row."""
    from_state = run.state
    transition_run_state(
        run,
        target,
        failure_reason=failure_reason,
        completed_at=completed_at,
    )
    details: dict[str, Any] = {"from_state": from_state, "to_state": run.state}
    if extra_details:
        details.update(extra_details)
    record_audit_event(
        db,
        run_id=run.id,
        actor_type=actor_type,
        actor_id=actor_id,
        event="state_changed",
        details=details,
    )
    return run


def list_run_audit(
    db: Session,
    *,
    run_id: uuid.UUID,
    current_user: User,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AuditLog], int]:
    """List chronological audit entries for a run (enforcing requester ownership)."""
    run = db.get(Run, run_id)
    if run is None:
        raise AppError(
            status_code=404,
            code="RUN_NOT_FOUND",
            message="Workflow run not found.",
        )

    if current_user.role == UserRole.REQUESTER.value and run.requester_id != current_user.id:
        raise AppError(
            status_code=403,
            code="FORBIDDEN",
            message="You do not have access to this workflow run.",
        )

    total = int(db.scalar(select(func.count(AuditLog.id)).where(AuditLog.run_id == run_id)) or 0)
    items = list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.run_id == run_id)
            .order_by(AuditLog.created_at.asc(), AuditLog.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, total


def list_all_audit(
    db: Session,
    *,
    run_id: uuid.UUID | None = None,
    event: str | None = None,
    actor_type: AuditActorType | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[AuditLog], int]:
    """List audit entries across runs for admin inspection with optional filters."""
    filters = []
    if run_id is not None:
        filters.append(AuditLog.run_id == run_id)
    if event is not None and event.strip():
        filters.append(AuditLog.event == event.strip())
    if actor_type is not None:
        filters.append(AuditLog.actor_type == actor_type.value)

    total_stmt = select(func.count(AuditLog.id))
    items_stmt = select(AuditLog)
    for condition in filters:
        total_stmt = total_stmt.where(condition)
        items_stmt = items_stmt.where(condition)

    total = int(db.scalar(total_stmt) or 0)
    items = list(
        db.scalars(
            items_stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, total
