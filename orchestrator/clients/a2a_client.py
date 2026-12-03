"""Client for communicating with remote Google ADK agents via A2A protocol."""

import time
from typing import Any, Dict, Optional

from observability.langfuse import get_tracker
from shared.config.settings import get_settings
from shared.exceptions import A2AError
from shared.utils.http import HttpClient
from shared.utils.logger import get_logger

logger = get_logger("a2a_client")


class A2AClient:
    """Client for A2A communication with Google ADK agents."""

    def __init__(self):
        self.settings = get_settings()
        self.tracker = get_tracker()
        self.agent_urls = {
            "translation-agent": self.settings.translation_agent_url,
            "business-validation-agent": self.settings.business_validation_agent_url,
            "reporting-agent": self.settings.reporting_agent_url
        }

    def discover_agent_card(self, agent_name: str) -> Optional[Dict[str, Any]]:
        """Fetch Agent Card from A2A server for capability discovery."""
        base_url = self.agent_urls.get(agent_name)
        if not base_url:
            raise A2AError(f"No configured URL for agent '{agent_name}'.")

        try:
            with HttpClient(timeout=5) as client:
                resp = client.get(f"{base_url}/.well-known/agent.json")
                if resp.status_code == 200:
                    return resp.json()
        except Exception as e:
            logger.debug(f"A2A discovery failed for {agent_name}: {e}")
        return None

    def send_task(self, agent_name: str, task_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Dispatch a task to a remote A2A agent."""
        base_url = self.agent_urls.get(agent_name)
        if not base_url:
            raise A2AError(f"Agent '{agent_name}' not configured in A2A registry.")

        url = f"{base_url}/tasks/send"
        payload = {"task_id": task_id, "params": params}

        self.tracker.trace_event("a2a_task_send", {"agent": agent_name, "task_id": task_id})

        timeout = max(self.settings.a2a_timeout_seconds, self.settings.litellm_timeout_seconds + 30)
        start_time = time.monotonic()
        try:
            with HttpClient(timeout=timeout, retry_on_timeout=False) as client:
                resp = client.post(url, json=payload)
                duration_ms = round((time.monotonic() - start_time) * 1000, 2)
                if resp.status_code == 200:
                    data = resp.json()
                    if data.get("status") == "COMPLETED":
                        logger.info(
                            "A2A task completed",
                            extra={"extra_data": {"agent": agent_name, "task_id": task_id, "duration_ms": duration_ms}},
                        )
                        return data.get("result", {})
                    else:
                        raise A2AError(f"Agent '{agent_name}' reported failure: {data.get('error')}")
                else:
                    logger.warning(
                        f"A2A agent {agent_name} returned status {resp.status_code}",
                        extra={"extra_data": {"agent": agent_name, "task_id": task_id, "duration_ms": duration_ms}},
                    )
                    if self.settings.is_production:
                        raise A2AError(f"A2A agent '{agent_name}' returned HTTP {resp.status_code}.")
        except A2AError:
            raise
        except Exception as e:
            duration_ms = round((time.monotonic() - start_time) * 1000, 2)
            logger.warning(
                f"A2A network call failed for {agent_name} ({type(e).__name__})",
                extra={"extra_data": {"agent": agent_name, "task_id": task_id, "duration_ms": duration_ms}},
            )
            if self.settings.is_production:
                raise A2AError(f"A2A agent '{agent_name}' unreachable: {e}") from e

        # Local fallback execution for in-process tests or offline container
        if agent_name == "translation-agent":
            from agents.translation.server import handle_translation_task
            return handle_translation_task(**params)
        elif agent_name == "business-validation-agent":
            from agents.business_validation.server import handle_business_validation_task
            return handle_business_validation_task(**params)
        elif agent_name == "reporting-agent":
            from agents.reporting.server import handle_reporting_task
            return handle_reporting_task(**params)

        raise A2AError(f"Unable to execute task for agent '{agent_name}'.")
