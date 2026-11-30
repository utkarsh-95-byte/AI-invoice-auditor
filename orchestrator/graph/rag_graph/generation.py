"""Agent 10: Generation Agent."""

from llm.client import get_llm_client
from observability.langfuse import get_tracker
from shared.config.settings import get_settings


class GenerationAgent:
    """Generates context-grounded answers via LiteLLM."""

    def __init__(self):
        self.llm = get_llm_client()
        self.settings = get_settings()
        self.tracker = get_tracker()

    def generate_answer(self, question: str, context: str) -> str:
        """Generate answer strictly grounded in the supplied context."""
        if not context or not context.strip():
            return "Insufficient context in the provided documents to answer this question."

        messages = [
            {
                "role": "system",
                "content": (
                    "You are a specialized enterprise AI Invoice Auditor Assistant.\n"
                    "Answer the user's question using ONLY the provided invoice context and reports.\n"
                    "Always cite the relevant invoice number or document source for your facts.\n"
                    "If the provided context does not contain sufficient information to answer the question, state:\n"
                    "'Insufficient context in the provided documents to answer this question.'\n"
                    "Never invent invoice amounts, discrepancies, or audit findings."
                )
            },
            {
                "role": "user",
                "content": f"Retrieved Context:\n\"\"\"{context}\"\"\"\n\nUser Question: {question}"
            }
        ]

        answer = self.llm.generate_completion(
            model_alias=self.settings.litellm_model_rag,
            messages=messages,
            temperature=0.1,
            workflow_stage="rag_generation",
        )
        self.tracker.trace_event("generation_done", {"answer_length": len(answer)})
        return answer
