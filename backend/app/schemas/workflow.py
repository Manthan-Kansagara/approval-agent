import math
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.tools.schemas import ActionToolName


class RequestCategory(StrEnum):
    BILLING = "billing"
    ORDER_ISSUE = "order_issue"
    ACCOUNT_ACCESS = "account_access"
    TECHNICAL_SUPPORT = "technical_support"
    GENERAL_INQUIRY = "general_inquiry"


class RequestUrgency(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class ClassificationOutput(BaseModel):
    """Structured classification produced by the LLM triage step."""

    model_config = ConfigDict(extra="forbid")

    category: RequestCategory
    urgency: RequestUrgency
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str = Field(min_length=3, max_length=300)

    @field_validator("confidence")
    @classmethod
    def validate_finite_confidence(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("confidence must be a finite float.")
        return round(value, 4)

    @field_validator("rationale")
    @classmethod
    def clean_rationale(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("rationale must be at least 3 characters.")
        return cleaned


class PlannedToolCall(BaseModel):
    """Single read-only tool call requested by the gathering planner."""

    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)


class GatheringPlanOutput(BaseModel):
    """Structured gathering plan produced by the LLM."""

    model_config = ConfigDict(extra="forbid")

    tool_calls: list[PlannedToolCall] = Field(default_factory=list)
    reasoning: str = Field(min_length=3, max_length=300)

    @field_validator("reasoning")
    @classmethod
    def clean_reasoning(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("reasoning must be at least 3 characters.")
        return cleaned


class RawProposedActionOutput(BaseModel):
    """Unvalidated action proposal emitted by the LLM before allowlist/policy checks."""

    model_config = ConfigDict(extra="forbid")

    action_type: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)
    rationale: str = Field(min_length=3, max_length=500)
    evidence_used: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("rationale")
    @classmethod
    def clean_rationale(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("rationale must be at least 3 characters.")
        return cleaned

    @field_validator("evidence_used")
    @classmethod
    def clean_evidence_used(cls, items: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in items:
            stripped = item.strip()
            if stripped:
                cleaned.append(stripped[:120])
        return cleaned


class ValidatedProposedAction(BaseModel):
    """Policy-checked action proposal stored on a run awaiting human approval."""

    model_config = ConfigDict(extra="forbid")

    action_type: ActionToolName
    arguments: dict[str, Any]
    rationale: str
    evidence_used: list[str]
    requires_admin_approval: bool = False
