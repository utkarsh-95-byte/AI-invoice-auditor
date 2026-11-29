"""Opt-in live LLM tests (never executed in default CI).

Run manually only when GEMINI_API_KEY and LiteLLM gateway are available:
    pytest -v -m live tests/live/
"""

import os

import pytest

from llm.client import LiteLLMGatewayClient

pytestmark = pytest.mark.live


@pytest.mark.skipif(
    not os.getenv("GEMINI_API_KEY"),
    reason="GEMINI_API_KEY not set; skipping opt-in live LLM test.",
)
def test_live_litellm_completion():
    """Verify live LiteLLM gateway completion when explicitly opted in."""
    client = LiteLLMGatewayClient()
    response = client.generate_completion(
        model_alias="invoice-reasoning",
        messages=[{"role": "user", "content": "Reply with OK"}],
    )
    assert isinstance(response, str)
    assert len(response.strip()) > 0
