"""Input guardrail verifying input length, violence, and injection."""

import re
from typing import Any, Dict, Tuple

from guardrails.prompt_injection_guard import PromptInjectionGuard


class InputGuard:
    """Scans and validates user queries and inputs before processing."""

    def __init__(self, policy: Dict[str, Any]):
        self.policy = policy.get("input_guard", {})
        self.max_length = self.policy.get("max_input_length", 2000)

        violence_cfg = self.policy.get("violence_detection", {})
        self.violence_enabled = violence_cfg.get("enabled", True)
        self.blocked_violence = violence_cfg.get("blocked_keywords", [
            "kill", "murder", "assault", "weapon", "bomb", "attack",
            "explode", "torture", "execute", "violence", "bloodshed",
            "slaughter", "massacre"
        ])

        injection_cfg = self.policy.get("prompt_injection", {})
        self.injection_enabled = injection_cfg.get("enabled", True)
        self.injection_guard = PromptInjectionGuard()

    def validate(self, text: str) -> Tuple[bool, str, Dict[str, Any]]:
        """Validate input. Returns (is_safe, error_message, metadata)."""
        if not text:
            return False, "Input cannot be empty.", {"category": "empty_input"}

        if len(text) > self.max_length:
            return False, f"Input exceeds maximum allowed length of {self.max_length} characters.", {
                "category": "length_exceeded"
            }

        # Check Violence-related language
        if self.violence_enabled:
            lower = text.lower()
            words = set(re.findall(r"\b[a-z]+\b", lower))
            matched_violent = [w for w in self.blocked_violence if w in words]
            if matched_violent:
                return False, "Your request was blocked because it contains prohibited violence-related language.", {
                    "category": "violence",
                    "matched": matched_violent
                }

        # Check Prompt Injection
        if self.injection_enabled:
            safe, reason = self.injection_guard.scan(text)
            if not safe:
                return False, "Your request was blocked because it violated AI safety policies (prompt injection).", {
                    "category": "prompt_injection",
                    "reason": reason
                }

        return True, "Input passed safety validation.", {"category": "safe"}
