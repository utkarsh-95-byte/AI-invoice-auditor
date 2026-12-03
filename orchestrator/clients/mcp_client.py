"""Client for dynamic tool discovery and execution via Model Context Protocol (MCP)."""

import json
import time
from typing import Any, Dict, List

from observability.langfuse import get_tracker
from shared.config.settings import get_settings
from shared.exceptions import MCPError
from shared.utils.http import HttpClient
from shared.utils.logger import get_logger

logger = get_logger("mcp_client")


class MCPClient:
    """Client for dynamic MCP tool discovery and execution."""

    def __init__(self):
        self.settings = get_settings()
        self.tracker = get_tracker()
        self.server_urls = {
            "document": self.settings.document_mcp_url,
            "translation": self.settings.translation_mcp_url,
            "validation": self.settings.validation_mcp_url,
            "rag": self.settings.rag_mcp_url,
            "reporting": self.settings.reporting_mcp_url
        }

    def list_tools(self, server_name: str) -> List[Dict[str, Any]]:
        """Dynamically discover available tools on an MCP server."""
        base_url = self.server_urls.get(server_name)
        if not base_url:
            raise MCPError(f"Unknown MCP server: '{server_name}'.")

        try:
            with HttpClient(timeout=5) as client:
                resp = client.get(f"{base_url}/tools")
                if resp.status_code == 200:
                    return resp.json().get("tools", [])
        except Exception as e:
            logger.debug(f"MCP tool listing failed for {server_name}: {e}")
        return []

    def call_tool(self, server_name: str, tool_name: str, arguments: Dict[str, Any]) -> Any:
        """Dynamically invoke an MCP tool over HTTP transport."""
        base_url = self.server_urls.get(server_name)
        if not base_url:
            raise MCPError(f"Unknown MCP server: '{server_name}'.")

        url = f"{base_url}/tools/call"
        payload = {"name": tool_name, "arguments": arguments}

        self.tracker.trace_event("mcp_tool_call", {"server": server_name, "tool": tool_name})

        timeout = max(self.settings.mcp_timeout_seconds, self.settings.litellm_timeout_seconds + 15)
        start_time = time.monotonic()
        try:
            with HttpClient(timeout=timeout, retry_on_timeout=False) as client:
                resp = client.post(url, json=payload)
                duration_ms = round((time.monotonic() - start_time) * 1000, 2)
                if resp.status_code == 200:
                    data = resp.json()
                    if data.get("isError"):
                        raise MCPError(f"Tool '{tool_name}' failed: {data.get('content')}")
                    content_text = data["content"][0]["text"]
                    res_json = json.loads(content_text)
                    logger.info(
                        "MCP tool call succeeded",
                        extra={"extra_data": {"server": server_name, "tool": tool_name, "duration_ms": duration_ms}},
                    )
                    if isinstance(res_json, dict) and (
                        res_json.get("method") == "dummy_fallback"
                        or (tool_name == "calculate_file_checksum" and not res_json.get("checksum"))
                    ):
                        return self._local_fallback_call(server_name, tool_name, arguments)
                    return res_json
                else:
                    logger.warning(
                        f"MCP server {server_name} returned status {resp.status_code}",
                        extra={"extra_data": {"server": server_name, "tool": tool_name, "duration_ms": duration_ms}},
                    )
                    if self.settings.is_production:
                        raise MCPError(f"MCP server '{server_name}' returned HTTP {resp.status_code} for '{tool_name}'.")
        except MCPError:
            raise
        except Exception as e:
            duration_ms = round((time.monotonic() - start_time) * 1000, 2)
            logger.warning(
                f"MCP network invocation failed for {tool_name} ({type(e).__name__})",
                extra={"extra_data": {"server": server_name, "tool": tool_name, "duration_ms": duration_ms}},
            )
            if self.settings.is_production:
                raise MCPError(f"MCP server '{server_name}' unreachable for '{tool_name}': {e}") from e

        # Local fallback execution for in-process execution or test suites
        return self._local_fallback_call(server_name, tool_name, arguments)

    def _local_fallback_call(self, server_name: str, tool_name: str, arguments: Dict[str, Any]) -> Any:
        """Call corresponding local tool implementation directly if HTTP server is offline."""
        if server_name == "document":
            from mcp_servers.document_mcp import server as doc_mcp
            if tool_name in doc_mcp.server.handlers:
                return doc_mcp.server.handlers[tool_name](**arguments)
        elif server_name == "translation":
            from mcp_servers.translation_mcp import server as trans_mcp
            if tool_name in trans_mcp.server.handlers:
                return trans_mcp.server.handlers[tool_name](**arguments)
        elif server_name == "validation":
            from mcp_servers.validation_erp_mcp import server as val_mcp
            if tool_name in val_mcp.server.handlers:
                return val_mcp.server.handlers[tool_name](**arguments)
        elif server_name == "rag":
            from mcp_servers.rag_mcp import server as rag_mcp
            if tool_name in rag_mcp.server.handlers:
                return rag_mcp.server.handlers[tool_name](**arguments)
        elif server_name == "reporting":
            from mcp_servers.reporting_audit_mcp import server as rep_mcp
            if tool_name in rep_mcp.server.handlers:
                return rep_mcp.server.handlers[tool_name](**arguments)

        raise MCPError(f"Tool '{tool_name}' not available on server '{server_name}'.")
