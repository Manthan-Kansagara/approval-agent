from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


class LLMUnavailableError(Exception):
    """Raised when the LLM call fails, times out, or returns invalid output."""


@dataclass(frozen=True)
class Message:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class LLMResult:
    content: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: float = 0.0
    parsed: BaseModel | None = None


class LLMClient(Protocol):
    """Abstract interface for LLM text and structured JSON generation."""

    def generate(
        self,
        *,
        system: str,
        messages: list[Message],
        response_schema: type[BaseModel] | None = None,
        timeout_s: float = 30,
    ) -> LLMResult: ...


@lru_cache
def load_prompt(filename: str) -> str:
    """Load a versioned prompt template from app/llm/prompts/."""
    path = (PROMPTS_DIR / filename).resolve()
    if path.parent != PROMPTS_DIR.resolve() or not path.is_file():
        raise FileNotFoundError(f"Prompt file not found: {filename}")
    return path.read_text(encoding="utf-8").strip()


def sanitize_untrusted_text(raw_text: str, *, tag_name: str = "untrusted_request") -> str:
    """Neutralize closing delimiter tags inside untrusted text before wrapping it."""
    escaped_close = f"</{tag_name}>"
    return raw_text.replace(escaped_close, f"&lt;/{tag_name}&gt;")
