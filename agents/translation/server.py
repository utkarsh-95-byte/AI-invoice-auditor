"""Translation Specialist Agent (Google ADK + A2A)."""

from typing import Any, Dict

from agents.base_a2a import BaseA2AServer
from shared.config.settings import get_settings
from shared.utils.http import HttpClient
from shared.utils.logger import get_logger

logger = get_logger("translation_agent")
settings = get_settings()

server = BaseA2AServer(
    name="translation-agent",
    port=9001,
    description="Translates multilingual invoice documents to English with confidence scoring.",
    capabilities={"translation": True, "language_detection": True, "multilingual": True},
    input_schema={"type": "object", "properties": {"text": {"type": "string"}, "source_language": {"type": "string"}}, "required": ["text"]},
    output_schema={"type": "object", "properties": {"translated_text": {"type": "string"}, "source_language": {"type": "string"}, "confidence": {"type": "number"}}}
)


def handle_translation_task(text: str, source_language: str = "auto", **kwargs) -> Dict[str, Any]:
    """Execute translation task by discovering and invoking Translation MCP tool."""
    mcp_url = f"{settings.translation_mcp_url}/tools/call"
    timeout = max(60, settings.litellm_timeout_seconds + 15)
    try:
        with HttpClient(timeout=timeout, retry_on_timeout=False) as client:
            resp = client.post(
                mcp_url,
                json={"name": "translate_to_english", "arguments": {"text": text, "source_language": source_language}}
            )
            if resp.status_code == 200:
                import json
                data = resp.json()
                content = json.loads(data["content"][0]["text"])
                return content
    except Exception as e:
        logger.debug(f"Calling translation MCP directly failed ({e}). Using direct translation fallback.")

    # Fallback directly using MCP tool function if service is running locally in test
    from mcp_servers.translation_mcp.server import translate_to_english
    return translate_to_english(text=text, source_language=source_language)


server.set_task_handler(handle_translation_task)
app = server.app

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=9001)
