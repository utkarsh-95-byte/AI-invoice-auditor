"""Translation MCP Server."""

import re
from typing import Any, Dict

from cache.translation_cache import TranslationCache
from llm.client import get_llm_client
from mcp_servers.base_mcp import BaseMCPServer
from shared.utils.logger import get_logger

logger = get_logger("translation_mcp")

server = BaseMCPServer(name="translation-mcp", port=8102)
cache = TranslationCache()
llm = get_llm_client()


def detect_language(text: str) -> Dict[str, Any]:
    """Detect language of text using heuristic patterns or models."""
    lower = text.lower()
    # Spanish indicators (avoid English overlap like 'total')
    if any(w in lower for w in ["factura", "fecha", "precio", "descripción", "descripcion", "cantidad", "pedido", "albarán"]):
        return {"language": "es", "confidence": 0.95}
    # German indicators
    elif any(w in lower for w in ["rechnung", "rechnungsnummer", "datum", "gesamtbetrag", "menge", "einzelpreis", "steuern", "bestellnummer"]):
        return {"language": "de", "confidence": 0.95}
    # French indicators (avoid English overlap like 'date')
    elif any(w in lower for w in ["facture", "montant", "quantité", "quantite"]):
        return {"language": "fr", "confidence": 0.90}
    # Vietnamese indicators
    elif any(w in lower for w in ["cước", "phí", "vận tải", "hóa đơn", "xếp hàng", "thanh toán", "ngày", "tiền", "quận", "việt nam", "biển", "phụ phí", "tàu", "cảng"]) or re.search(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđĐ]", text):
        return {"language": "vi", "confidence": 0.95}
    # Japanese indicators
    elif re.search(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff]", text):
        return {"language": "ja", "confidence": 0.98}
    # Chinese indicators
    elif re.search(r"[\u4e00-\u9fff]", text):
        return {"language": "zh", "confidence": 0.95}
    # Korean indicators
    elif re.search(r"[\uac00-\ud7af]", text):
        return {"language": "ko", "confidence": 0.95}
    # Cyrillic / Russian indicators
    elif re.search(r"[\u0400-\u04ff]", text):
        return {"language": "ru", "confidence": 0.95}
    # Italian indicators
    elif any(w in lower for w in ["fattura", "descrizione", "prezzo", "quantità", "imposta"]):
        return {"language": "it", "confidence": 0.92}
    # Portuguese indicators
    elif any(w in lower for w in ["fatura", "descrição", "preço", "quantidade", "valor"]):
        return {"language": "pt", "confidence": 0.92}
    # General accented Latin diacritics
    elif len(re.findall(r"[áàâäãåçéèêëíìîïñóòôöõúùûüýÿæœ]", lower)) >= 2:
        return {"language": "foreign", "confidence": 0.85}
    return {"language": "en", "confidence": 0.99}


def translate_to_english(text: str, source_language: str = "auto") -> Dict[str, Any]:
    """Translate invoice content to English using cache or LiteLLM gateway."""
    # Check cache first
    cached = cache.get_translation(text, target_lang="en")
    if cached:
        return {
            "translated_text": cached["translated_text"],
            "source_language": cached["source_language"],
            "confidence": cached["confidence"],
            "from_cache": True
        }

    # Detect language if not given
    if source_language == "auto":
        detected = detect_language(text)
        source_lang = detected["language"]
    else:
        source_lang = source_language

    if source_lang == "en":
        return {
            "translated_text": text,
            "source_language": "en",
            "confidence": 1.0,
            "from_cache": False
        }

    # Call LiteLLM model alias invoice-translation
    prompt = (
        f"Translate the following invoice content from {source_lang} to English. "
        "Keep all invoice numbers, PO numbers, dates, SKU codes, prices, and totals intact. "
        "Ensure every line item description is translated into clear, accurate English:\n\n"
        f"{text}"
    )
    try:
        translated = llm.generate_completion(
            model_alias="invoice-translation",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            workflow_stage="translation",
        )
        confidence = 0.92
        # Only cache verified non-error translations
        cache.set_translation(text, translated, source_lang, confidence, target_lang="en")
    except Exception as e:
        logger.warning(f"Translation LLM failed ({e}). Returning original text without caching.")
        translated = text
        confidence = 0.5

    return {
        "translated_text": translated,
        "source_language": source_lang,
        "confidence": confidence,
        "from_cache": False
    }


def get_translation_cache(text: str, target_language: str = "en") -> Dict[str, Any]:
    """Retrieve cached translation if present."""
    cached = cache.get_translation(text, target_lang=target_language)
    if cached:
        return {"hit": True, **cached}
    return {"hit": False}


def save_translation_cache(text: str, translated_text: str, source_language: str, confidence: float) -> Dict[str, Any]:
    """Store translation in cache."""
    cache.set_translation(text, translated_text, source_language, confidence, target_lang="en")
    return {"success": True}


# Register tools
server.register_tool(
    name="detect_language",
    description="Detect the natural language of invoice text",
    input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
    handler=detect_language
)
server.register_tool(
    name="translate_to_english",
    description="Translate invoice text to English preserving financial figures",
    input_schema={
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "source_language": {"type": "string", "default": "auto"}
        },
        "required": ["text"]
    },
    handler=translate_to_english
)
server.register_tool(
    name="get_translation_cache",
    description="Check if a translation exists in the Redis cache",
    input_schema={
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "target_language": {"type": "string", "default": "en"}
        },
        "required": ["text"]
    },
    handler=get_translation_cache
)
server.register_tool(
    name="save_translation_cache",
    description="Persist translation in the Redis cache",
    input_schema={
        "type": "object",
        "properties": {
            "text": {"type": "string"},
            "translated_text": {"type": "string"},
            "source_language": {"type": "string"},
            "confidence": {"type": "number"}
        },
        "required": ["text", "translated_text", "source_language", "confidence"]
    },
    handler=save_translation_cache
)

app = server.app

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8102)
