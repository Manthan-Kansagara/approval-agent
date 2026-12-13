from contextlib import contextmanager
from typing import Any

import pytest
from mcp.types import CallToolResult, TextContent

from app.core.config import Settings, validate_startup_settings
from app.core.observability import LangfuseRecorder
from app.llm.base import LLMUnavailableError, Message
from app.llm.traced import TracedLLMClient
from app.mcp.bridge import MCPBridgeClient, build_phase2_registry, decode_call_tool_result
from app.schemas.workflow import ClassificationOutput
from tests.conftest import FakeLLMClient


class _FakeLangfuseClient:
    def __init__(self) -> None:
        self.observations: list[dict[str, Any]] = []

    @contextmanager
    def start_as_current_observation(self, **kwargs: Any):  # type: ignore[no-untyped-def]
        self.observations.append(kwargs)
        yield None


def test_decode_call_tool_result_handles_structured_and_text_json() -> None:
    structured = CallToolResult(
        content=[],
        structuredContent={"ok": True, "abstained": False, "citations": [{"index": 1}]},
    )
    assert decode_call_tool_result(structured)["abstained"] is False

    text_only = CallToolResult(
        content=[TextContent(type="text", text='{"ok": true, "answer": "Refund up to $50"}')],
    )
    assert decode_call_tool_result(text_only)["answer"] == "Refund up to $50"


def test_mcp_bridge_search_kb_and_transient_retry_and_approved_write() -> None:
    calls: list[tuple[str, dict[str, Any]]] = []
    attempts = 0

    def fake_mcp_call(tool_name: str, args: dict[str, Any], _timeout: float) -> dict[str, Any]:
        nonlocal attempts
        calls.append((tool_name, args))
        if tool_name == "search_knowledge_base":
            attempts += 1
            if attempts == 1:
                return {
                    "ok": False,
                    "error": {"code": "AI_UNAVAILABLE", "status_code": 503, "message": "Cold"},
                }
            return {
                "ok": True,
                "abstained": False,
                "answer": "Delayed shipments get $25 credit [1].",
                "citations": [{"index": 1, "document_title": "Delay Policy"}],
            }
        if tool_name == "post_service_desk_reply":
            return {"ok": True, "comment": {"id": "c-1", "is_internal": False}}
        raise AssertionError(f"Unexpected MCP call: {tool_name}")

    fake_lf = _FakeLangfuseClient()
    tracer = LangfuseRecorder(client=fake_lf)
    bridge = MCPBridgeClient(
        server_url="http://localhost:8010/mcp",
        timeout_seconds=5.0,
        call_fn=fake_mcp_call,
    )
    settings = Settings(
        app_env="test", mcp_enabled=True, mcp_server_url="http://localhost:8010/mcp"
    )
    validate_startup_settings(settings)

    registry = build_phase2_registry(settings, bridge=bridge, tracer=tracer)

    # First call fails transiently (503) and ToolRegistry retries cleanly on attempt 2.
    res = registry.execute_read_only("search_knowledge_base", {"query": "delay credit"})
    assert res.status == "success"
    assert res.attempt == 2
    assert res.output is not None
    assert res.output["source"] == "mcp:rag-knowledge-assistant"
    assert res.output["citations"][0]["document_title"] == "Delay Policy"

    # Side-effect action cannot run in read-only gathering mode.
    denied = registry.execute_read_only(
        "send_reply_draft",
        {"request_id": "11111111-2222-3333-4444-555555555555", "text": "Hello"},
    )
    assert denied.status == "denied"

    # After human approval, UUID ticket writes route through MCP with approval_reference.
    exec_res = registry.execute_approved_action(
        "send_reply_draft",
        {"request_id": "11111111-2222-3333-4444-555555555555", "text": "Credit approved"},
    )
    assert exec_res.status == "success"
    assert exec_res.output is not None
    assert exec_res.output["source"] == "mcp:service-desk"
    assert calls[-1][0] == "post_service_desk_reply"
    assert calls[-1][1]["approval_reference"] == "exec:11111111-2222-3333-4444-555555555555"

    # Tool spans recorded in Langfuse (retry error + retry success + approved write).
    assert [o["name"] for o in fake_lf.observations] == [
        "tool:mcp:search_knowledge_base",
        "tool:mcp:search_knowledge_base",
        "tool:mcp:post_service_desk_reply",
    ]
    assert [o["level"] for o in fake_lf.observations] == ["ERROR", "DEFAULT", "DEFAULT"]


def test_traced_llm_client_records_metrics_without_secrets_and_supports_noop() -> None:
    # No-op when disabled
    noop = LangfuseRecorder.from_settings(Settings(app_env="test", langfuse_enabled=False))
    assert noop.enabled is False

    fake_lf = _FakeLangfuseClient()
    tracer = LangfuseRecorder(client=fake_lf)
    secret_prompt = "TOP_SECRET_CUSTOMER_NOTE"

    ok_client = TracedLLMClient(
        FakeLLMClient(),
        tracer=tracer,
        fallback_model_name="openai/gpt-oss-20b",
    )
    ok_client.generate(
        system="Classify safely",
        messages=[Message(role="user", content=secret_prompt)],
        response_schema=ClassificationOutput,
    )
    assert len(fake_lf.observations) == 1
    span = fake_lf.observations[0]
    assert span["as_type"] == "generation"
    assert span["usage_details"] == {"input": 42, "output": 18}
    assert secret_prompt not in str(span)

    failing_client = TracedLLMClient(
        FakeLLMClient(fail_with="Groq timeout"),
        tracer=tracer,
        fallback_model_name="openai/gpt-oss-20b",
    )
    with pytest.raises(LLMUnavailableError):
        failing_client.generate(
            system="Classify",
            messages=[Message(role="user", content="hello")],
            response_schema=ClassificationOutput,
        )
    assert len(fake_lf.observations) == 2
    assert fake_lf.observations[1]["level"] == "ERROR"
