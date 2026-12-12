from datetime import UTC, datetime

import pytest

from app.models.run import Run, RunState
from app.services.state_machine import (
    ALLOWED_TRANSITIONS,
    TERMINAL_STATES,
    InvalidStateTransitionError,
    allowed_next_states,
    can_transition,
    is_terminal_state,
    transition_run_state,
    validate_transition,
)


def test_every_run_state_is_defined_in_transition_table() -> None:
    assert set(ALLOWED_TRANSITIONS.keys()) == set(RunState)
    expected_terminal = frozenset(
        {RunState.COMPLETED, RunState.REJECTED, RunState.NEEDS_MANUAL_REVIEW}
    )
    assert expected_terminal == TERMINAL_STATES


def test_happy_path_approval_and_execution_transitions() -> None:
    chain = [
        RunState.RECEIVED,
        RunState.CLASSIFIED,
        RunState.GATHERING,
        RunState.PROPOSED,
        RunState.AWAITING_APPROVAL,
        RunState.APPROVED,
        RunState.EXECUTING,
        RunState.COMPLETED,
    ]
    for current, nxt in zip(chain, chain[1:], strict=False):
        assert can_transition(current, nxt) is True
        assert validate_transition(current, nxt) == nxt


def test_rejection_and_manual_review_paths_are_allowed() -> None:
    assert can_transition(RunState.AWAITING_APPROVAL, RunState.REJECTED) is True
    for pre_approval_state in (
        RunState.RECEIVED,
        RunState.CLASSIFIED,
        RunState.GATHERING,
        RunState.PROPOSED,
    ):
        assert can_transition(pre_approval_state, RunState.NEEDS_MANUAL_REVIEW) is True


def test_failed_run_can_retry_to_received() -> None:
    assert can_transition(RunState.EXECUTING, RunState.FAILED) is True
    assert can_transition(RunState.FAILED, RunState.RECEIVED) is True
    assert can_transition(RunState.FAILED, RunState.APPROVED) is True
    assert allowed_next_states(RunState.FAILED) == frozenset({RunState.RECEIVED, RunState.APPROVED})


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (RunState.RECEIVED, RunState.COMPLETED),
        (RunState.RECEIVED, RunState.APPROVED),
        (RunState.RECEIVED, RunState.EXECUTING),
        (RunState.CLASSIFIED, RunState.PROPOSED),
        (RunState.PROPOSED, RunState.APPROVED),
        (RunState.AWAITING_APPROVAL, RunState.EXECUTING),
        (RunState.APPROVED, RunState.COMPLETED),
        (RunState.RECEIVED, RunState.RECEIVED),
        (RunState.AWAITING_APPROVAL, RunState.AWAITING_APPROVAL),
    ],
)
def test_illegal_skips_and_self_transitions_are_rejected(
    current: RunState,
    target: RunState,
) -> None:
    assert can_transition(current, target) is False
    with pytest.raises(InvalidStateTransitionError) as exc_info:
        validate_transition(current, target)

    err = exc_info.value
    assert err.status_code == 409
    assert err.code == "INVALID_STATE_TRANSITION"
    assert err.details["current_state"] == current.value
    assert err.details["target_state"] == target.value


@pytest.mark.parametrize("terminal", sorted(TERMINAL_STATES, key=lambda s: s.value))
def test_terminal_states_forbid_all_outgoing_transitions(terminal: RunState) -> None:
    assert is_terminal_state(terminal) is True
    assert allowed_next_states(terminal) == frozenset()
    for target in RunState:
        assert can_transition(terminal, target) is False
        with pytest.raises(InvalidStateTransitionError):
            validate_transition(terminal, target)


def test_unknown_state_strings_are_rejected() -> None:
    assert can_transition("bogus", RunState.CLASSIFIED) is False
    assert can_transition(RunState.RECEIVED, "bogus") is False

    with pytest.raises(InvalidStateTransitionError) as exc_info:
        validate_transition(RunState.RECEIVED, "bogus")
    assert exc_info.value.status_code == 409
    assert exc_info.value.details["allowed_states"] == [
        "classified",
        "failed",
        "needs_manual_review",
    ]


def test_transition_run_state_updates_run_and_clears_failure_reason_on_retry() -> None:
    run = Run(
        input_text="Issue a credit",
        idempotency_key="sm-test-1",
        state=RunState.EXECUTING.value,
    )
    transition_run_state(run, RunState.FAILED, failure_reason="Mock timeout")
    assert run.state == RunState.FAILED.value
    assert run.failure_reason == "Mock timeout"

    transition_run_state(run, RunState.RECEIVED)
    assert run.state == RunState.RECEIVED.value
    assert run.failure_reason is None


def test_transition_run_state_leaves_state_unchanged_on_invalid_transition() -> None:
    completed_at = datetime.now(UTC)
    run = Run(
        input_text="Check order",
        idempotency_key="sm-test-2",
        state=RunState.PROPOSED.value,
    )

    with pytest.raises(InvalidStateTransitionError):
        transition_run_state(run, RunState.EXECUTING, completed_at=completed_at)

    assert run.state == RunState.PROPOSED.value
    assert run.completed_at is None
