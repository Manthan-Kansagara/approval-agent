from dataclasses import dataclass
from typing import Any

from app.llm.base import (
    LLMClient,
    LLMUnavailableError,
    Message,
    load_prompt,
    sanitize_untrusted_text,
)
from app.schemas.workflow import ClassificationOutput, GatheringPlanOutput
from app.tools.registry import ToolRegistry


class GatheringFailedError(Exception):
    """Raised when the LLM gathering planner fails so a run can enter manual review."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class RecordedToolCall:
    tool_name: str
    input: dict[str, Any]
    output: dict[str, Any] | None
    status: str
    error_message: str | None
    duration_ms: int
    attempt: int = 1


class GatheringToolError(Exception):
    """Raised when a read-only tool exhausts retries so the run transitions to failed."""

    def __init__(self, *, reason: str, tool_calls: list[RecordedToolCall]) -> None:
        self.reason = reason
        self.tool_calls = tool_calls
        super().__init__(reason)


@dataclass(frozen=True)
class GatheringStepResult:
    gathered_context: dict[str, Any]
    tool_calls: list[RecordedToolCall]
    model: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: float


def build_gathering_user_message(
    input_text: str,
    classification: ClassificationOutput,
) -> str:
    """Wrap raw request and classification JSON in delimited prompt sections."""
    safe_request = sanitize_untrusted_text(input_text.strip(), tag_name="untrusted_request")
    classification_json = classification.model_dump_json()
    return (
        f"<untrusted_request>\n{safe_request}\n</untrusted_request>\n\n"
        f"<classification>\n{classification_json}\n</classification>"
    )


def gather_context(
    input_text: str,
    classification: ClassificationOutput,
    *,
    llm_client: LLMClient,
    registry: ToolRegistry,
    max_tool_calls: int = 4,
    timeout_s: float = 30.0,
) -> GatheringStepResult:
    """Ask the LLM which read-only tools to run, enforce limits, and record every outcome."""
    system_prompt = load_prompt("gather.md")
    user_message = build_gathering_user_message(input_text, classification)

    try:
        llm_result = llm_client.generate(
            system=system_prompt,
            messages=[Message(role="user", content=user_message)],
            response_schema=GatheringPlanOutput,
            timeout_s=timeout_s,
        )
    except LLMUnavailableError as exc:
        raise GatheringFailedError("Gathering unavailable; manual review required.") from exc

    if not isinstance(llm_result.parsed, GatheringPlanOutput):
        raise GatheringFailedError("Gathering plan returned an invalid structured payload.")

    plan = llm_result.parsed
    recorded_calls: list[RecordedToolCall] = []
    evidence: list[dict[str, Any]] = []
    denied_calls: list[dict[str, Any]] = []
    truncated = len(plan.tool_calls) > max_tool_calls

    for idx, planned in enumerate(plan.tool_calls):
        if idx >= max_tool_calls:
            denied_msg = f"Tool call limit exceeded (max {max_tool_calls} per run)."
            recorded_calls.append(
                RecordedToolCall(
                    tool_name=planned.tool_name,
                    input=planned.arguments,
                    output=None,
                    status="denied",
                    error_message=denied_msg,
                    duration_ms=0,
                )
            )
            denied_calls.append({"tool_name": planned.tool_name, "reason": denied_msg})
            continue

        exec_result = registry.execute_read_only(planned.tool_name, planned.arguments)
        recorded_calls.append(
            RecordedToolCall(
                tool_name=exec_result.tool_name,
                input=planned.arguments,
                output=exec_result.output,
                status=exec_result.status,
                error_message=exec_result.error_message,
                duration_ms=exec_result.duration_ms,
                attempt=exec_result.attempt,
            )
        )
        if exec_result.status == "error":
            reason = exec_result.error_message or f"Tool '{exec_result.tool_name}' failed."
            raise GatheringToolError(reason=reason, tool_calls=recorded_calls)
        if exec_result.status == "success" and exec_result.output is not None:
            evidence.append(
                {
                    "tool_name": exec_result.tool_name,
                    "input": planned.arguments,
                    "output": exec_result.output,
                }
            )
        elif exec_result.status == "denied":
            denied_calls.append(
                {
                    "tool_name": exec_result.tool_name,
                    "reason": exec_result.error_message or "Tool call denied.",
                }
            )

    gathered_context: dict[str, Any] = {
        "reasoning": plan.reasoning,
        "evidence": evidence,
        "denied_calls": denied_calls,
        "truncated": truncated,
    }

    return GatheringStepResult(
        gathered_context=gathered_context,
        tool_calls=recorded_calls,
        model=llm_result.model,
        input_tokens=llm_result.input_tokens,
        output_tokens=llm_result.output_tokens,
        latency_ms=llm_result.latency_ms,
    )
