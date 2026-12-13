import asyncio
import json
import time
import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult

from app.core.config import Settings
from app.core.logging import get_logger
from app.core.observability import TracingRecorder
from app.tools.mock_data import MOCK_KB_ARTICLES
from app.tools.registry import (
    ActionDeniedError,
    ToolRegistry,
    ToolSpec,
    TransientToolError,
    build_default_registry,
)
from app.tools.schemas import (
    ActionToolName,
    ReadOnlyToolName,
    SearchKnowledgeBaseInput,
    SendReplyDraftInput,
    ToolCategory,
)

logger = get_logger("app.mcp_bridge")
_TRANSIENT_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value.strip())
    except ValueError:
        return False
    return True


def decode_call_tool_result(result: CallToolResult) -> dict[str, Any]:
    """Decode FastMCP structuredContent or JSON text content into a plain dictionary."""
    if isinstance(result.structuredContent, dict):
        return dict(result.structuredContent)
    for block in result.content:
        text = getattr(block, "text", None)
        if isinstance(text, str) and text.strip():
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return dict(parsed)
    return {"ok": False, "error": {"code": "EMPTY_MCP_RESULT", "message": "Empty tool response."}}


class MCPBridgeClient:
    """Synchronous-friendly bridge invoking tools on ops-mcp-server via Streamable HTTP."""

    def __init__(
        self,
        *,
        server_url: str,
        timeout_seconds: float = 10.0,
        call_fn: Callable[[str, dict[str, Any], float], dict[str, Any]] | None = None,
    ) -> None:
        self._server_url = server_url.strip()
        self._timeout_seconds = timeout_seconds
        self._call_fn = call_fn

    async def _acall_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        async with (
            streamable_http_client(self._server_url) as (read_stream, write_stream, _),
            ClientSession(read_stream, write_stream) as session,
        ):
            await session.initialize()
            result = await session.call_tool(
                tool_name,
                arguments,
                read_timeout_seconds=timedelta(seconds=self._timeout_seconds),
            )
            return decode_call_tool_result(result)

    def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Call an MCP tool synchronously and map upstream failures cleanly."""
        try:
            if self._call_fn is not None:
                payload = self._call_fn(tool_name, arguments, self._timeout_seconds)
            else:
                payload = asyncio.run(self._acall_tool(tool_name, arguments))
        except (TransientToolError, ActionDeniedError):
            raise
        except Exception as exc:
            logger.warning("mcp_call_transport_error tool=%s err=%s", tool_name, type(exc).__name__)
            raise TransientToolError(
                f"MCP tool '{tool_name}' could not reach upstream server."
            ) from exc

        if payload.get("ok") is False:
            err = payload.get("error")
            err_dict = err if isinstance(err, dict) else {}
            status_code = int(err_dict.get("status_code", 503))
            code = str(err_dict.get("code", "MCP_TOOL_ERROR"))
            message = str(err_dict.get("message", "MCP upstream tool call failed."))
            if status_code in _TRANSIENT_STATUS_CODES:
                raise TransientToolError(message)
            raise ActionDeniedError(code=code, message=message)

        return payload


def build_phase2_registry(
    settings: Settings,
    *,
    bridge: MCPBridgeClient | None = None,
    tracer: TracingRecorder | None = None,
) -> ToolRegistry:
    """Build ToolRegistry optionally bridged to ops-mcp-server with Langfuse tool spans."""
    if not settings.mcp_enabled and bridge is None:
        return build_default_registry(settings)

    active_bridge = bridge or MCPBridgeClient(
        server_url=settings.mcp_server_url,
        timeout_seconds=settings.mcp_timeout_seconds,
    )

    def _mcp_search_kb(args: SearchKnowledgeBaseInput) -> dict[str, Any]:
        start = time.perf_counter()
        try:
            payload = active_bridge.call_tool(
                "search_knowledge_base",
                {"query": args.query, "top_k": 5, "include_answer": True},
            )
        except Exception:
            if tracer is not None:
                tracer.record_tool_span(
                    tool_name="mcp:search_knowledge_base",
                    status="error",
                    duration_ms=(time.perf_counter() - start) * 1000,
                )
            raise
        if tracer is not None:
            tracer.record_tool_span(
                tool_name="mcp:search_knowledge_base",
                status="success",
                duration_ms=(time.perf_counter() - start) * 1000,
            )
        return {
            "query": args.query,
            "abstained": payload.get("abstained", False),
            "answer": payload.get("answer"),
            "citations": payload.get("citations", []),
            "source": "mcp:rag-knowledge-assistant",
            "mock": False,
        }

    def _mcp_send_reply_or_mock(args: SendReplyDraftInput) -> dict[str, Any]:
        if not _is_uuid(args.request_id):
            # Preserve local mock behavior for non-UUID sample request IDs.
            return {
                "sent": True,
                "request_id": args.request_id,
                "preview": args.text[:160],
                "kb_articles_checked": len(MOCK_KB_ARTICLES),
                "mock": True,
            }
        start = time.perf_counter()
        approval_ref = f"exec:{args.request_id}"
        payload = active_bridge.call_tool(
            "post_service_desk_reply",
            {
                "request_id": args.request_id,
                "body": args.text,
                "approval_reference": approval_ref,
                "is_internal": False,
            },
        )
        if tracer is not None:
            tracer.record_tool_span(
                tool_name="mcp:post_service_desk_reply",
                status="success",
                duration_ms=(time.perf_counter() - start) * 1000,
            )
        return {
            "sent": True,
            "request_id": args.request_id,
            "approval_reference": approval_ref,
            "comment": payload.get("comment"),
            "source": "mcp:service-desk",
            "mock": False,
        }

    read_only_overrides = {
        ReadOnlyToolName.SEARCH_KNOWLEDGE_BASE.value: ToolSpec(
            name=ReadOnlyToolName.SEARCH_KNOWLEDGE_BASE.value,
            category=ToolCategory.READ_ONLY,
            description="Search shared knowledge-base runbooks via ops-mcp-server.",
            input_model=SearchKnowledgeBaseInput,
            handler=_mcp_search_kb,
        )
    }
    action_overrides = {
        ActionToolName.SEND_REPLY_DRAFT.value: ToolSpec(
            name=ActionToolName.SEND_REPLY_DRAFT.value,
            category=ToolCategory.SIDE_EFFECT,
            description="Send an approved customer reply via ops-mcp-server or mock handler.",
            input_model=SendReplyDraftInput,
            handler=_mcp_send_reply_or_mock,
        )
    }
    return ToolRegistry(
        credit_approval_admin_threshold=settings.credit_approval_admin_threshold,
        max_credit_amount=settings.max_credit_amount,
        read_only_overrides=read_only_overrides,
        action_overrides=action_overrides,
    )
