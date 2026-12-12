from datetime import datetime

from app.core.errors import AppError
from app.models.run import Run, RunState

# Single source of truth for allowed workflow transitions.
ALLOWED_TRANSITIONS: dict[RunState, frozenset[RunState]] = {
    RunState.RECEIVED: frozenset(
        {RunState.CLASSIFIED, RunState.FAILED, RunState.NEEDS_MANUAL_REVIEW}
    ),
    RunState.CLASSIFIED: frozenset(
        {RunState.GATHERING, RunState.FAILED, RunState.NEEDS_MANUAL_REVIEW}
    ),
    RunState.GATHERING: frozenset(
        {RunState.PROPOSED, RunState.FAILED, RunState.NEEDS_MANUAL_REVIEW}
    ),
    RunState.PROPOSED: frozenset(
        {RunState.AWAITING_APPROVAL, RunState.FAILED, RunState.NEEDS_MANUAL_REVIEW}
    ),
    RunState.AWAITING_APPROVAL: frozenset({RunState.APPROVED, RunState.REJECTED, RunState.FAILED}),
    RunState.APPROVED: frozenset({RunState.EXECUTING, RunState.FAILED}),
    RunState.EXECUTING: frozenset({RunState.COMPLETED, RunState.FAILED}),
    RunState.FAILED: frozenset({RunState.RECEIVED, RunState.APPROVED}),
    RunState.COMPLETED: frozenset(),
    RunState.REJECTED: frozenset(),
    RunState.NEEDS_MANUAL_REVIEW: frozenset(),
}

TERMINAL_STATES: frozenset[RunState] = frozenset(
    state for state, targets in ALLOWED_TRANSITIONS.items() if not targets
)


class InvalidStateTransitionError(AppError):
    """Raised when a workflow run attempts a transition not permitted by ALLOWED_TRANSITIONS."""

    def __init__(
        self,
        *,
        current_state: str,
        target_state: str,
        allowed_states: list[str] | None = None,
    ) -> None:
        super().__init__(
            status_code=409,
            code="INVALID_STATE_TRANSITION",
            message=f"Cannot transition run from '{current_state}' to '{target_state}'.",
            details={
                "current_state": current_state,
                "target_state": target_state,
                "allowed_states": allowed_states or [],
            },
        )


def parse_run_state(raw_state: str | RunState) -> RunState:
    """Convert a string or RunState into a validated RunState enum member."""
    if isinstance(raw_state, RunState):
        return raw_state
    try:
        return RunState(raw_state)
    except ValueError as exc:
        raise InvalidStateTransitionError(
            current_state=str(raw_state),
            target_state=str(raw_state),
        ) from exc


def allowed_next_states(current: str | RunState) -> frozenset[RunState]:
    """Return all legal target states from the given state."""
    current_state = parse_run_state(current)
    return ALLOWED_TRANSITIONS[current_state]


def is_terminal_state(state: str | RunState) -> bool:
    """Return True when no further transitions are permitted from the given state."""
    return parse_run_state(state) in TERMINAL_STATES


def can_transition(current: str | RunState, target: str | RunState) -> bool:
    """Return True if transitioning from current to target is permitted."""
    try:
        current_state = parse_run_state(current)
        target_state = parse_run_state(target)
    except InvalidStateTransitionError:
        return False
    return target_state in ALLOWED_TRANSITIONS[current_state]


def validate_transition(current: str | RunState, target: str | RunState) -> RunState:
    """Validate a state transition and return the target RunState or raise 409."""
    current_state = parse_run_state(current)
    try:
        target_state = parse_run_state(target)
    except InvalidStateTransitionError as exc:
        allowed = sorted(state.value for state in ALLOWED_TRANSITIONS[current_state])
        raise InvalidStateTransitionError(
            current_state=current_state.value,
            target_state=str(target),
            allowed_states=allowed,
        ) from exc

    allowed_targets = ALLOWED_TRANSITIONS[current_state]
    if target_state not in allowed_targets:
        raise InvalidStateTransitionError(
            current_state=current_state.value,
            target_state=target_state.value,
            allowed_states=sorted(state.value for state in allowed_targets),
        )
    return target_state


def transition_run_state(
    run: Run,
    target: str | RunState,
    *,
    failure_reason: str | None = None,
    completed_at: datetime | None = None,
) -> Run:
    """Apply a validated state transition to a Run ORM model in memory."""
    target_state = validate_transition(run.state, target)
    run.state = target_state.value

    if target_state in {RunState.FAILED, RunState.NEEDS_MANUAL_REVIEW}:
        run.failure_reason = failure_reason
    elif target_state in {RunState.RECEIVED, RunState.APPROVED}:
        # Clear any previous failure reason when a failed run is retried.
        run.failure_reason = None

    if completed_at is not None:
        run.completed_at = completed_at

    return run
