"""Model aliases, capability-aware fallback chains, and zero-cost allowlist registry."""

from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import yaml

from shared.config.settings import get_settings


class ModelRegistry:
    """Provides task aliases, capability checks, and approved free-tier model allowlists."""

    def __init__(self, config_path: Optional[str] = None):
        self.settings = get_settings()
        self.config_path = Path(config_path or self.settings.models_config_path)
        self._config: Optional[Dict[str, Any]] = None

    def _load_config(self) -> Dict[str, Any]:
        if self._config is not None:
            return self._config
        if self.config_path.is_file():
            with self.config_path.open("r", encoding="utf-8") as fh:
                self._config = yaml.safe_load(fh) or {}
        else:
            self._config = {}
        return self._config

    def get_alias_for_task(self, task: str) -> str:
        mapping = {
            "reasoning": self.settings.litellm_model_reasoning,
            "translation": self.settings.litellm_model_translation,
            "rag": self.settings.litellm_model_rag,
            "general": self.settings.litellm_model_rag,
            "evaluation": self.settings.litellm_model_evaluation,
            "structured_output": self.settings.litellm_model_evaluation,
            "tool_calling": self.settings.litellm_model_tool_calling,
            "vision": self.settings.litellm_model_vision,
            "embedding": self.settings.litellm_model_embedding,
        }
        return mapping.get(task, self.settings.litellm_model_reasoning)

    def get_approved_models(self) -> Dict[str, Dict[str, Any]]:
        """Return map of approved free-tier model_id -> metadata."""
        cfg = self._load_config()
        approved: Dict[str, Dict[str, Any]] = {}
        for provider, entries in (cfg.get("approved_free_models") or {}).items():
            for entry in entries or []:
                model_id = entry.get("id")
                if model_id and entry.get("free_tier") is True:
                    approved[model_id] = {
                        "provider": provider,
                        "capabilities": set(entry.get("capabilities") or []),
                        "dimensions": entry.get("dimensions"),
                    }
        return approved

    def is_approved_alias_or_model(self, alias_or_model: str) -> bool:
        """Return True if alias_or_model is a configured alias or an approved free-tier model."""
        cfg = self._load_config()
        aliases = cfg.get("aliases") or {}
        if alias_or_model in aliases:
            return True
        return alias_or_model in self.get_approved_models()

    def get_required_capabilities(self, alias: str) -> Set[str]:
        cfg = self._load_config()
        alias_cfg = (cfg.get("aliases") or {}).get(alias) or {}
        return set(alias_cfg.get("required_capabilities") or [])

    def get_fallback_chain(
        self,
        alias: str,
        required_capabilities: Optional[Set[str]] = None,
    ) -> List[str]:
        """Return ordered approved free-tier models for alias matching all required_capabilities."""
        cfg = self._load_config()
        alias_cfg = (cfg.get("aliases") or {}).get(alias) or {}
        chain = list(alias_cfg.get("fallback_chain") or [])
        approved = self.get_approved_models()
        req = set(required_capabilities or []) | set(alias_cfg.get("required_capabilities") or [])

        eligible: List[str] = []
        for model_id in chain:
            meta = approved.get(model_id)
            if not meta:
                continue
            if req and not req.issubset(meta["capabilities"]):
                continue
            eligible.append(model_id)
        return eligible

    def alias_supports_capabilities(self, alias: str, required_capabilities: Set[str]) -> bool:
        """Return True if the alias has at least one approved model supporting all required_capabilities."""
        if not required_capabilities:
            return True
        if alias in self.get_approved_models():
            return required_capabilities.issubset(self.get_approved_models()[alias]["capabilities"])
        return len(self.get_fallback_chain(alias, required_capabilities=required_capabilities)) > 0
