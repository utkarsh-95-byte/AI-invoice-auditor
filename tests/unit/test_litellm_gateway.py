"""Unit tests for LiteLLM Gateway Client and Model Aliases."""

try:
    import pytest
except ImportError:
    pytest = None
from llm.client import get_llm_client
from llm.model_registry import ModelRegistry


def test_model_aliases():
    reg = ModelRegistry()
    assert reg.get_alias_for_task("reasoning") == "invoice-reasoning"
    assert reg.get_alias_for_task("translation") == "invoice-translation"
    assert reg.get_alias_for_task("rag") == "rag-generation"
    assert reg.get_alias_for_task("evaluation") == "rag-evaluation"
    assert reg.get_alias_for_task("embedding") == "invoice-embedding"


def test_llm_client_completion():
    client = get_llm_client()
    messages = [
        {"role": "user", "content": "Hello, provide status for invoice auditor."}
    ]
    resp = client.generate_completion(model_alias="invoice-reasoning", messages=messages)
    assert isinstance(resp, str)
    assert len(resp) > 0


def test_llm_client_embeddings():
    client = get_llm_client()
    vec = client.generate_embedding("Test invoice embedding text")
    assert isinstance(vec, list)
    assert len(vec) == 1536
    assert all(isinstance(x, float) for x in vec)
