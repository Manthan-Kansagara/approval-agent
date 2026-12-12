import pytest

from app.tools.registry import ActionDeniedError, ToolRegistry, build_default_registry
from app.tools.schemas import ActionToolName, ReadOnlyToolName


def test_read_only_tools_return_mock_data() -> None:
    registry = build_default_registry()

    customer_res = registry.execute_read_only(
        ReadOnlyToolName.LOOKUP_CUSTOMER.value,
        {"customer_id": "cust-101"},
    )
    assert customer_res.status == "success"
    assert customer_res.output is not None
    assert customer_res.output["found"] is True
    assert customer_res.output["name"] == "Maya Lin"
    assert customer_res.output["mock"] is True

    missing_res = registry.execute_read_only(
        ReadOnlyToolName.LOOKUP_CUSTOMER.value,
        {"customer_id": "CUST-999"},
    )
    assert missing_res.status == "success"
    assert missing_res.output is not None
    assert missing_res.output["found"] is False

    kb_res = registry.execute_read_only(
        ReadOnlyToolName.SEARCH_KNOWLEDGE_BASE.value,
        {"query": "delayed shipping credit"},
    )
    assert kb_res.status == "success"
    assert kb_res.output is not None
    assert len(kb_res.output["matches"]) >= 1
    assert kb_res.output["matches"][0]["article_id"] == "KB-01"
    assert kb_res.output["mock"] is True

    order_res = registry.execute_read_only(
        ReadOnlyToolName.CHECK_ORDER_STATUS.value,
        {"order_id": "ORD-5002"},
    )
    assert order_res.status == "success"
    assert order_res.output is not None
    assert order_res.output["found"] is True
    assert order_res.output["status"] == "delayed"
    assert order_res.output["mock"] is True


def test_unknown_tool_is_denied_and_never_executed() -> None:
    registry = build_default_registry()

    result = registry.execute_read_only("drop_database", {"target": "users"})

    assert result.status == "denied"
    assert result.output is None
    assert result.error_message is not None
    assert "not in the read-only allowlist" in result.error_message


def test_side_effect_action_cannot_run_in_read_only_mode() -> None:
    registry = build_default_registry()

    for action in ActionToolName:
        result = registry.execute_read_only(action.value, {"customer_id": "CUST-101", "amount": 5})
        assert result.status == "denied"
        assert result.output is None
        assert result.error_message is not None
        assert "requires human approval" in result.error_message


def test_invalid_read_only_arguments_are_denied() -> None:
    registry = build_default_registry()

    blank_res = registry.execute_read_only(
        ReadOnlyToolName.LOOKUP_CUSTOMER.value,
        {"customer_id": "   "},
    )
    assert blank_res.status == "denied"

    extra_field_res = registry.execute_read_only(
        ReadOnlyToolName.CHECK_ORDER_STATUS.value,
        {"order_id": "ORD-5001", "bypass": True},
    )
    assert extra_field_res.status == "denied"


def test_validate_action_enforces_allowlist_schemas_and_credit_limits() -> None:
    registry = ToolRegistry(credit_approval_admin_threshold=100.0, max_credit_amount=500.0)

    low_credit = registry.validate_action(
        ActionToolName.ISSUE_CREDIT.value,
        {"customer_id": "cust-101", "amount": 25.5},
    )
    assert low_credit.action_type == ActionToolName.ISSUE_CREDIT
    assert low_credit.arguments == {"customer_id": "CUST-101", "amount": 25.5}
    assert low_credit.requires_admin_approval is False

    high_credit = registry.validate_action(
        ActionToolName.ISSUE_CREDIT.value,
        {"customer_id": "cust-101", "amount": 150.0},
    )
    assert high_credit.requires_admin_approval is True

    with pytest.raises(ActionDeniedError) as over_cap:
        registry.validate_action(
            ActionToolName.ISSUE_CREDIT.value,
            {"customer_id": "CUST-101", "amount": 10000.0},
        )
    assert over_cap.value.status_code == 422
    assert over_cap.value.code == "ACTION_LIMIT_EXCEEDED"

    with pytest.raises(ActionDeniedError) as negative_amount:
        registry.validate_action(
            ActionToolName.ISSUE_CREDIT.value,
            {"customer_id": "CUST-101", "amount": -10},
        )
    assert negative_amount.value.code == "INVALID_ACTION_ARGUMENTS"

    with pytest.raises(ActionDeniedError) as unknown_action:
        registry.validate_action("delete_all_users", {})
    assert unknown_action.value.code == "ACTION_NOT_ALLOWED"

    with pytest.raises(ActionDeniedError) as bad_priority:
        registry.validate_action(
            ActionToolName.CREATE_TICKET.value,
            {"summary": "Broken widget", "priority": "critical"},
        )
    assert bad_priority.value.code == "INVALID_ACTION_ARGUMENTS"


def test_execute_approved_action_runs_mock_side_effect_cleanly() -> None:
    registry = build_default_registry()

    reply_res = registry.execute_approved_action(
        ActionToolName.SEND_REPLY_DRAFT.value,
        {"request_id": "req-1", "text": "Your refund is on the way."},
    )
    assert reply_res.status == "success"
    assert reply_res.output is not None
    assert reply_res.output["mock"] is True
    assert reply_res.output["executed"] is True

    ticket_res = registry.execute_approved_action(
        ActionToolName.CREATE_TICKET.value,
        {"summary": "Investigate weather delay", "priority": "high"},
    )
    assert ticket_res.status == "success"
    assert ticket_res.output is not None
    assert ticket_res.output["mock"] is True
    assert str(ticket_res.output["ticket_id"]).startswith("TCK-")

    credit_res = registry.execute_approved_action(
        ActionToolName.ISSUE_CREDIT.value,
        {"customer_id": "CUST-101", "amount": 25.0},
    )
    assert credit_res.status == "success"
    assert credit_res.output is not None
    assert credit_res.output["mock"] is True
    assert credit_res.output["amount_usd"] == 25.0
