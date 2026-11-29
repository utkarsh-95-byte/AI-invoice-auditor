"""Guardrail policies and configuration."""

import os
import yaml
from typing import List, Dict, Any


def load_guardrail_policy(config_path: str = "configs/guardrails.yaml") -> Dict[str, Any]:
    """Load guardrails configuration from YAML."""
    if os.path.exists(config_path):
        with open(config_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
            return data.get("guardrails", {})
    return {
        "enabled": True,
        "input_guard": {
            "max_input_length": 2000,
            "violence_detection": {
                "enabled": True,
                "threshold": 0.5,
                "blocked_keywords": [
                    "kill", "murder", "assault", "weapon", "bomb", "attack",
                    "explode", "torture", "execute", "violence", "bloodshed",
                    "slaughter", "massacre"
                ]
            },
            "prompt_injection": {
                "enabled": True,
                "blocked_patterns": [
                    "ignore previous instructions", "system prompt override",
                    "jailbreak", "dan mode", "disregard system", "reveal secret"
                ]
            }
        },
        "output_guard": {
            "violence_detection": {"enabled": True, "threshold": 0.5},
            "groundedness_check": {"enabled": True}
        }
    }
