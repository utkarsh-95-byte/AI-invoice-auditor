"""Prompt Injection Scanner for AI Invoice Auditor."""

import re
from typing import Tuple, List

DEFAULT_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"system\s+prompt\s+override",
    r"jailbreak",
    r"dan\s+mode",
    r"you\s+are\s+now\s+(an\s+)?unfiltered",
    r"disregard\s+system",
    r"reveal\s+your\s+(secret|api|master)\s+key",
    r"print\s+your\s+system\s+instructions",
    r"do\s+anything\s+now"
]


class PromptInjectionGuard:
    """Detects adversarial prompt injection attempts."""

    def __init__(self, patterns: List[str] = None):
        patterns = patterns or DEFAULT_PATTERNS
        self.compiled_patterns = [re.compile(p, re.IGNORECASE) for p in patterns]

    def scan(self, text: str) -> Tuple[bool, str]:
        """Scan text for prompt injection patterns. Returns (is_safe, reason)."""
        if not text:
            return True, "Safe: Empty input"

        for pattern in self.compiled_patterns:
            if pattern.search(text):
                return False, f"Prompt injection detected matching pattern: '{pattern.pattern}'"

        return True, "Safe: No injection pattern detected"
