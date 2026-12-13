import time

from pydantic import BaseModel

from app.core.observability import TracingRecorder
from app.llm.base import LLMClient, LLMResult, LLMUnavailableError, Message


class TracedLLMClient:
    """LLMClient wrapper emitting sanitized latency and token telemetry."""

    def __init__(
        self,
        inner: LLMClient,
        *,
        tracer: TracingRecorder,
        fallback_model_name: str = "unknown",
    ) -> None:
        self._inner = inner
        self._tracer = tracer
        self._fallback_model_name = fallback_model_name

    def generate(
        self,
        *,
        system: str,
        messages: list[Message],
        response_schema: type[BaseModel] | None = None,
        timeout_s: float = 30,
    ) -> LLMResult:
        start = time.perf_counter()
        schema_name = response_schema.__name__ if response_schema is not None else "text"
        try:
            result = self._inner.generate(
                system=system,
                messages=messages,
                response_schema=response_schema,
                timeout_s=timeout_s,
            )
        except LLMUnavailableError:
            elapsed_ms = (time.perf_counter() - start) * 1000
            self._tracer.record_generation(
                name=f"llm:{schema_name}",
                model=self._fallback_model_name,
                input_tokens=None,
                output_tokens=None,
                latency_ms=elapsed_ms,
                success=False,
                metadata={"schema": schema_name},
            )
            raise

        self._tracer.record_generation(
            name=f"llm:{schema_name}",
            model=result.model,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            latency_ms=result.latency_ms,
            success=True,
            metadata={"schema": schema_name},
        )
        return result
