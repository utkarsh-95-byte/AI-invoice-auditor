"""Output guardrail scanning model outputs for safety and policy compliance."""

import re
from typing import Tuple, Dict, Any


class OutputGuard:
    """Scans generated LLM outputs before returning them to users or caching."""

    def __init__(self, policy: Dict[str, Any]):
        self.policy = policy.get("output_guard", {})
        violence_cfg = self.policy.get("violence_detection", {})
        self.violence_enabled = violence_cfg.get("enabled", True)
        self.blocked_violence = [
            "kill", "murder", "assault", "weapon", "bomb", "attack",
            "explode", "torture", "execute", "violence", "bloodshed",
            "slaughter", "massacre"
        ]

    def validate(self, text: str) -> Tuple[bool, str, Dict[str, Any]]:
        """Validate generated output. Returns (is_safe, message, metadata)."""
        if not text:
            return True, "Safe", {"category": "empty"}

        if self.violence_enabled:
            lower = text.lower()
            words = set(re.findall(r"\b[a-z]+\b", lower))
            matched_violent = [w for w in self.blocked_violence if w in words]
            if matched_violent:
                return False, "Generated response was suppressed due to violence-related content.", {
                    "category": "violence_output",
                    "matched": matched_violent
                }

        return True, "Output passed safety validation.", {"category": "safe"}
