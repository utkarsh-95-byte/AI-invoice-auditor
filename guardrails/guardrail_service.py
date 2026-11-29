"""Centralized Guardrail Service."""

from typing import Any, Dict, List, Tuple

from guardrails.input_guard import InputGuard
from guardrails.output_guard import OutputGuard
from guardrails.policy import load_guardrail_policy
from shared.utils.logger import get_logger

logger = get_logger("guardrail_service")


class GuardrailService:
    """Centralized Responsible AI Guardrail Service."""

    def __init__(self, config_path: str = "configs/guardrails.yaml"):
        self.policy = load_guardrail_policy(config_path)
        self.input_guard = InputGuard(self.policy)
        self.output_guard = OutputGuard(self.policy)

    def validate_input(self, text: str) -> Tuple[bool, str, Dict[str, Any]]:
        """Validate user input before RAG or LLM processing."""
        is_safe, msg, meta = self.input_guard.validate(text)
        if not is_safe:
            logger.warning(f"Input blocked by guardrail: {meta.get('category')} - {msg}")
        return is_safe, msg, meta

    def sanitize_retrieved_context(self, chunks: List[str]) -> List[str]:
        """Sanitize retrieved invoice text to treat it strictly as evidence/data."""
        sanitized = []
        for chunk in chunks:
            # Neutralize instruction markers like 'System:', 'User:', 'Instruction:'
            cleaned = chunk.replace("System:", "Document Text:").replace("Assistant:", "Extracted:")
            sanitized.append(cleaned)
        return sanitized

    def validate_output(self, text: str) -> Tuple[bool, str, Dict[str, Any]]:
        """Validate LLM generated output before delivering or caching."""
        is_safe, msg, meta = self.output_guard.validate(text)
        if not is_safe:
            logger.warning(f"Output blocked by guardrail: {meta.get('category')} - {msg}")
        return is_safe, msg, meta
