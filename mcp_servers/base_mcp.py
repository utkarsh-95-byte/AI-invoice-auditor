"""Base MCP Server implementation supporting JSON-RPC 2.0 and Streamable HTTP transport."""

import json
import time
from typing import Dict, Any, Callable, List
from fastapi import FastAPI, Request, HTTPException
from pydantic import BaseModel
from observability.tracing import (
    set_current_correlation_id,
    set_current_request_id,
    set_current_trace_id,
)
from shared.utils.logger import get_logger

logger = get_logger("mcp_server")


class MCPTool(BaseModel):
    name: str
    description: str
    inputSchema: Dict[str, Any]


class BaseMCPServer:
    """Standard Model Context Protocol server."""

    def __init__(self, name: str, port: int):
        self.name = name
        self.port = port
        self.app = FastAPI(title=f"MCP Server - {name}", version="1.0.0")
        self.tools: Dict[str, MCPTool] = {}
        self.handlers: Dict[str, Callable] = {}
        self._setup_routes()

    def register_tool(self, name: str, description: str, input_schema: Dict[str, Any], handler: Callable):
        """Register an MCP tool."""
        self.tools[name] = MCPTool(
            name=name,
            description=description,
            inputSchema=input_schema
        )
        self.handlers[name] = handler
        logger.info(f"[{self.name}] Registered tool: {name}")

    def _setup_routes(self):
        @self.app.middleware("http")
        async def trace_context_middleware(request: Request, call_next):
            set_current_trace_id(request.headers.get("X-Trace-ID"))
            set_current_request_id(request.headers.get("X-Request-ID"))
            set_current_correlation_id(request.headers.get("X-Correlation-ID"))
            return await call_next(request)

        @self.app.get("/health")
        def health():
            return {"status": "healthy", "mcp_server": self.name, "tools_count": len(self.tools)}

        @self.app.get("/tools")
        @self.app.post("/tools/list")
        def list_tools():
            return {"tools": [t.model_dump() for t in self.tools.values()]}

        @self.app.post("/tools/call")
        async def call_tool(req: Request):
            body = await req.json()
            tool_name = body.get("name")
            arguments = body.get("arguments", {})
            return await self._execute_tool(tool_name, arguments)

        @self.app.post("/mcp")
        async def mcp_jsonrpc_endpoint(req: Request):
            """Handle standard JSON-RPC 2.0 MCP requests."""
            data = await req.json()
            req_id = data.get("id", 1)
            method = data.get("method")
            params = data.get("params", {})

            if method == "initialize":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "serverInfo": {"name": self.name, "version": "1.0.0"},
                        "capabilities": {"tools": {}}
                    }
                }
            elif method == "tools/list":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"tools": [t.model_dump() for t in self.tools.values()]}
                }
            elif method == "tools/call":
                tool_name = params.get("name")
                arguments = params.get("arguments", {})
                result = await self._execute_tool(tool_name, arguments)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": result
                }
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method '{method}' not found."}
                }

    async def _execute_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if tool_name not in self.handlers:
            raise HTTPException(status_code=404, detail=f"Tool '{tool_name}' not found on server '{self.name}'.")

        handler = self.handlers[tool_name]
        start_time = time.monotonic()
        try:
            res = handler(**arguments) if not callable(getattr(handler, "__await__", None)) else await handler(**arguments)
            duration_ms = round((time.monotonic() - start_time) * 1000, 2)
            logger.info(
                f"[{self.name}] Tool '{tool_name}' executed",
                extra={"extra_data": {"mcp_server": self.name, "tool": tool_name, "duration_ms": duration_ms}},
            )
            return {"content": [{"type": "text", "text": json.dumps(res)}]}
        except Exception as e:
            duration_ms = round((time.monotonic() - start_time) * 1000, 2)
            logger.error(
                f"Error executing tool '{tool_name}': {e}",
                extra={"extra_data": {"mcp_server": self.name, "tool": tool_name, "duration_ms": duration_ms}},
            )
            return {"isError": True, "content": [{"type": "text", "text": f"Tool execution failed: {str(e)}"}]}
