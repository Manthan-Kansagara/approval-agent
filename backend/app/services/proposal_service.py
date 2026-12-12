import json
from dataclasses import dataclass
from typing import Any

from app.llm.base import (
    LLMClient,
    LLMUnavailableError,
    Message,
    load_prompt,
    sanitize_untrusted_text,
)
from app.schemas.workflow import (
    ClassificationOutput,
    RawProposedActionOutput,
    ValidatedProposedAction,
)
from app.tools.registry import ActionDeniedError, ToolRegistry


class ProposalFailedError(Exception):
    """Raised when proposal generation or policy validation fails safely."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class ProposalStepResult:
    proposed_action: ValidatedProposedAction
    model: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: float


def build_proposal_user_message(
    input_text: str,
    classification: ClassificationOutput,
    gathered_context: dict[str, Any],
) -> str:
    """Wrap request text, classification, and tool evidence in clearly delimited sections."""
    safe_request = sanitize_untrusted_text(input_text.strip(), tag_name="untrusted_request")
    evidence_json = json.dumps(gathered_context, ensure_ascii=True, default=str)
    safe_evidence = sanitize_untrusted_text(evidence_json, tag_name="untrusted_tool_evidence")
    return (
        f"<untrusted_request>\n{safe_request}\n</untrusted_request>\n\n"
        f"<classification>\n{classification.model_dump_json()}\n</classification>\n\n"
        f"<untrusted_tool_evidence>\n{safe_evidence}\n</untrusted_tool_evidence>"
    )


def propose_action(
    input_text: str,
    classification: ClassificationOutput,
    gathered_context: dict[str, Any],
    *,
    llm_client: LLMClient,
    registry: ToolRegistry,
    timeout_s: float = 30.0,
) -> ProposalStepResult:
    """Generate a proposed action and validate it against the allowlist and policy limits."""
    system_prompt = load_prompt("propose.md")
    user_message = build_proposal_user_message(input_text, classification, gathered_context)

    try:
        llm_result = llm_client.generate(
            system=system_prompt,
            messages=[Message(role="user", content=user_message)],
            response_schema=RawProposedActionOutput,
            timeout_s=timeout_s,
        )
    except LLMUnavailableError as exc:
        raise ProposalFailedError(
            "Proposal generation unavailable; manual review required."
        ) from exc

    if not isinstance(llm_result.parsed, RawProposedActionOutput):
        raise ProposalFailedError("Proposal returned an invalid structured payload.")

    raw = llm_result.parsed
    try:
        validated = registry.validate_action(raw.action_type, raw.arguments)
    except ActionDeniedError as exc:
        raise ProposalFailedError(f"Proposed action rejected by policy: {exc.message}") from exc

    proposal = ValidatedProposedAction(
        action_type=validated.action_type,
        arguments=validated.arguments,
        rationale=raw.rationale,
        evidence_used=raw.evidence_used,
        requires_admin_approval=validated.requires_admin_approval,
    )

    return ProposalStepResult(
        proposed_action=proposal,
        model=llm_result.model,
        input_tokens=llm_result.input_tokens,
        output_tokens=llm_result.output_tokens,
        latency_ms=llm_result.latency_ms,
    )
