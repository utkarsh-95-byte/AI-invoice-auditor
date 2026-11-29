"""Cache for translated invoice segments."""

import json
from typing import Any, Dict, Optional

from cache.redis_client import get_redis_manager
from shared.config.settings import get_settings
from shared.utils.hash import calculate_sha256


class TranslationCache:
    """Caches translations to avoid repeated LLM translation calls."""

    def __init__(self):
        self.redis = get_redis_manager()
        self.settings = get_settings()

    def _build_key(self, text: str, target_lang: str = "en") -> str:
        text_hash = calculate_sha256(text.strip())
        return f"translation:{target_lang}:{text_hash}"

    def get_translation(self, text: str, target_lang: str = "en") -> Optional[Dict[str, Any]]:
        key = self._build_key(text, target_lang)
        data = self.redis.get(key)
        if data:
            try:
                return json.loads(data)
            except Exception:
                return None
        return None

    def set_translation(self, text: str, translated_text: str, source_lang: str, confidence: float, target_lang: str = "en"):
        key = self._build_key(text, target_lang)
        val = {
            "translated_text": translated_text,
            "source_language": source_lang,
            "target_language": target_lang,
            "confidence": confidence
        }
        self.redis.set(key, json.dumps(val), ex=self.settings.translation_cache_ttl)
