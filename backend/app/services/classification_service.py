from dataclasses import dataclass

from app.llm.base import (
    LLMClient,
    LLMUnavailableError,
    Message,
    load_prompt,
    sanitize_untrusted_text,
)
from app.schemas.workflow import ClassificationOutput


class ClassificationFailedError(Exception):
    """Raised when the classification step fails safely so a run can enter manual review."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class ClassificationStepResult:
    classification: ClassificationOutput
    model: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: float


def build_classification_user_message(input_text: str) -> str:
    """Wrap raw requester input in explicit untrusted delimiters."""
    safe_body = sanitize_untrusted_text(input_text.strip(), tag_name="untrusted_request")
    return f"<untrusted_request>\n{safe_body}\n</untrusted_request>"


def classify_request(
    input_text: str,
    *,
    llm_client: LLMClient,
    timeout_s: float = 30.0,
) -> ClassificationStepResult:
    """Classify an incoming request into category, urgency, and confidence."""
    system_prompt = load_prompt("classify.md")
    user_message = build_classification_user_message(input_text)

    try:
        result = llm_client.generate(
            system=system_prompt,
            messages=[Message(role="user", content=user_message)],
            response_schema=ClassificationOutput,
            timeout_s=timeout_s,
        )
    except LLMUnavailableError as exc:
        raise ClassificationFailedError(
            "Classification unavailable; manual review required."
        ) from exc

    if not isinstance(result.parsed, ClassificationOutput):
        raise ClassificationFailedError("Classification returned an invalid structured payload.")

    return ClassificationStepResult(
        classification=result.parsed,
        model=result.model,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        latency_ms=result.latency_ms,
    )
