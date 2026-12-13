import uuid
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import (
    get_current_user,
    get_llm_client,
    get_session_factory,
    get_tool_registry,
    require_reviewer,
)
from app.core.config import Settings, get_settings
from app.core.rate_limit import SlidingWindowRateLimiter
from app.db.session import get_db
from app.llm.base import LLMClient
from app.models.run import RunState
from app.models.user import User
from app.schemas.audit import AuditLogResponse
from app.schemas.common import PaginatedResponse
from app.schemas.run import (
    ApprovalResponse,
    ApproveRunRequest,
    CreateRunRequest,
    ExecutionResponse,
    RejectRunRequest,
    RunDetailResponse,
    RunSummaryResponse,
    ToolCallResponse,
)
from app.services import (
    approval_service,
    audit_service,
    execution_service,
    langgraph_workflow,
    workflow_service,
)
from app.tools.registry import ToolRegistry

router = APIRouter(prefix="/runs", tags=["runs"])

_initial_settings = get_settings()
run_rate_limiter = SlidingWindowRateLimiter(
    max_requests=_initial_settings.run_rate_limit_max_requests,
    window_seconds=_initial_settings.run_rate_limit_window_seconds,
)


def _build_run_detail(db: Session, run_id: uuid.UUID, current_user: User) -> RunDetailResponse:
    run, tool_calls, approval, execution = workflow_service.get_run_with_related(
        db,
        run_id=run_id,
        current_user=current_user,
    )
    base = RunSummaryResponse.model_validate(run).model_dump()
    return RunDetailResponse(
        **base,
        gathered_context=run.gathered_context,
        tool_calls=[ToolCallResponse.model_validate(tc) for tc in tool_calls],
        approval=ApprovalResponse.model_validate(approval) if approval is not None else None,
        execution=ExecutionResponse.model_validate(execution) if execution is not None else None,
    )


@router.post(
    "",
    response_model=RunSummaryResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_run(
    payload: CreateRunRequest,
    response: Response,
    background_tasks: BackgroundTasks,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    llm_client: Annotated[LLMClient, Depends(get_llm_client)],
    registry: Annotated[ToolRegistry, Depends(get_tool_registry)],
    session_factory: Annotated[Callable[[], Session], Depends(get_session_factory)],
    idempotency_key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=1, max_length=128),
    ],
) -> RunSummaryResponse:
    """Create a workflow run idempotently and start pre-approval steps in the background."""
    run_rate_limiter.check(f"runs:create:{current_user.id}")

    run, created = workflow_service.create_or_get_run(
        db,
        requester=current_user,
        input_text=payload.input_text,
        idempotency_key=idempotency_key,
    )
    if not created:
        response.status_code = status.HTTP_200_OK
        return RunSummaryResponse.model_validate(run)

    background_tasks.add_task(
        workflow_service.process_workflow_run,
        run.id,
        session_factory=session_factory,
        llm_client=llm_client,
        settings=settings,
        registry=registry,
    )
    return RunSummaryResponse.model_validate(run)


@router.get("", response_model=PaginatedResponse[RunSummaryResponse])
def list_runs(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    state: Annotated[RunState | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[RunSummaryResponse]:
    """List workflow runs (requesters see only their own; reviewers/admins see all)."""
    items, total = workflow_service.list_runs(
        db,
        current_user=current_user,
        state=state,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[RunSummaryResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{run_id}", response_model=RunDetailResponse)
def get_run(
    run_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> RunDetailResponse:
    """Return full run details including tool calls, approval, and execution."""
    return _build_run_detail(db, run_id, current_user)


@router.post("/{run_id}/approve", response_model=RunDetailResponse)
def approve_run(
    run_id: uuid.UUID,
    payload: ApproveRunRequest,
    reviewer: Annotated[User, Depends(require_reviewer)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    llm_client: Annotated[LLMClient, Depends(get_llm_client)],
    registry: Annotated[ToolRegistry, Depends(get_tool_registry)],
) -> RunDetailResponse:
    """Approve (or edit and approve) a run and resume the LangGraph execution step."""
    approval_service.approve_run(
        db,
        run_id=run_id,
        reviewer=reviewer,
        payload=payload,
        settings=settings,
    )
    decision: Literal["approved", "edited_approved"] = (
        "edited_approved" if payload.edited_action is not None else "approved"
    )
    langgraph_workflow.resume_after_decision_graph(
        run_id,
        decision=decision,
        db=db,
        llm_client=llm_client,
        settings=settings,
        registry=registry,
    )
    return _build_run_detail(db, run_id, reviewer)


@router.post("/{run_id}/reject", response_model=RunDetailResponse)
def reject_run(
    run_id: uuid.UUID,
    payload: RejectRunRequest,
    reviewer: Annotated[User, Depends(require_reviewer)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    llm_client: Annotated[LLMClient, Depends(get_llm_client)],
    registry: Annotated[ToolRegistry, Depends(get_tool_registry)],
) -> RunDetailResponse:
    """Reject a run waiting for human decision and close its LangGraph checkpoint."""
    approval_service.reject_run(
        db,
        run_id=run_id,
        reviewer=reviewer,
        payload=payload,
    )
    langgraph_workflow.resume_after_decision_graph(
        run_id,
        decision="rejected",
        db=db,
        llm_client=llm_client,
        settings=settings,
        registry=registry,
    )
    return _build_run_detail(db, run_id, reviewer)


@router.post("/{run_id}/retry", response_model=RunDetailResponse)
def retry_run(
    run_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    reviewer: Annotated[User, Depends(require_reviewer)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    llm_client: Annotated[LLMClient, Depends(get_llm_client)],
    registry: Annotated[ToolRegistry, Depends(get_tool_registry)],
    session_factory: Annotated[Callable[[], Session], Depends(get_session_factory)],
) -> RunDetailResponse:
    """Retry a failed workflow run from pre-approval gathering or approved execution."""
    run, needs_execution = workflow_service.retry_run(db, run_id=run_id, reviewer=reviewer)
    if needs_execution:
        execution_service.execute_approved_run(
            db,
            run_id=run.id,
            settings=settings,
            registry=registry,
        )
    else:
        background_tasks.add_task(
            workflow_service.process_workflow_run,
            run.id,
            session_factory=session_factory,
            llm_client=llm_client,
            settings=settings,
            registry=registry,
        )
    return _build_run_detail(db, run.id, reviewer)


@router.get("/{run_id}/audit", response_model=PaginatedResponse[AuditLogResponse])
def get_run_audit(
    run_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[AuditLogResponse]:
    """Return chronological audit trail entries for a specific workflow run."""
    items, total = audit_service.list_run_audit(
        db,
        run_id=run_id,
        current_user=current_user,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse(
        items=[AuditLogResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
