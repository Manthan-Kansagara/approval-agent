import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.db.base import utc_now
from app.models.approval import Approval, ApprovalDecision
from app.models.audit_log import AuditActorType
from app.models.run import Run, RunState
from app.models.user import User, UserRole
from app.schemas.run import ApproveRunRequest, RejectRunRequest
from app.services.audit_service import record_audit_event, transition_and_audit
from app.services.state_machine import validate_transition
from app.tools.registry import build_default_registry


def _load_run_for_decision(
    db: Session,
    *,
    run_id: uuid.UUID,
    actor: User,
    target_state: RunState,
) -> Run:
    run = db.scalar(select(Run).where(Run.id == run_id).with_for_update())
    if run is None:
        raise AppError(
            status_code=404,
            code="RUN_NOT_FOUND",
            message="Workflow run not found.",
        )

    if run.requester_id == actor.id:
        raise AppError(
            status_code=403,
            code="SELF_APPROVAL_FORBIDDEN",
            message="You cannot approve or reject your own workflow run.",
        )

    existing_approval = db.scalar(select(Approval).where(Approval.run_id == run.id))
    if existing_approval is not None:
        raise AppError(
            status_code=409,
            code="ALREADY_DECIDED",
            message="A human decision has already been recorded for this run.",
        )

    validate_transition(run.state, target_state)
    return run


def approve_run(
    db: Session,
    *,
    run_id: uuid.UUID,
    reviewer: User,
    payload: ApproveRunRequest,
    settings: Settings,
) -> Run:
    """Record approval (optionally with edited action) and move run to approved."""
    run = _load_run_for_decision(
        db,
        run_id=run_id,
        actor=reviewer,
        target_state=RunState.APPROVED,
    )

    registry = build_default_registry(settings)

    if payload.edited_action is not None:
        validated = registry.validate_action(
            payload.edited_action.action_type,
            payload.edited_action.arguments,
        )
        decision = ApprovalDecision.EDITED_APPROVED.value
        edited_action_dict: dict[str, Any] | None = {
            "action_type": validated.action_type.value,
            "arguments": validated.arguments,
            "requires_admin_approval": validated.requires_admin_approval,
        }
        base_proposal = dict(run.proposed_action or {})
        final_action_dict: dict[str, Any] = {
            **base_proposal,
            "action_type": validated.action_type.value,
            "arguments": validated.arguments,
            "requires_admin_approval": validated.requires_admin_approval,
        }
    else:
        if run.proposed_action is None:
            raise AppError(
                status_code=409,
                code="MISSING_PROPOSED_ACTION",
                message="Run has no proposed action to approve.",
            )
        raw_action_type = str(run.proposed_action.get("action_type", ""))
        raw_arguments = run.proposed_action.get("arguments")
        if not isinstance(raw_arguments, dict):
            raw_arguments = {}
        validated = registry.validate_action(raw_action_type, raw_arguments)
        decision = ApprovalDecision.APPROVED.value
        edited_action_dict = None
        final_action_dict = {
            **run.proposed_action,
            "action_type": validated.action_type.value,
            "arguments": validated.arguments,
            "requires_admin_approval": validated.requires_admin_approval,
        }

    if validated.requires_admin_approval and reviewer.role != UserRole.ADMIN.value:
        raise AppError(
            status_code=403,
            code="ADMIN_APPROVAL_REQUIRED",
            message=(
                "Admin privileges are required to approve credits above "
                f"{settings.credit_approval_admin_threshold:.2f}."
            ),
        )

    now = utc_now()
    run.final_action = final_action_dict
    db.add(
        Approval(
            run_id=run.id,
            reviewer_id=reviewer.id,
            decision=decision,
            comment=payload.comment,
            edited_action=edited_action_dict,
            decided_at=now,
        )
    )
    audit_event = (
        "run_edited_approved"
        if decision == ApprovalDecision.EDITED_APPROVED.value
        else "run_approved"
    )
    record_audit_event(
        db,
        run_id=run.id,
        actor_type=AuditActorType.USER,
        actor_id=reviewer.id,
        event=audit_event,
        details={
            "decision": decision,
            "action_type": validated.action_type.value,
            "requires_admin_approval": validated.requires_admin_approval,
            "has_comment": payload.comment is not None,
        },
    )
    transition_and_audit(
        db,
        run,
        RunState.APPROVED,
        actor_type=AuditActorType.USER,
        actor_id=reviewer.id,
    )

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            status_code=409,
            code="ALREADY_DECIDED",
            message="A human decision has already been recorded for this run.",
        ) from exc

    db.refresh(run)
    return run


def reject_run(
    db: Session,
    *,
    run_id: uuid.UUID,
    reviewer: User,
    payload: RejectRunRequest,
) -> Run:
    """Record rejection and move run to the terminal rejected state."""
    run = _load_run_for_decision(
        db,
        run_id=run_id,
        actor=reviewer,
        target_state=RunState.REJECTED,
    )

    now = utc_now()
    db.add(
        Approval(
            run_id=run.id,
            reviewer_id=reviewer.id,
            decision=ApprovalDecision.REJECTED.value,
            comment=payload.comment,
            edited_action=None,
            decided_at=now,
        )
    )
    record_audit_event(
        db,
        run_id=run.id,
        actor_type=AuditActorType.USER,
        actor_id=reviewer.id,
        event="run_rejected",
        details={"decision": "rejected", "has_comment": payload.comment is not None},
    )
    transition_and_audit(
        db,
        run,
        RunState.REJECTED,
        actor_type=AuditActorType.USER,
        actor_id=reviewer.id,
        completed_at=now,
    )

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            status_code=409,
            code="ALREADY_DECIDED",
            message="A human decision has already been recorded for this run.",
        ) from exc

    db.refresh(run)
    return run
