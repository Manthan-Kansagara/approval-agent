import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CreateRunRequest(BaseModel):
    input_text: str = Field(min_length=5, max_length=4000)

    @field_validator("input_text")
    @classmethod
    def clean_input_text(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 5:
            raise ValueError("input_text must be at least 5 non-whitespace characters.")
        return cleaned


class ToolCallResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    tool_name: str
    input: dict[str, Any]
    output: dict[str, Any] | None
    status: str
    error_message: str | None
    duration_ms: int | None
    attempt: int
    created_at: datetime


class ApprovalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    reviewer_id: uuid.UUID
    decision: str
    comment: str | None
    edited_action: dict[str, Any] | None
    decided_at: datetime


class ExecutionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    action_type: str
    payload: dict[str, Any]
    execution_key: str
    status: str
    result: dict[str, Any] | None
    executed_at: datetime


class RunSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    requester_id: uuid.UUID
    input_text: str
    state: str
    classification: dict[str, Any] | None
    proposed_action: dict[str, Any] | None
    final_action: dict[str, Any] | None
    idempotency_key: str
    failure_reason: str | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class RunDetailResponse(RunSummaryResponse):
    gathered_context: dict[str, Any] | None = None
    tool_calls: list[ToolCallResponse] = Field(default_factory=list)
    approval: ApprovalResponse | None = None
    execution: ExecutionResponse | None = None
