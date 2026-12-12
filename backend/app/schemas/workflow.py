import math
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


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
