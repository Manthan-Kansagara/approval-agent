import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Literal

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.llm.base import LLMClient
from app.models.audit_log import AuditActorType
from app.models.run import Run, RunState
from app.models.tool_call import ToolCall
from app.schemas.workflow import ClassificationOutput
from app.services import execution_service
from app.services.audit_service import record_audit_event, transition_and_audit
from app.services.classification_service import ClassificationFailedError, classify_request
from app.services.gathering_service import (
    GatheringFailedError,
    GatheringToolError,
    RecordedToolCall,
    gather_context,
)
from app.services.proposal_service import ProposalFailedError, propose_action
from app.tools.registry import ToolRegistry, build_default_registry

logger = get_logger("app.langgraph_workflow")

_MEMORY_CHECKPOINTER = InMemorySaver()
_SETUP_DONE_URIS: set[str] = set()


class WorkflowGraphState(BaseModel):
    """State persisted across LangGraph nodes for a single workflow run."""

    run_id: str
    state: str
    terminal_outcome: str | None = None
    failure_reason: str | None = None
    decision: str | None = None


def reset_memory_checkpointer() -> None:
    """Clear the shared in-memory checkpointer (intended for tests)."""
    _MEMORY_CHECKPOINTER.storage.clear()
    _MEMORY_CHECKPOINTER.writes.clear()


def _thread_config(run_id: uuid.UUID | str) -> RunnableConfig:
    return {"configurable": {"thread_id": str(run_id)}}


def ensure_postgres_checkpointer_setup(settings: Settings) -> None:
    """Create LangGraph checkpoint tables/indexes outside any SQLAlchemy transaction."""
    if settings.langgraph_checkpointer != "postgres":
        return
    conninfo = settings.postgres_conninfo
    if conninfo in _SETUP_DONE_URIS:
        return
    with PostgresSaver.from_conn_string(conninfo) as saver:
        saver.setup()
        _SETUP_DONE_URIS.add(conninfo)


@contextmanager
def resolve_checkpointer(
    settings: Settings,
    *,
    override: BaseCheckpointSaver[Any] | None = None,
) -> Iterator[BaseCheckpointSaver[Any]]:
    """Yield the configured LangGraph checkpointer (PostgresSaver or InMemorySaver)."""
    if override is not None:
        yield override
        return

    if settings.langgraph_checkpointer == "memory":
        yield _MEMORY_CHECKPOINTER
        return

    conninfo = settings.postgres_conninfo
    with PostgresSaver.from_conn_string(conninfo) as saver:
        if conninfo not in _SETUP_DONE_URIS:
            saver.setup()
            _SETUP_DONE_URIS.add(conninfo)
        yield saver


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


