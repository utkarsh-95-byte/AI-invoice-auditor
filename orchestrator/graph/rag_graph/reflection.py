"""Agent 11: Reflection Agent."""

import json
from typing import Any, Dict

from llm.client import get_llm_client
from observability.langfuse import get_tracker
from shared.config.settings import get_settings
from shared.utils.logger import get_logger

logger = get_logger("reflection_agent")


class ReflectionAgent:
    """Evaluates generated answer based on RAG Triad (Relevance, Groundedness, Context Relevance)."""

    def __init__(self):
        self.llm = get_llm_client()
        self.settings = get_settings()
        self.tracker = get_tracker()

    def evaluate(self, question: str, context: str, answer: str) -> Dict[str, Any]:
        """Compute RAG Triad scores."""
        if "Insufficient context" in answer:
            return {
                "context_relevance": 0.5,
                "groundedness": 1.0,
                "answer_relevance": 0.8,
                "average_score": 0.76,
                "passed": True,
                "critique": "Safe fallback returned due to lack of evidence."
            }

        messages = [
            {
                "role": "system",
                "content": (
                    "You are an impartial RAG evaluator. Evaluate the generated answer based on the RAG Triad:\n"
                    "1. context_relevance (0.0 to 1.0): Does the context contain the facts needed to answer?\n"
                    "2. groundedness (0.0 to 1.0): Is the answer strictly supported by the context without hallucination?\n"
                    "3. answer_relevance (0.0 to 1.0): Does the answer directly answer the question?\n"
                    "Return ONLY a JSON object with keys: context_relevance, groundedness, answer_relevance, average_score, passed, critique."
                )
            },
            {
                "role": "user",
                "content": f"Question: {question}\nContext:\n{context}\nAnswer:\n{answer}"
            }
        ]

        resp = self.llm.generate_completion(
            model_alias=self.settings.litellm_model_evaluation,
            messages=messages,
            temperature=0.0,
            response_format={"type": "json_object"},
            workflow_stage="rag_evaluation",
        )

        try:
            # Extract JSON from response
            import re
            json_match = re.search(r"\{.*\}", resp, re.DOTALL)
            if json_match:
                scores = json.loads(json_match.group(0))
                avg = round(
                    (scores.get("context_relevance", 0.8) +
                     scores.get("groundedness", 0.8) +
                     scores.get("answer_relevance", 0.8)) / 3.0,
                    2
                )
                scores["average_score"] = avg
                scores["passed"] = avg >= self.settings.rag_score_threshold

                # Log scores to LangFuse
                self.tracker.log_score("rag_groundedness", scores.get("groundedness", 0.8))
                self.tracker.log_score("rag_answer_relevance", scores.get("answer_relevance", 0.8))
                self.tracker.log_score("rag_average_score", avg)

                return scores
        except Exception as e:
            logger.debug(f"Failed to parse reflection JSON: {e}")

        # Deterministic fallback evaluation based on keyword overlap
        q_words = set(question.lower().split())
        a_words = set(answer.lower().split())
        c_words = set(context.lower().split())

        relevance = min(1.0, len(q_words.intersection(a_words)) / max(1, len(q_words)) + 0.5)
        groundedness = min(1.0, len(a_words.intersection(c_words)) / max(1, len(a_words)) + 0.3)
        context_rel = 0.85
        avg = round((relevance + groundedness + context_rel) / 3.0, 2)

        return {
            "context_relevance": context_rel,
            "groundedness": groundedness,
            "answer_relevance": relevance,
            "average_score": avg,
            "passed": avg >= self.settings.rag_score_threshold,
            "critique": "Heuristic validation applied."
        }
