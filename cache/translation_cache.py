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

    def _build_key(
        self,
        text: str,
        target_lang: str = "en",
        model: Optional[str] = None,
        prompt_version: str = "v1",
    ) -> str:
        model_name = model or self.settings.litellm_model_translation
        text_hash = calculate_sha256(text.strip())
        return f"translation:{target_lang}:{model_name}:{prompt_version}:{text_hash}"

    def get_translation(
        self,
        text: str,
        target_lang: str = "en",
        model: Optional[str] = None,
        prompt_version: str = "v1",
    ) -> Optional[Dict[str, Any]]:
        key = self._build_key(text, target_lang, model=model, prompt_version=prompt_version)
        data = self.redis.get(key)
        if data:
            try:
                return json.loads(data)
            except Exception:
                return None
        return None

    def set_translation(
        self,
        text: str,
        translated_text: str,
        source_lang: str,
        confidence: float,
        target_lang: str = "en",
        model: Optional[str] = None,
        prompt_version: str = "v1",
    ):
        key = self._build_key(text, target_lang, model=model, prompt_version=prompt_version)
        val = {
            "translated_text": translated_text,
            "source_language": source_lang,
            "target_language": target_lang,
            "confidence": confidence,
            "model": model or self.settings.litellm_model_translation,
            "prompt_version": prompt_version,
        }
        self.redis.set(key, json.dumps(val), ex=self.settings.translation_cache_ttl)