def build_workflow_graph(
    *,
    db: Session,
    llm_client: LLMClient,
    settings: Settings,
    registry: ToolRegistry | None = None,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> CompiledStateGraph[WorkflowGraphState, None, WorkflowGraphState, WorkflowGraphState]:
    """Compile the LangGraph workflow state machine with human-in-the-loop interrupt."""
    active_registry = registry or build_default_registry(settings)

    def _get_run_or_raise(run_id_str: str) -> Run:
        run_uuid = uuid.UUID(run_id_str)
        run = db.get(Run, run_uuid)
        if run is None:
            raise AppError(
                status_code=404,
                code="RUN_NOT_FOUND",
                message="Workflow run not found.",
            )
        return run

    def classify_node(state: WorkflowGraphState) -> dict[str, Any]:
        run = _get_run_or_raise(state.run_id)
        if run.state != RunState.RECEIVED.value:
            return {"state": run.state}
        try:
            cls_step = classify_request(
                run.input_text,
                llm_client=llm_client,
                timeout_s=settings.llm_timeout_seconds,
            )
        except ClassificationFailedError as exc:
            logger.warning("workflow_manual_review run_id=%s reason=%s", run.id, exc.reason)
            failed_run = _move_to_terminal_outcome(
                db,
                run_id=run.id,
                target_state=RunState.NEEDS_MANUAL_REVIEW,
                reason=exc.reason,
            )
            return {
                "state": failed_run.state,
                "terminal_outcome": RunState.NEEDS_MANUAL_REVIEW.value,
                "failure_reason": exc.reason,
            }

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
        return {"state": run.state, "terminal_outcome": None}

    def gather_node(state: WorkflowGraphState) -> dict[str, Any]:
        run = _get_run_or_raise(state.run_id)
        if run.state == RunState.CLASSIFIED.value:
            transition_and_audit(db, run, RunState.GATHERING)
            db.commit()
            db.refresh(run)

        if run.state != RunState.GATHERING.value:
            return {"state": run.state}

        if run.classification is None:
            reason = "Missing classification; manual review required."
            failed_run = _move_to_terminal_outcome(
                db,
                run_id=run.id,
                target_state=RunState.NEEDS_MANUAL_REVIEW,
                reason=reason,
            )
            return {
                "state": failed_run.state,
                "terminal_outcome": RunState.NEEDS_MANUAL_REVIEW.value,
                "failure_reason": reason,
            }

        classification = ClassificationOutput.model_validate(run.classification)
        if run.gathered_context is None:
            try:
                gather_step = gather_context(
                    run.input_text,
                    classification,
                    llm_client=llm_client,
                    registry=active_registry,
                    max_tool_calls=settings.max_tool_calls_per_run,
                    timeout_s=settings.llm_timeout_seconds,
                )
            except GatheringToolError as exc:
                logger.warning("workflow_tool_failed run_id=%s reason=%s", run.id, exc.reason)
                failed_run = _move_to_terminal_outcome(
                    db,
                    run_id=run.id,
                    target_state=RunState.FAILED,
                    reason=exc.reason,
                    tool_calls=exc.tool_calls,
                )
                return {
                    "state": failed_run.state,
                    "terminal_outcome": RunState.FAILED.value,
                    "failure_reason": exc.reason,
                }
            except GatheringFailedError as exc:
                logger.warning("workflow_manual_review run_id=%s reason=%s", run.id, exc.reason)
                failed_run = _move_to_terminal_outcome(
                    db,
                    run_id=run.id,
                    target_state=RunState.NEEDS_MANUAL_REVIEW,
                    reason=exc.reason,
                )
                return {
                    "state": failed_run.state,
                    "terminal_outcome": RunState.NEEDS_MANUAL_REVIEW.value,
                    "failure_reason": exc.reason,
                }

            _persist_tool_calls(db, run_id=run.id, tool_calls=gather_step.tool_calls)
            run.gathered_context = gather_step.gathered_context
            db.commit()
            db.refresh(run)

        return {"state": run.state, "terminal_outcome": None}

    def propose_node(state: WorkflowGraphState) -> dict[str, Any]:
        run = _get_run_or_raise(state.run_id)
        if run.state == RunState.GATHERING.value:
            if run.classification is None:
                reason = "Missing classification; manual review required."
                failed_run = _move_to_terminal_outcome(
                    db,
                    run_id=run.id,
                    target_state=RunState.NEEDS_MANUAL_REVIEW,
                    reason=reason,
                )
                return {
                    "state": failed_run.state,
                    "terminal_outcome": RunState.NEEDS_MANUAL_REVIEW.value,
                    "failure_reason": reason,
                }
            classification = ClassificationOutput.model_validate(run.classification)
            try:
                proposal_step = propose_action(
                    run.input_text,
                    classification,
                    run.gathered_context or {"evidence": []},
                    llm_client=llm_client,
                    registry=active_registry,
                    timeout_s=settings.llm_timeout_seconds,
                )
            except ProposalFailedError as exc:
                logger.warning("workflow_manual_review run_id=%s reason=%s", run.id, exc.reason)
                failed_run = _move_to_terminal_outcome(
                    db,
                    run_id=run.id,
                    target_state=RunState.NEEDS_MANUAL_REVIEW,
                    reason=exc.reason,
                )
                return {
                    "state": failed_run.state,
                    "terminal_outcome": RunState.NEEDS_MANUAL_REVIEW.value,
                    "failure_reason": exc.reason,
                }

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

        if run.state == RunState.PROPOSED.value:
            transition_and_audit(db, run, RunState.AWAITING_APPROVAL)
            db.commit()
            db.refresh(run)

        return {"state": run.state, "terminal_outcome": None}

    def human_approval_gate(state: WorkflowGraphState) -> dict[str, Any]:
        run = _get_run_or_raise(state.run_id)
        resume_payload = interrupt(
            {
                "run_id": str(run.id),
                "state": run.state,
                "proposed_action": run.proposed_action,
            }
        )
        decision_value = (
            resume_payload.get("decision")
            if isinstance(resume_payload, dict)
            else str(resume_payload)
        )
        db.refresh(run)
        return {"state": run.state, "decision": str(decision_value)}

    def execute_node(state: WorkflowGraphState) -> dict[str, Any]:
        run_uuid = uuid.UUID(state.run_id)
        execution = execution_service.execute_approved_run(
            db,
            run_id=run_uuid,
            settings=settings,
            registry=active_registry,
        )
        refreshed = _get_run_or_raise(state.run_id)
        return {
            "state": refreshed.state,
            "terminal_outcome": refreshed.state if execution else None,
        }

    def route_entry(
        state: WorkflowGraphState,
    ) -> Literal["classify", "gather", "propose", "human_approval_gate", "execute", "__end__"]:
        run = _get_run_or_raise(state.run_id)
        if run.state == RunState.RECEIVED.value:
            return "classify"
        if run.state == RunState.CLASSIFIED.value:
            return "gather"
        if run.state == RunState.GATHERING.value:
            return "propose" if run.gathered_context is not None else "gather"
        if run.state == RunState.PROPOSED.value:
            return "propose"
        if run.state == RunState.AWAITING_APPROVAL.value:
            return "human_approval_gate"
        if run.state == RunState.APPROVED.value:
            return "execute"
        return "__end__"

    def route_after_step(
        state: WorkflowGraphState,
    ) -> Literal["next", "__end__"]:
        if state.terminal_outcome is not None:
            return "__end__"
        return "next"

    def route_after_human(
        state: WorkflowGraphState,
    ) -> Literal["execute", "__end__"]:
        if state.decision in {"approved", "edited_approved"}:
            return "execute"
        if state.state == RunState.APPROVED.value:
            return "execute"
        return "__end__"

    builder: StateGraph[WorkflowGraphState, None, WorkflowGraphState, WorkflowGraphState] = (
        StateGraph(WorkflowGraphState)
    )
    builder.add_node("classify", classify_node)
    builder.add_node("gather", gather_node)
    builder.add_node("propose", propose_node)
    builder.add_node("human_approval_gate", human_approval_gate)
    builder.add_node("execute", execute_node)

    builder.add_conditional_edges(
        START,
        route_entry,
        {
            "classify": "classify",
            "gather": "gather",
            "propose": "propose",
            "human_approval_gate": "human_approval_gate",
            "execute": "execute",
            "__end__": END,
        },
    )
    builder.add_conditional_edges(
        "classify",
        route_after_step,
        {"next": "gather", "__end__": END},
    )
    builder.add_conditional_edges(
        "gather",
        route_after_step,
        {"next": "propose", "__end__": END},
    )
    builder.add_conditional_edges(
        "propose",
        route_after_step,
        {"next": "human_approval_gate", "__end__": END},
    )
    builder.add_conditional_edges(
        "human_approval_gate",
        route_after_human,
        {"execute": "execute", "__end__": END},
    )
    builder.add_edge("execute", END)

    return builder.compile(checkpointer=checkpointer)


def run_pre_approval_graph(
    run_id: uuid.UUID,
    *,
    db: Session,
    llm_client: LLMClient,
    settings: Settings,
    registry: ToolRegistry | None = None,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> Run:
    """Invoke the LangGraph state machine from the persisted DB state up to HITL interrupt."""
    # Close any open transaction before PostgresSaver.setup() runs CREATE INDEX CONCURRENTLY.
    if db.in_transaction():
        db.commit()

    with resolve_checkpointer(settings, override=checkpointer) as active_checkpointer:
        run = db.get(Run, run_id)
        if run is None:
            raise AppError(
                status_code=404,
                code="RUN_NOT_FOUND",
                message="Workflow run not found.",
            )
        graph = build_workflow_graph(
            db=db,
            llm_client=llm_client,
            settings=settings,
            registry=registry,
            checkpointer=active_checkpointer,
        )
        initial_state = WorkflowGraphState(run_id=str(run.id), state=run.state)
        graph.invoke(initial_state, config=_thread_config(run.id))

    db.refresh(run)
    return run


def resume_after_decision_graph(
    run_id: uuid.UUID,
    *,
    decision: Literal["approved", "edited_approved", "rejected"],
    db: Session,
    llm_client: LLMClient,
    settings: Settings,
    registry: ToolRegistry | None = None,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> Run:
    """Resume the paused LangGraph checkpoint after human approval or rejection."""
    if db.in_transaction():
        db.commit()

    with resolve_checkpointer(settings, override=checkpointer) as active_checkpointer:
        graph = build_workflow_graph(
            db=db,
            llm_client=llm_client,
            settings=settings,
            registry=registry,
            checkpointer=active_checkpointer,
        )
        cfg = _thread_config(run_id)
        snapshot = graph.get_state(cfg)
        if snapshot.next:
            graph.invoke(Command(resume={"decision": decision}), config=cfg)
        elif decision in {"approved", "edited_approved"}:
            execution_service.execute_approved_run(
                db,
                run_id=run_id,
                settings=settings,
                registry=registry,
            )

    run = db.get(Run, run_id)
    if run is None:
        raise AppError(
            status_code=404,
            code="RUN_NOT_FOUND",
            message="Workflow run not found.",
        )
    db.refresh(run)
    return run
