"""A2A (Agent-to-Agent Protocol) Base Server Implementation."""

import os
import time
from typing import Dict, Any, Callable, Optional
from fastapi import FastAPI, Request, HTTPException
from pydantic import BaseModel
from observability.tracing import (
    set_current_correlation_id,
    set_current_request_id,
    set_current_trace_id,
)
from shared.utils.logger import get_logger

logger = get_logger("a2a_server")


class AgentCard(BaseModel):
    name: str
    description: str
    version: str = "1.0.0"
    url: str
    capabilities: Dict[str, Any]
    input_schema: Dict[str, Any]
    output_schema: Dict[str, Any]


class BaseA2AServer:
    """A2A protocol compliant server for Google ADK specialist agents."""

    def __init__(self, name: str, port: int, description: str, capabilities: Dict[str, Any], input_schema: Dict[str, Any], output_schema: Dict[str, Any]):
        self.name = name
        self.port = port
        base_url = os.getenv("AGENT_PUBLIC_URL") or f"http://{name}:{port}"
        self.card = AgentCard(
            name=name,
            description=description,
            version="1.0.0",
            url=base_url,
            capabilities=capabilities,
            input_schema=input_schema,
            output_schema=output_schema
        )
        self.app = FastAPI(title=f"A2A Specialist Agent - {name}", version="1.0.0")
        self.handler: Optional[Callable] = None
        self._setup_routes()

    def set_task_handler(self, handler: Callable):
        self.handler = handler

    def _setup_routes(self):
        @self.app.middleware("http")
        async def trace_context_middleware(request: Request, call_next):
            set_current_trace_id(request.headers.get("X-Trace-ID"))
            set_current_request_id(request.headers.get("X-Request-ID"))
            set_current_correlation_id(request.headers.get("X-Correlation-ID"))
            return await call_next(request)

        @self.app.get("/health")
        def health():
            return {"status": "healthy", "agent": self.name}

        @self.app.get("/.well-known/agent.json")
        @self.app.get("/agent-card")
        def get_agent_card():
            """Publish Agent Card for dynamic discovery."""
            return self.card.model_dump()

        @self.app.post("/tasks/send")
        @self.app.post("/execute")
        async def execute_task(req: Request):
            """Execute assigned agent task via A2A protocol."""
            body = await req.json()
            task_id = body.get("task_id", "default_task")
            params = body.get("params", body)

            if not self.handler:
                raise HTTPException(status_code=500, detail=f"No handler configured for agent '{self.name}'.")

            try:
                result = self.handler(**params) if not callable(getattr(self.handler, "__await__", None)) else await self.handler(**params)
                return {
                    "task_id": task_id,
                    "status": "COMPLETED",
                    "result": result
                }
            except Exception as e:
                logger.error(f"Error executing A2A task in '{self.name}': {e}")
                return {
                    "task_id": task_id,
                    "status": "FAILED",
                    "error": str(e)
                }
