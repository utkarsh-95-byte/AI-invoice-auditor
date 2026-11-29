"""Model aliases and provider configuration registry."""

from typing import Dict, Any
from shared.config.settings import get_settings


class ModelRegistry:
    """Provides aliases for LLM models."""

    def __init__(self):
        self.settings = get_settings()

    def get_alias_for_task(self, task: str) -> str:
        mapping = {
            "reasoning": self.settings.litellm_model_reasoning,
            "translation": self.settings.litellm_model_translation,
            "rag": self.settings.litellm_model_rag,
            "evaluation": self.settings.litellm_model_evaluation,
            "embedding": self.settings.litellm_model_embedding
        }
        return mapping.get(task, self.settings.litellm_model_reasoning)
