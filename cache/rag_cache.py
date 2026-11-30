"""RAG question-answer caching layer."""

import json
from typing import Any, Dict, Optional

from cache.redis_client import get_redis_manager
from guardrails.guardrail_service import GuardrailService
from shared.config.settings import get_settings
from shared.utils.hash import calculate_sha256


class RAGCache:
    """Caches answers for RAG questions with guardrail verification."""

    def __init__(self, guardrails: Optional[GuardrailService] = None):
        self.redis = get_redis_manager()
        self.settings = get_settings()
        self.guardrails = guardrails or GuardrailService()

    def _build_key(
        self,
        question: str,
        invoice_id: Optional[str] = None,
        prompt_version: str = "v1",
        rules_version: str = "v1",
    ) -> str:
        norm_q = " ".join(question.strip().lower().split())
        inv = invoice_id or "all"
        key_input = f"{norm_q}:{inv}:{self.settings.litellm_model_rag}:{prompt_version}:{rules_version}"
        key_hash = calculate_sha256(key_input)
        return f"rag:answer:{key_hash}"

    def get_cached_answer(self, question: str, invoice_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        key = self._build_key(question, invoice_id)
        cached_str = self.redis.get(key)
        if not cached_str:
            return None

        try:
            cached_data = json.loads(cached_str)
            # Stage 4: Run output guardrails on the cached response before returning
            is_safe, msg, _ = self.guardrails.validate_output(cached_data.get("answer", ""))
            if not is_safe:
                self.redis.delete(key)
                return None
            return cached_data
        except Exception:
            return None

    def cache_answer(self, question: str, answer_data: Dict[str, Any], invoice_id: Optional[str] = None):
        key = self._build_key(question, invoice_id)
        # Ensure answer is safe before caching
        is_safe, _, _ = self.guardrails.validate_output(answer_data.get("answer", ""))
        if is_safe:
            self.redis.set(key, json.dumps(answer_data), ex=self.settings.rag_cache_ttl)
