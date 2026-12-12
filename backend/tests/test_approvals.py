import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.run import Run, RunState
from app.models.user import User


def _create_awaiting_approval_run(
    db_session: Session,
    *,
    requester: User,
    action_type: str = "issue_credit",
    arguments: dict[str, object] | None = None,
    requires_admin: bool = False,
    state: RunState = RunState.AWAITING_APPROVAL,
) -> Run:
    args = arguments or {"customer_id": "CUST-102", "amount": 25.0}
    run = Run(
        requester_id=requester.id,
        input_text="Order ORD-5002 delayed; requesting courtesy credit.",
        state=state.value,
        classification={
            "category": "order_issue",
            "urgency": "medium",
            "confidence": 0.9,
            "rationale": "Order delay.",
        },
        gathered_context={"evidence": []},
        proposed_action={
            "action_type": action_type,
            "arguments": args,
            "rationale": "Courtesy credit for delayed shipment.",
            "evidence_used": ["check_order_status:ORD-5002"],
            "requires_admin_approval": requires_admin,
        },
        idempotency_key=f"approval-test-{uuid.uuid4()}",
    )
    db_session.add(run)
    db_session.commit()
    db_session.refresh(run)
    return run


def test_reviewer_can_approve_awaiting_run(
    client: TestClient,
    db_session: Session,
    requester_user: User,
    reviewer_user: User,
    reviewer_auth_headers: dict[str, str],
) -> None:
    run = _create_awaiting_approval_run(db_session, requester=requester_user)

    resp = client.post(
        f"/api/v1/runs/{run.id}/approve",
        headers=reviewer_auth_headers,
        json={"comment": "Verified delay in carrier log."},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["state"] == "completed"
    assert body["execution"]["status"] == "succeeded"
    assert body["final_action"]["action_type"] == "issue_credit"
    assert body["final_action"]["arguments"] == {"customer_id": "CUST-102", "amount": 25.0}
    assert body["approval"]["decision"] == "approved"
    assert body["approval"]["reviewer_id"] == str(reviewer_user.id)
    assert body["approval"]["comment"] == "Verified delay in carrier log."
    assert body["approval"]["edited_action"] is None


def test_reviewer_can_edit_and_approve_with_revalidation(
    client: TestClient,
    db_session: Session,
    requester_user: User,
    reviewer_auth_headers: dict[str, str],
) -> None:
    run = _create_awaiting_approval_run(db_session, requester=requester_user)

    resp = client.post(
        f"/api/v1/runs/{run.id}/approve",
        headers=reviewer_auth_headers,
        json={
            "comment": "Lowered credit to $15.",
            "edited_action": {
                "action_type": "issue_credit",
                "arguments": {"customer_id": "cust-102", "amount": 15.0},
            },
        },
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["state"] == "completed"
    assert body["execution"]["status"] == "succeeded"
    assert body["approval"]["decision"] == "edited_approved"
    assert body["approval"]["edited_action"]["arguments"] == {
        "customer_id": "CUST-102",
        "amount": 15.0,
    }
    assert body["final_action"]["arguments"] == {"customer_id": "CUST-102", "amount": 15.0}


def test_edit_and_approve_rejects_disallowed_action_or_over_limit_amount(
    client: TestClient,
    db_session: Session,
    requester_user: User,
    admin_auth_headers: dict[str, str],
) -> None:
    run = _create_awaiting_approval_run(db_session, requester=requester_user)

    bad_tool = client.post(
        f"/api/v1/runs/{run.id}/approve",
        headers=admin_auth_headers,
        json={"edited_action": {"action_type": "drop_database", "arguments": {}}},
    )
    assert bad_tool.status_code == 422
    assert bad_tool.json()["error"]["code"] == "ACTION_NOT_ALLOWED"

    over_cap = client.post(
        f"/api/v1/runs/{run.id}/approve",
        headers=admin_auth_headers,
        json={
            "edited_action": {
                "action_type": "issue_credit",
                "arguments": {"customer_id": "CUST-102", "amount": 1000.0},
            }
        },
    )
    assert over_cap.status_code == 422
    assert over_cap.json()["error"]["code"] == "ACTION_LIMIT_EXCEEDED"

    db_session.refresh(run)
    assert run.state == RunState.AWAITING_APPROVAL.value


def test_reviewer_can_reject_run(
    client: TestClient,
    db_session: Session,
    requester_user: User,
    reviewer_auth_headers: dict[str, str],
) -> None:
    run = _create_awaiting_approval_run(db_session, requester=requester_user)

    resp = client.post(
        f"/api/v1/runs/{run.id}/reject",
        headers=reviewer_auth_headers,
        json={"comment": "Order was already delivered on time."},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["state"] == "rejected"
    assert body["completed_at"] is not None
    assert body["approval"]["decision"] == "rejected"
    assert body["approval"]["comment"] == "Order was already delivered on time."


def test_requester_cannot_approve_or_reject_any_run(
    client: TestClient,
    db_session: Session,
    requester_user: User,
    requester_auth_headers: dict[str, str],
) -> None:
    run = _create_awaiting_approval_run(db_session, requester=requester_user)

    assert (
        client.post(
            f"/api/v1/runs/{run.id}/approve", headers=requester_auth_headers, json={}
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/runs/{run.id}/reject", headers=requester_auth_headers, json={}
        ).status_code
        == 403
    )


def test_reviewer_and_admin_cannot_approve_or_reject_own_run(
    client: TestClient,
    db_session: Session,
    reviewer_user: User,
    admin_user: User,
    reviewer_auth_headers: dict[str, str],
    admin_auth_headers: dict[str, str],
) -> None:
    reviewer_own_run = _create_awaiting_approval_run(db_session, requester=reviewer_user)
    admin_own_run = _create_awaiting_approval_run(db_session, requester=admin_user)

    rev_approve = client.post(
        f"/api/v1/runs/{reviewer_own_run.id}/approve",
        headers=reviewer_auth_headers,
        json={},
    )
    assert rev_approve.status_code == 403
    assert rev_approve.json()["error"]["code"] == "SELF_APPROVAL_FORBIDDEN"

    admin_reject = client.post(
        f"/api/v1/runs/{admin_own_run.id}/reject",
        headers=admin_auth_headers,
        json={"comment": "self reject"},
    )
    assert admin_reject.status_code == 403
    assert admin_reject.json()["error"]["code"] == "SELF_APPROVAL_FORBIDDEN"


def test_credit_above_threshold_requires_admin_approver(
    client: TestClient,
    db_session: Session,
    requester_user: User,
    reviewer_auth_headers: dict[str, str],
    admin_auth_headers: dict[str, str],
) -> None:
    run = _create_awaiting_approval_run(
        db_session,
        requester=requester_user,
        action_type="issue_credit",
        arguments={"customer_id": "CUST-102", "amount": 250.0},
        requires_admin=True,
    )

    reviewer_attempt = client.post(
        f"/api/v1/runs/{run.id}/approve",
        headers=reviewer_auth_headers,
        json={},
    )
    assert reviewer_attempt.status_code == 403
    assert reviewer_attempt.json()["error"]["code"] == "ADMIN_APPROVAL_REQUIRED"

    # Even if initial proposal was low, editing credit above $100 also requires admin.
    low_run = _create_awaiting_approval_run(db_session, requester=requester_user)
    reviewer_edit_up = client.post(
        f"/api/v1/runs/{low_run.id}/approve",
        headers=reviewer_auth_headers,
        json={
            "edited_action": {
                "action_type": "issue_credit",
                "arguments": {"customer_id": "CUST-102", "amount": 200.0},
            }
        },
    )
    assert reviewer_edit_up.status_code == 403
    assert reviewer_edit_up.json()["error"]["code"] == "ADMIN_APPROVAL_REQUIRED"

    admin_attempt = client.post(
        f"/api/v1/runs/{run.id}/approve",
        headers=admin_auth_headers,
        json={"comment": "Approved high-value credit."},
    )
    assert admin_attempt.status_code == 200
    assert admin_attempt.json()["state"] == "completed"
    assert admin_attempt.json()["execution"]["status"] == "succeeded"


def test_double_decision_invalid_state_unauth_and_not_found(
    client: TestClient,
    db_session: Session,
    requester_user: User,
    reviewer_auth_headers: dict[str, str],
    admin_auth_headers: dict[str, str],
) -> None:
    assert client.post(f"/api/v1/runs/{uuid.uuid4()}/approve", json={}).status_code == 401
    missing = client.post(
        f"/api/v1/runs/{uuid.uuid4()}/approve",
        headers=reviewer_auth_headers,
        json={},
    )
    assert missing.status_code == 404

    early_run = _create_awaiting_approval_run(
        db_session,
        requester=requester_user,
        state=RunState.RECEIVED,
    )
    wrong_state = client.post(
        f"/api/v1/runs/{early_run.id}/approve",
        headers=reviewer_auth_headers,
        json={},
    )
    assert wrong_state.status_code == 409
    assert wrong_state.json()["error"]["code"] == "INVALID_STATE_TRANSITION"

    run = _create_awaiting_approval_run(db_session, requester=requester_user)
    assert (
        client.post(
            f"/api/v1/runs/{run.id}/approve", headers=reviewer_auth_headers, json={}
        ).status_code
        == 200
    )
    second_decision = client.post(
        f"/api/v1/runs/{run.id}/reject",
        headers=admin_auth_headers,
        json={"comment": "Too late"},
    )
    assert second_decision.status_code == 409
    assert second_decision.json()["error"]["code"] == "ALREADY_DECIDED"
