import uuid
from collections.abc import Callable

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.llm.base import LLMClient
from app.models.approval import Approval, ApprovalDecision
from app.models.audit_log import AuditActorType
from app.models.execution import Execution, ExecutionStatus
from app.models.run import Run, RunState
from app.models.tool_call import ToolCall
from app.models.user import User, UserRole
from app.schemas.workflow import ClassificationOutput
from app.services.audit_service import record_audit_event, transition_and_audit
from app.services.classification_service import ClassificationFailedError, classify_request
from app.services.gathering_service import (
    GatheringFailedError,
    GatheringToolError,
    RecordedToolCall,
    gather_context,
)
from app.services.proposal_service import ProposalFailedError, propose_action
from app.services.state_machine import validate_transition
from app.tools.registry import ToolRegistry, build_default_registry

logger = get_logger("app.workflow")

INCOMPLETE_PRE_APPROVAL_STATES = (
    RunState.RECEIVED.value,
    RunState.CLASSIFIED.value,
    RunState.GATHERING.value,
    RunState.PROPOSED.value,
)


def create_or_get_run(
    db: Session,
    *,
    requester: User,
    input_text: str,
    idempotency_key: str,
) -> tuple[Run, bool]:
    """Create a workflow run or return the existing run for (requester, idempotency_key)."""
    cleaned_key = idempotency_key.strip()
    if not cleaned_key:
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Idempotency-Key header cannot be blank.",
        )

    existing = db.scalar(
        select(Run).where(
            Run.requester_id == requester.id,
            Run.idempotency_key == cleaned_key,
        )
    )
    if existing is not None:
        return existing, False

    run = Run(
        requester_id=requester.id,
        input_text=input_text,
        state=RunState.RECEIVED.value,
        idempotency_key=cleaned_key,
    )
    db.add(run)
    try:
        db.flush()
        record_audit_event(
            db,
            run_id=run.id,
            actor_type=AuditActorType.USER,
            actor_id=requester.id,
            event="run_created",
            details={"state": RunState.RECEIVED.value, "idempotency_key": cleaned_key},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        winner = db.scalar(
            select(Run).where(
                Run.requester_id == requester.id,
                Run.idempotency_key == cleaned_key,
            )
        )
        if winner is not None:
            return winner, False
        raise

    db.refresh(run)
    return run, True


def list_runs(
    db: Session,
    *,
    current_user: User,
    state: RunState | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[Run], int]:
    """List runs with role-based filtering and pagination."""
    filters = []
    if current_user.role == UserRole.REQUESTER.value:
        filters.append(Run.requester_id == current_user.id)
    if state is not None:
        filters.append(Run.state == state.value)

    total_stmt = select(func.count(Run.id))
    items_stmt = select(Run)
    for condition in filters:
        total_stmt = total_stmt.where(condition)
        items_stmt = items_stmt.where(condition)

    total = int(db.scalar(total_stmt) or 0)
    items = list(
        db.scalars(items_stmt.order_by(Run.created_at.desc()).limit(limit).offset(offset)).all()
    )
    return items, total


def get_run_with_related(
    db: Session,
    *,
    run_id: uuid.UUID,
    current_user: User,
) -> tuple[Run, list[ToolCall], Approval | None, Execution | None]:
    """Fetch a run and its related tool calls, approval, and execution with ownership check."""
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

    tool_calls = list(
        db.scalars(
            select(ToolCall).where(ToolCall.run_id == run.id).order_by(ToolCall.created_at.asc())
        ).all()
    )
    approval = db.scalar(select(Approval).where(Approval.run_id == run.id))
    execution = db.scalar(select(Execution).where(Execution.run_id == run.id))
    return run, tool_calls, approval, execution


def _persist_tool_calls(
    db: Session,
    *,
    run_id: uuid.UUID,
    tool_calls: list[RecordedToolCall],
) -> None:
    for recorded in tool_calls:
        db.add(
            ToolCall(
                run_id=run_id,
                tool_name=recorded.tool_name,
                input=recorded.input,
                output=recorded.output,
                status=recorded.status,
                error_message=recorded.error_message,
                duration_ms=recorded.duration_ms,
                attempt=recorded.attempt,
            )
        )
        record_audit_event(
            db,
            run_id=run_id,
            actor_type=AuditActorType.SYSTEM,
            event="tool_called",
            details={
                "tool_name": recorded.tool_name,
                "status": recorded.status,
                "attempt": recorded.attempt,
                "duration_ms": recorded.duration_ms,
            },
        )


def _move_to_terminal_outcome(
    db: Session,
    *,
    run_id: uuid.UUID,
    target_state: RunState,
    reason: str,
    tool_calls: list[RecordedToolCall] | None = None,
) -> Run:
    db.rollback()
    run = db.get(Run, run_id)
    if run is None:
        raise AppError(
            status_code=404,
            code="RUN_NOT_FOUND",
            message="Workflow run not found.",
        )
    if tool_calls:
        _persist_tool_calls(db, run_id=run.id, tool_calls=tool_calls)
    event_name = "run_failed" if target_state == RunState.FAILED else "run_manual_review_required"
    record_audit_event(
        db,
        run_id=run.id,
        actor_type=AuditActorType.SYSTEM,
        event=event_name,
        details={"reason": reason},
    )
    transition_and_audit(db, run, target_state, failure_reason=reason)
    db.commit()
    db.refresh(run)
    return run


def advance_run(
    run_id: uuid.UUID,
    *,
    db: Session,
    llm_client: LLMClient,
    settings: Settings,
    registry: ToolRegistry | None = None,
) -> Run:
    """Advance a run step-by-step from its persisted state and pause at awaiting_approval."""
    run = db.get(Run, run_id)
    if run is None:
        raise AppError(
            status_code=404,
            code="RUN_NOT_FOUND",
            message="Workflow run not found.",
        )

    active_registry = registry or build_default_registry(settings)

    try:
        while run.state in INCOMPLETE_PRE_APPROVAL_STATES:
            if run.state == RunState.RECEIVED.value:
                cls_step = classify_request(
                    run.input_text,
                    llm_client=llm_client,
                    timeout_s=settings.llm_timeout_seconds,
                )
                run.classification = cls_step.classification.model_dump(mode="json")
                record_audit_event(
                    db,
                    run_id=run.id,
                    actor_type=AuditActorType.MODEL,
                    event="model_classified",
                    details={
                        "category": cls_step.classification.category.value,
                        "urgency": cls_step.classification.urgency.value,
                        "confidence": cls_step.classification.confidence,
                        "model": cls_step.model,
                        "input_tokens": cls_step.input_tokens,
                        "output_tokens": cls_step.output_tokens,
                        "latency_ms": cls_step.latency_ms,
                    },
                )
                transition_and_audit(db, run, RunState.CLASSIFIED)
                db.commit()
                db.refresh(run)
                continue

            if run.state == RunState.CLASSIFIED.value:
                transition_and_audit(db, run, RunState.GATHERING)
                db.commit()
                db.refresh(run)
                continue

            if run.state == RunState.GATHERING.value:
                if run.classification is None:
                    raise ClassificationFailedError(
                        "Missing classification; manual review required."
                    )
                classification = ClassificationOutput.model_validate(run.classification)

                if run.gathered_context is None:
                    gather_step = gather_context(
                        run.input_text,
                        classification,
                        llm_client=llm_client,
                        registry=active_registry,
                        max_tool_calls=settings.max_tool_calls_per_run,
                        timeout_s=settings.llm_timeout_seconds,
                    )
                    _persist_tool_calls(db, run_id=run.id, tool_calls=gather_step.tool_calls)
                    run.gathered_context = gather_step.gathered_context
                    db.commit()
                    db.refresh(run)

                proposal_step = propose_action(
                    run.input_text,
                    classification,
                    run.gathered_context or {"evidence": []},
                    llm_client=llm_client,
                    registry=active_registry,
                    timeout_s=settings.llm_timeout_seconds,
                )
                run.proposed_action = proposal_step.proposed_action.model_dump(mode="json")
                record_audit_event(
                    db,
                    run_id=run.id,
                    actor_type=AuditActorType.MODEL,
                    event="model_proposed",
                    details={
                        "action_type": proposal_step.proposed_action.action_type.value,
                        "requires_admin_approval": (
                            proposal_step.proposed_action.requires_admin_approval
                        ),
                        "model": proposal_step.model,
                        "input_tokens": proposal_step.input_tokens,
                        "output_tokens": proposal_step.output_tokens,
                        "latency_ms": proposal_step.latency_ms,
                    },
                )
                transition_and_audit(db, run, RunState.PROPOSED)
                db.commit()
                db.refresh(run)
                continue

            if run.state == RunState.PROPOSED.value:
                transition_and_audit(db, run, RunState.AWAITING_APPROVAL)
                db.commit()
                db.refresh(run)
                break
    except GatheringToolError as exc:
        logger.warning("workflow_tool_failed run_id=%s reason=%s", run_id, exc.reason)
        return _move_to_terminal_outcome(
            db,
            run_id=run_id,
            target_state=RunState.FAILED,
            reason=exc.reason,
            tool_calls=exc.tool_calls,
        )
    except (ClassificationFailedError, GatheringFailedError, ProposalFailedError) as exc:
        logger.warning("workflow_manual_review run_id=%s reason=%s", run_id, exc.reason)
        return _move_to_terminal_outcome(
            db,
            run_id=run_id,
            target_state=RunState.NEEDS_MANUAL_REVIEW,
            reason=exc.reason,
        )

    return run


def retry_run(
    db: Session,
    *,
    run_id: uuid.UUID,
    reviewer: User,
) -> tuple[Run, bool]:
    """Transition a failed run back to received (pre-approval) or approved (post-approval)."""
    run = db.scalar(select(Run).where(Run.id == run_id).with_for_update())
    if run is None:
        raise AppError(
            status_code=404,
            code="RUN_NOT_FOUND",
            message="Workflow run not found.",
        )

    approval = db.scalar(select(Approval).where(Approval.run_id == run.id))
    execution = db.scalar(select(Execution).where(Execution.run_id == run.id))

    if approval is not None and approval.decision in {
        ApprovalDecision.APPROVED.value,
        ApprovalDecision.EDITED_APPROVED.value,
    }:
        validate_transition(run.state, RunState.APPROVED)
        if execution is not None and execution.status == ExecutionStatus.SUCCEEDED.value:
            raise AppError(
                status_code=409,
                code="ALREADY_EXECUTED",
                message="Approved action already succeeded for this run.",
            )
        record_audit_event(
            db,
            run_id=run.id,
            actor_type=AuditActorType.USER,
            actor_id=reviewer.id,
            event="run_retried",
            details={"target_state": RunState.APPROVED.value},
        )
        transition_and_audit(
            db,
            run,
            RunState.APPROVED,
            actor_type=AuditActorType.USER,
            actor_id=reviewer.id,
        )
        db.commit()
        db.refresh(run)
        return run, True

    validate_transition(run.state, RunState.RECEIVED)
    run.classification = None
    run.gathered_context = None
    run.proposed_action = None
    record_audit_event(
        db,
        run_id=run.id,
        actor_type=AuditActorType.USER,
        actor_id=reviewer.id,
        event="run_retried",
        details={"target_state": RunState.RECEIVED.value},
    )
    transition_and_audit(
        db,
        run,
        RunState.RECEIVED,
        actor_type=AuditActorType.USER,
        actor_id=reviewer.id,
    )
    db.commit()
    db.refresh(run)
    return run, False


def process_workflow_run(
    run_id: uuid.UUID,
    *,
    session_factory: Callable[[], Session],
    llm_client: LLMClient,
    settings: Settings,
    registry: ToolRegistry | None = None,
) -> None:
    """Background task entry point advancing a workflow run using an independent DB session."""
    with session_factory() as db:
        try:
            advance_run(
                run_id,
                db=db,
                llm_client=llm_client,
                settings=settings,
                registry=registry,
            )
        except Exception as exc:
            logger.exception(
                "workflow_unexpected_error run_id=%s err=%s", run_id, type(exc).__name__
            )
            db.rollback()
            run = db.get(Run, run_id)
            if run is not None and run.state in INCOMPLETE_PRE_APPROVAL_STATES:
                reason = "Unexpected workflow error; manual review required."
                record_audit_event(
                    db,
                    run_id=run.id,
                    actor_type=AuditActorType.SYSTEM,
                    event="run_manual_review_required",
                    details={"reason": reason},
                )
                transition_and_audit(
                    db,
                    run,
                    RunState.NEEDS_MANUAL_REVIEW,
                    failure_reason=reason,
                )
                db.commit()


def resume_incomplete_runs(
    *,
    db: Session,
    llm_client: LLMClient,
    settings: Settings,
    registry: ToolRegistry | None = None,
    limit: int = 100,
) -> list[Run]:
    """Resume runs left in pre-approval intermediate states after a worker restart."""
    incomplete = list(
        db.scalars(
            select(Run)
            .where(Run.state.in_(INCOMPLETE_PRE_APPROVAL_STATES))
            .order_by(Run.created_at.asc())
            .limit(limit)
        ).all()
    )
    resumed: list[Run] = []
    for run in incomplete:
        resumed.append(
            advance_run(
                run.id,
                db=db,
                llm_client=llm_client,
                settings=settings,
                registry=registry,
            )
        )
    return resumed
