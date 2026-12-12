import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.tools.mock_data import MOCK_CUSTOMERS, MOCK_KB_ARTICLES, MOCK_ORDERS
from app.tools.schemas import (
    ActionToolName,
    CheckOrderStatusInput,
    CreateTicketInput,
    IssueCreditInput,
    LookupCustomerInput,
    ReadOnlyToolName,
    SearchKnowledgeBaseInput,
    SendReplyDraftInput,
    ToolCategory,
    ToolExecutionResult,
    ValidatedAction,
)


class TransientToolError(Exception):
    """Raised when a tool experiences a temporary failure eligible for retry."""


class ActionDeniedError(AppError):
    """Raised when a proposed or edited action violates the allowlist or policy limits."""

    def __init__(self, *, code: str, message: str, details: Any = None) -> None:
        super().__init__(
            status_code=422,
            code=code,
            message=message,
            details=details,
        )


@dataclass(frozen=True)
class ToolSpec:
    name: str
    category: ToolCategory
    description: str
    input_model: type[BaseModel]
    handler: Callable[[Any], dict[str, Any]]


def _lookup_customer(args: LookupCustomerInput) -> dict[str, Any]:
    customer = MOCK_CUSTOMERS.get(args.customer_id)
    if customer is None:
        return {
            "found": False,
            "customer_id": args.customer_id,
            "mock": True,
        }
    return {"found": True, **customer}


def _search_knowledge_base(args: SearchKnowledgeBaseInput) -> dict[str, Any]:
    terms = [term.lower() for term in args.query.split() if len(term) >= 2]
    matches: list[dict[str, Any]] = []
    for article in MOCK_KB_ARTICLES:
        haystack = " ".join(
            [article["title"], article["summary"], " ".join(article["tags"])]
        ).lower()
        score = sum(1 for term in terms if term in haystack)
        if score > 0:
            matches.append(
                {
                    "article_id": article["article_id"],
                    "title": article["title"],
                    "summary": article["summary"],
                    "score": score,
                }
            )
    matches.sort(key=lambda item: int(item["score"]), reverse=True)
    return {
        "query": args.query,
        "matches": matches[:3],
        "mock": True,
    }


def _check_order_status(args: CheckOrderStatusInput) -> dict[str, Any]:
    order = MOCK_ORDERS.get(args.order_id)
    if order is None:
        return {
            "found": False,
            "order_id": args.order_id,
            "mock": True,
        }
    return {"found": True, **order}


def _send_reply_draft(args: SendReplyDraftInput) -> dict[str, Any]:
    return {
        "executed": True,
        "mock": True,
        "action": ActionToolName.SEND_REPLY_DRAFT.value,
        "request_id": args.request_id,
        "character_count": len(args.text),
        "delivery_status": "queued_mock_reply",
    }


def _create_ticket(args: CreateTicketInput) -> dict[str, Any]:
    ticket_num = abs(hash(args.summary)) % 9000 + 1000
    return {
        "executed": True,
        "mock": True,
        "action": ActionToolName.CREATE_TICKET.value,
        "ticket_id": f"TCK-{ticket_num}",
        "summary": args.summary,
        "priority": args.priority,
    }


def _issue_credit(args: IssueCreditInput) -> dict[str, Any]:
    return {
        "executed": True,
        "mock": True,
        "action": ActionToolName.ISSUE_CREDIT.value,
        "customer_id": args.customer_id,
        "amount_usd": args.amount,
        "ledger_status": "mock_credit_applied",
    }


def _format_validation_error(exc: ValidationError) -> str:
    first = exc.errors()[0]
    loc = ".".join(str(part) for part in first.get("loc", ())) or "arguments"
    msg = str(first.get("msg", "Invalid arguments"))
    return f"Invalid argument '{loc}': {msg}"


