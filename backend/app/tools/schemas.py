import math
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ToolCategory(StrEnum):
    READ_ONLY = "read_only"
    SIDE_EFFECT = "side_effect"


class ReadOnlyToolName(StrEnum):
    LOOKUP_CUSTOMER = "lookup_customer"
    SEARCH_KNOWLEDGE_BASE = "search_knowledge_base"
    CHECK_ORDER_STATUS = "check_order_status"


class ActionToolName(StrEnum):
    SEND_REPLY_DRAFT = "send_reply_draft"
    CREATE_TICKET = "create_ticket"
    ISSUE_CREDIT = "issue_credit"


def _strip_non_empty(value: str, field_label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_label} cannot be blank.")
    return cleaned


class LookupCustomerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: str = Field(min_length=2, max_length=64)

    @field_validator("customer_id")
    @classmethod
    def clean_customer_id(cls, value: str) -> str:
        return _strip_non_empty(value, "customer_id").upper()


class SearchKnowledgeBaseInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=2, max_length=200)

    @field_validator("query")
    @classmethod
    def clean_query(cls, value: str) -> str:
        return _strip_non_empty(value, "query")


class CheckOrderStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str = Field(min_length=2, max_length=64)

    @field_validator("order_id")
    @classmethod
    def clean_order_id(cls, value: str) -> str:
        return _strip_non_empty(value, "order_id").upper()


class SendReplyDraftInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=2000)

    @field_validator("request_id")
    @classmethod
    def clean_request_id(cls, value: str) -> str:
        return _strip_non_empty(value, "request_id")

    @field_validator("text")
    @classmethod
    def clean_text(cls, value: str) -> str:
        return _strip_non_empty(value, "text")


class CreateTicketInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=3, max_length=200)
    priority: Literal["low", "medium", "high", "urgent"]

    @field_validator("summary")
    @classmethod
    def clean_summary(cls, value: str) -> str:
        return _strip_non_empty(value, "summary")


class IssueCreditInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: str = Field(min_length=2, max_length=64)
    amount: float = Field(gt=0)

    @field_validator("customer_id")
    @classmethod
    def clean_customer_id(cls, value: str) -> str:
        return _strip_non_empty(value, "customer_id").upper()

    @field_validator("amount")
    @classmethod
    def validate_finite_amount(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("amount must be a finite number.")
        return round(value, 2)


class ToolExecutionResult(BaseModel):
    tool_name: str
    status: Literal["success", "error", "denied"]
    output: dict[str, Any] | None = None
    error_message: str | None = None
    duration_ms: int = 0
    attempt: int = 1


class ValidatedAction(BaseModel):
    action_type: ActionToolName
    arguments: dict[str, Any]
    requires_admin_approval: bool = False