class ToolRegistry:
    """Explicit allowlist of read-only tools and approval-gated mock side-effect actions."""

    def __init__(
        self,
        *,
        credit_approval_admin_threshold: float = 100.0,
        max_credit_amount: float = 500.0,
        max_retries: int = 2,
        sleep_fn: Callable[[float], None] = time.sleep,
        read_only_overrides: dict[str, ToolSpec] | None = None,
        action_overrides: dict[str, ToolSpec] | None = None,
    ) -> None:
        self._credit_approval_admin_threshold = credit_approval_admin_threshold
        self._max_credit_amount = max_credit_amount
        self._max_retries = max_retries
        self._sleep = sleep_fn

        self._read_only: dict[str, ToolSpec] = {
            ReadOnlyToolName.LOOKUP_CUSTOMER.value: ToolSpec(
                name=ReadOnlyToolName.LOOKUP_CUSTOMER.value,
                category=ToolCategory.READ_ONLY,
                description="Look up fake customer profile and tier by customer_id.",
                input_model=LookupCustomerInput,
                handler=_lookup_customer,
            ),
            ReadOnlyToolName.SEARCH_KNOWLEDGE_BASE.value: ToolSpec(
                name=ReadOnlyToolName.SEARCH_KNOWLEDGE_BASE.value,
                category=ToolCategory.READ_ONLY,
                description="Search seeded support policy articles by query keywords.",
                input_model=SearchKnowledgeBaseInput,
                handler=_search_knowledge_base,
            ),
            ReadOnlyToolName.CHECK_ORDER_STATUS.value: ToolSpec(
                name=ReadOnlyToolName.CHECK_ORDER_STATUS.value,
                category=ToolCategory.READ_ONLY,
                description="Check fake order status, total, and carrier note by order_id.",
                input_model=CheckOrderStatusInput,
                handler=_check_order_status,
            ),
        }
        if read_only_overrides:
            self._read_only.update(read_only_overrides)

        self._actions: dict[str, ToolSpec] = {
            ActionToolName.SEND_REPLY_DRAFT.value: ToolSpec(
                name=ActionToolName.SEND_REPLY_DRAFT.value,
                category=ToolCategory.SIDE_EFFECT,
                description="Send a mocked customer reply draft for a request.",
                input_model=SendReplyDraftInput,
                handler=_send_reply_draft,
            ),
            ActionToolName.CREATE_TICKET.value: ToolSpec(
                name=ActionToolName.CREATE_TICKET.value,
                category=ToolCategory.SIDE_EFFECT,
                description="Create a mocked internal support ticket with priority.",
                input_model=CreateTicketInput,
                handler=_create_ticket,
            ),
            ActionToolName.ISSUE_CREDIT.value: ToolSpec(
                name=ActionToolName.ISSUE_CREDIT.value,
                category=ToolCategory.SIDE_EFFECT,
                description="Issue a mocked customer credit up to the configured policy limit.",
                input_model=IssueCreditInput,
                handler=_issue_credit,
            ),
        }
        if action_overrides:
            self._actions.update(action_overrides)

    @property
    def credit_approval_admin_threshold(self) -> float:
        return self._credit_approval_admin_threshold

    @property
    def max_credit_amount(self) -> float:
        return self._max_credit_amount

    def list_read_only_specs(self) -> list[ToolSpec]:
        return list(self._read_only.values())

    def list_action_specs(self) -> list[ToolSpec]:
        return list(self._actions.values())

    def _run_with_retries(
        self,
        *,
        tool_name: str,
        handler: Callable[[Any], dict[str, Any]],
        model_input: Any,
        failure_prefix: str,
    ) -> ToolExecutionResult:
        start = time.perf_counter()
        for attempt_idx in range(self._max_retries + 1):
            attempt = attempt_idx + 1
            try:
                output = handler(model_input)
                duration_ms = max(0, int((time.perf_counter() - start) * 1000))
                return ToolExecutionResult(
                    tool_name=tool_name,
                    status="success",
                    output=output,
                    duration_ms=duration_ms,
                    attempt=attempt,
                )
            except TransientToolError as exc:
                if attempt_idx < self._max_retries:
                    self._sleep(0.25 * (2**attempt_idx))
                    continue
                duration_ms = max(0, int((time.perf_counter() - start) * 1000))
                return ToolExecutionResult(
                    tool_name=tool_name,
                    status="error",
                    error_message=str(exc) or f"{failure_prefix} (transient error).",
                    duration_ms=duration_ms,
                    attempt=attempt,
                )
            except Exception as exc:
                duration_ms = max(0, int((time.perf_counter() - start) * 1000))
                return ToolExecutionResult(
                    tool_name=tool_name,
                    status="error",
                    error_message=f"{failure_prefix} ({type(exc).__name__}).",
                    duration_ms=duration_ms,
                    attempt=attempt,
                )

        duration_ms = max(0, int((time.perf_counter() - start) * 1000))
        return ToolExecutionResult(
            tool_name=tool_name,
            status="error",
            error_message=f"{failure_prefix}.",
            duration_ms=duration_ms,
            attempt=self._max_retries + 1,
        )

    def execute_read_only(self, tool_name: str, raw_args: dict[str, Any]) -> ToolExecutionResult:
        """Validate and run an allowlisted read-only tool; deny unknown or side-effect tools."""
        if tool_name in self._actions:
            return ToolExecutionResult(
                tool_name=tool_name,
                status="denied",
                error_message=(
                    f"Tool '{tool_name}' requires human approval and cannot run in read-only mode."
                ),
            )

        spec = self._read_only.get(tool_name)
        if spec is None:
            return ToolExecutionResult(
                tool_name=tool_name,
                status="denied",
                error_message=f"Tool '{tool_name}' is not in the read-only allowlist.",
            )

        if not isinstance(raw_args, dict):
            return ToolExecutionResult(
                tool_name=tool_name,
                status="denied",
                error_message="Tool arguments must be a JSON object.",
            )

        try:
            validated = spec.input_model.model_validate(raw_args)
        except ValidationError as exc:
            return ToolExecutionResult(
                tool_name=tool_name,
                status="denied",
                error_message=_format_validation_error(exc),
            )

        return self._run_with_retries(
            tool_name=spec.name,
            handler=spec.handler,
            model_input=validated,
            failure_prefix="Tool execution failed",
        )

    def validate_action(self, action_type: str, raw_args: dict[str, Any]) -> ValidatedAction:
        """Validate a proposed or edited side-effect action against allowlist and policy limits."""
        spec = self._actions.get(action_type)
        if spec is None:
            raise ActionDeniedError(
                code="ACTION_NOT_ALLOWED",
                message=f"Action '{action_type}' is not in the allowed actions list.",
                details={"action_type": action_type},
            )

        if not isinstance(raw_args, dict):
            raise ActionDeniedError(
                code="INVALID_ACTION_ARGUMENTS",
                message="Action arguments must be a JSON object.",
                details={"action_type": action_type},
            )

        try:
            validated = spec.input_model.model_validate(raw_args)
        except ValidationError as exc:
            raise ActionDeniedError(
                code="INVALID_ACTION_ARGUMENTS",
                message=_format_validation_error(exc),
                details={"action_type": action_type},
            ) from exc

        requires_admin = False
        if isinstance(validated, IssueCreditInput):
            if validated.amount > self._max_credit_amount:
                raise ActionDeniedError(
                    code="ACTION_LIMIT_EXCEEDED",
                    message=(
                        f"Requested credit {validated.amount:.2f} exceeds maximum allowed limit "
                        f"of {self._max_credit_amount:.2f}."
                    ),
                    details={
                        "action_type": action_type,
                        "amount": validated.amount,
                        "max_credit_amount": self._max_credit_amount,
                    },
                )
            requires_admin = validated.amount > self._credit_approval_admin_threshold

        return ValidatedAction(
            action_type=ActionToolName(spec.name),
            arguments=validated.model_dump(),
            requires_admin_approval=requires_admin,
        )

    def execute_approved_action(
        self,
        action_type: str,
        raw_args: dict[str, Any],
    ) -> ToolExecutionResult:
        """Execute an already-approved side-effect action after re-validating schema and limits."""
        validated_action = self.validate_action(action_type, raw_args)
        spec = self._actions[validated_action.action_type.value]
        model_input = spec.input_model.model_validate(validated_action.arguments)

        return self._run_with_retries(
            tool_name=spec.name,
            handler=spec.handler,
            model_input=model_input,
            failure_prefix="Action execution failed",
        )


def build_default_registry(settings: Settings | None = None) -> ToolRegistry:
    """Create a ToolRegistry configured from application settings."""
    app_settings = settings or get_settings()
    return ToolRegistry(
        credit_approval_admin_threshold=app_settings.credit_approval_admin_threshold,
        max_credit_amount=app_settings.max_credit_amount,
    )
