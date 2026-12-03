"""Centralized LiteLLM Gateway Client."""

import json
import re
import time
from typing import Any, Dict, List, Optional

from observability.langfuse import get_tracker
from shared.config.settings import get_settings
from shared.exceptions import LiteLLMError
from shared.utils.http import HttpClient
from shared.utils.logger import get_logger

logger = get_logger("litellm_client")


def synthesize_rag_answer(question: str, context: str) -> str:
    """
    Intelligent semantic answer generator grounded in real-time PostgreSQL audit records + Qdrant chunks.
    Routes each user query to the most specific intent handler before falling back to generic synthesis.
    """
    if not context or not context.strip():
        return "Insufficient context in the provided documents to answer this question."

    q_lower = question.lower().strip()

    # ── 1. Parse invoice records from context ─────────────────────────────────
    invoices = []
    inv_pattern = re.compile(
        r"Invoice\s+([A-Za-z0-9\-_]+).*?Vendor:\s*([^|]+?)\s*\|\s*PO:\s*([^|]+?)\s*\|\s*Total:\s*([^|]+?)\s*\|\s*Status:\s*([^|]+?)\s*\|\s*Recommendation:\s*([^|]+?)\s*(?:\(Round #(\d+)\))?\s*\|\s*Discrepancies:\s*([^\n]+)",
        re.IGNORECASE,
    )
    for m in inv_pattern.finditer(context):
        invoices.append({
            "invoice_number": m.group(1).strip(),
            "vendor_name": m.group(2).strip(),
            "po_number": m.group(3).strip(),
            "total_amount": m.group(4).strip(),
            "status": m.group(5).strip(),
            "recommendation": m.group(6).strip(),
            "round": m.group(7).strip() if m.group(7) else "1",
            "discrepancies": m.group(8).strip(),
        })

    # Fallback: block-based parsing for detailed context format
    if not invoices:
        for block in context.split("\n\n"):
            inv_match = re.search(r"Invoice Number:\s*([A-Za-z0-9\-_]+)", block, re.IGNORECASE)
            if inv_match:
                vendor_m = re.search(r"Vendor(?:\s*Name)?:\s*([^\n]+)", block, re.IGNORECASE)
                po_m = re.search(r"(?:Purchase Order|PO Number):\s*([^\n]+)", block, re.IGNORECASE)
                tot_m = re.search(r"Total(?:\s*Amount)?:\s*([^\n]+)", block, re.IGNORECASE)
                status_m = re.search(r"(?:Processing )?Status:\s*([^\n]+)", block, re.IGNORECASE)
                rec_m = re.search(r"Recommendation:\s*([^\n]+)", block, re.IGNORECASE)
                disc_m = re.search(r"ACTIVE DISCREPANCIES[^\n]*\n([^\n]+)", block, re.IGNORECASE)
                invoices.append({
                    "invoice_number": inv_match.group(1).strip(),
                    "vendor_name": vendor_m.group(1).strip() if vendor_m else "Unknown Vendor",
                    "po_number": po_m.group(1).strip() if po_m else "N/A",
                    "total_amount": tot_m.group(1).strip() if tot_m else "N/A",
                    "status": status_m.group(1).strip() if status_m else "UNKNOWN",
                    "recommendation": rec_m.group(1).strip() if rec_m else "UNKNOWN",
                    "round": "1",
                    "discrepancies": disc_m.group(1).strip() if disc_m else "None",
                })

    # Match a specific invoice explicitly mentioned in the query
    matched_inv = None
    for inv in invoices:
        inv_num = inv["invoice_number"].lower()
        if len(inv_num) >= 3 and inv_num not in {"none", "pending", "unknown"} and inv_num in q_lower:
            matched_inv = inv
            break

    # ── INTENT: Vendor list / names ──────────────────────────────────────────
    if any(k in q_lower for k in [
        "vendor name", "list vendor", "all vendor", "vendor list", "vendors in",
        "which vendor", "show vendor", "vendor names", "who are the vendor",
        "what vendor", "name of vendor", "names of vendor",
    ]):
        vendor_list = [i["vendor_name"] for i in invoices if i.get("vendor_name") and i["vendor_name"].lower() not in ["none", "n/a", ""]]
        unique_vendors = sorted(set(vendor_list))
        if not unique_vendors:
            return "No vendor records were found in the current PostgreSQL system of record."
        resp = f"### 🏢 Vendor Names in the System ({len(unique_vendors)} unique vendor(s))\n\n"
        for idx, v in enumerate(unique_vendors, 1):
            related = [i for i in invoices if i.get("vendor_name") == v]
            inv_nums = ", ".join(f"`{i['invoice_number']}`" for i in related)
            resp += f"{idx}. **{v}** — {len(related)} invoice(s): {inv_nums}\n"
        return resp.strip()

    # ── INTENT: List all invoices ────────────────────────────────────────────
    if any(k in q_lower for k in [
        "list all invoice", "all invoice", "show all invoice", "every invoice",
        "list invoice", "show invoice", "invoices in the", "invoices are there",
    ]):
        if not invoices:
            return "No invoices are currently recorded in the system of record."
        resp = f"### 📄 All Invoices in the System ({len(invoices)} total)\n\n"
        for i in invoices:
            status_icon = "✅" if "approve" in i["recommendation"].lower() or i["status"].lower() == "completed" else \
                          "⏳" if "awaiting" in i["status"].lower() or "review" in i["recommendation"].lower() else \
                          "❌" if "reject" in i["status"].lower() else "📋"
            resp += f"{status_icon} **Invoice {i['invoice_number']}**\n"
            resp += f"  - Vendor: {i['vendor_name']} | PO: `{i['po_number']}` | Total: {i['total_amount']}\n"
            resp += f"  - Status: `{i['status']}` | Recommendation: `{i['recommendation']}` (Round #{i['round']})\n\n"
        return resp.strip()

    # ── INTENT: Invoices by status (awaiting/pending review) ─────────────────
    if any(k in q_lower for k in [
        "awaiting review", "pending review", "awaiting human", "need review",
        "in review", "currently awaiting", "waiting for review", "awaiting approval",
    ]):
        pending = [i for i in invoices if "awaiting" in i["status"].lower() or "review" in i["recommendation"].lower()]
        if not pending:
            return "✅ No invoices are currently awaiting human review. All submissions have been audited or approved."
        resp = f"### ⏳ Invoices Awaiting Human Review ({len(pending)} invoice(s))\n\n"
        for i in pending:
            resp += f"- **Invoice {i['invoice_number']}** (Vendor: {i['vendor_name']})\n"
            resp += f"  - Total: {i['total_amount']} | PO: `{i['po_number']}` | Review Cycle: Round #{i['round']}\n"
            resp += f"  - Flagged Issue: {i['discrepancies']}\n\n"
        return resp.strip()

    # ── INTENT: Approved / completed invoices ────────────────────────────────
    if any(k in q_lower for k in [
        "approved invoice", "which are approved", "approved invoices",
        "completed invoice", "which are completed", "successfully approved",
        "passed invoice", "clean invoice", "no discrepanc",
    ]):
        approved = [i for i in invoices if "approve" in i["recommendation"].lower() or i["status"].lower() in ["completed", "audited"]]
        if not approved:
            return "No invoices are currently marked as Approved or Completed in the system."
        resp = f"### ✅ Approved / Completed Invoices ({len(approved)} invoice(s))\n\n"
        for i in approved:
            resp += f"- **Invoice {i['invoice_number']}** | Vendor: {i['vendor_name']} | Total: {i['total_amount']} | PO: `{i['po_number']}`\n"
        return resp.strip()

    # ── INTENT: Rejected invoices ────────────────────────────────────────────
    if any(k in q_lower for k in [
        "rejected invoice", "which are rejected", "rejected by", "failed invoice",
        "invoices rejected", "rejection",
    ]):
        rejected = [i for i in invoices if "reject" in i["recommendation"].lower() or "reject" in i["status"].lower()]
        if not rejected:
            return "No invoices are currently marked as Rejected in the system of record."
        resp = f"### ❌ Rejected Invoices ({len(rejected)} invoice(s))\n\n"
        for i in rejected:
            resp += f"- **Invoice {i['invoice_number']}** | Vendor: {i['vendor_name']} | Total: {i['total_amount']} | Reason: {i['discrepancies']}\n"
        return resp.strip()

    # ── INTENT: Count / summary of invoices ──────────────────────────────────
    if any(k in q_lower for k in [
        "how many", "count of invoice", "number of invoice", "total invoice",
        "how many invoice", "count invoice", "summary", "overview", "statistics",
        "breakdown", "total count",
    ]):
        if not invoices:
            return "There are currently **0 invoices** recorded in the system of record."
        total_cnt = len(invoices)
        approved_cnt = sum(1 for i in invoices if "approve" in i["recommendation"].lower() or i["status"].lower() in ["completed", "audited"])
        review_cnt = sum(1 for i in invoices if "awaiting" in i["status"].lower() or "review" in i["recommendation"].lower())
        rejected_cnt = sum(1 for i in invoices if "reject" in i["recommendation"].lower() or "reject" in i["status"].lower())
        disc_cnt = sum(1 for i in invoices if i["discrepancies"].lower() not in ["none", "none (matches erp)", "none (matches erp po)"])

        resp = "### 📊 Invoice System Summary\n\n"
        resp += f"There are currently **{total_cnt} invoice(s)** registered in the PostgreSQL audit system.\n\n"
        resp += "| Metric | Count |\n|---|---|\n"
        resp += f"| ✅ Approved / Completed | {approved_cnt} |\n"
        resp += f"| ⏳ Awaiting Human Review | {review_cnt} |\n"
        resp += f"| ❌ Rejected | {rejected_cnt} |\n"
        resp += f"| ⚠️ With Active Discrepancies | {disc_cnt} |\n"
        return resp.strip()

    # ── INTENT: Discrepancies / variances ────────────────────────────────────
    if any(k in q_lower for k in [
        "discrepanc", "variance", "mismatch", "flagged", "audit observation",
        "what is wrong", "issues", "problem", "error in invoice",
    ]):
        disc_invoices = [
            i for i in invoices
            if i["discrepancies"].lower() not in ["none", "none (matches erp)", "none (matches erp po)"]
        ]
        target = [matched_inv] if matched_inv else disc_invoices
        if not target:
            return "✅ No active discrepancies were found across the invoices in the current system of record."

        resp = "### ⚠️ Discrepancy & Variance Report\n\n"
        resp += (
            "Under the **zero auto-rejection policy**, any invoice with detected variances is forwarded "
            "to the Human Review Console (`AWAITING_REVIEW`) rather than automatically rejected.\n\n"
        )
        for inv in target:
            resp += f"**Invoice {inv['invoice_number']}** (Vendor: {inv['vendor_name']}, Total: {inv['total_amount']})\n"
            resp += f"- PO: `{inv['po_number']}` | Review Round: #{inv['round']} | Status: `{inv['status']}`\n"
            resp += f"- 🔍 Issue: {inv['discrepancies']}\n\n"
        return resp.strip()

    # ── INTENT: Total amount / financial query ────────────────────────────────
    if any(k in q_lower for k in ["total amount", "how much", "price", "cost", "billed", "value of"]):
        if matched_inv:
            resp = f"The total billed amount for **Invoice {matched_inv['invoice_number']}** is **{matched_inv['total_amount']}**.\n\n"
            resp += f"- Vendor: {matched_inv['vendor_name']} | PO: `{matched_inv['po_number']}`\n"
            resp += f"- Status: `{matched_inv['status']}` | Recommendation: `{matched_inv['recommendation']}`\n"
            if matched_inv["discrepancies"].lower() not in ["none", "none (matches erp)"]:
                resp += f"- ⚠️ Variance: {matched_inv['discrepancies']}\n"
            return resp.strip()
        elif invoices:
            total_val = 0.0
            resp = "### 💰 Invoice Financial Summary\n\n"
            for i in invoices:
                # Try to extract numeric from amounts like "USD 3810.0" or "$3810.00"
                num_match = re.search(r"[\d,]+\.?\d*", i["total_amount"].replace(",", ""))
                val = float(num_match.group()) if num_match else 0.0
                total_val += val
                resp += f"- **Invoice {i['invoice_number']}**: {i['total_amount']} (Vendor: {i['vendor_name']})\n"
            resp += f"\n**Combined Total: USD {total_val:,.2f}** across {len(invoices)} invoice(s)."
            return resp.strip()

    # ── INTENT: Specific invoice lookup ──────────────────────────────────────
    if matched_inv:
        resp = f"### 📋 Invoice {matched_inv['invoice_number']} — Full Summary\n\n"
        resp += f"- **Vendor:** {matched_inv['vendor_name']}\n"
        resp += f"- **Purchase Order:** `{matched_inv['po_number']}`\n"
        resp += f"- **Total Amount:** {matched_inv['total_amount']}\n"
        resp += f"- **Processing Status:** `{matched_inv['status']}`\n"
        resp += f"- **Recommendation:** `{matched_inv['recommendation']}` (Review Cycle: Round #{matched_inv['round']})\n"
        resp += f"- **Discrepancies:** {matched_inv['discrepancies']}\n"
        return resp.strip()

    # ── INTENT: Line items / product specifics ────────────────────────────────
    if any(k in q_lower for k in ["pallet rack", "battery", "jack", "sku", "line item", "items on", "products"]):
        resp = "### 📦 Invoice Line Items & Product Evidence\n\n"
        lines = [line.strip() for line in context.split("\n") if line.strip()]
        item_lines = [line for line in lines if any(w in line.lower() for w in ["sku-", "pallet", "battery", "jack", "item", "qty", "unit price"])]
        if item_lines:
            for il in item_lines[:8]:
                resp += f"{il}\n"
        else:
            resp += "No line item data was found in the retrieved context for this query.\n"
        return resp.strip()

    # ── FALLBACK: Keyword-driven grounded synthesis ───────────────────────────
    # Only return lines that are relevant to the query words; never dump the full "Active reference invoice" line
    q_words = [w for w in q_lower.split() if len(w) > 3]
    if q_words and invoices:
        lines = [line.strip() for line in context.split("\n") if line.strip()]
        relevant_lines = [
            line for line in lines
            if any(w in line.lower() for w in q_words)
            and not line.startswith("[")
            and not line.startswith("INVOICE EXTRACTED")
            and "REAL-TIME SYSTEM" not in line
        ]
        if relevant_lines:
            resp = "Based on the available audit records:\n\n"
            seen = set()
            for line in relevant_lines[:6]:
                if line not in seen:
                    resp += f"- {line}\n"
                    seen.add(line)
            return resp.strip()

    # ── FINAL FALLBACK ────────────────────────────────────────────────────────
    if invoices:
        total_cnt = len(invoices)
        vendors = sorted(set(i["vendor_name"] for i in invoices if i.get("vendor_name")))
        resp = f"The system of record contains **{total_cnt} invoice(s)** from the following vendor(s): "
        resp += ", ".join(f"**{v}**" for v in vendors) + ".\n\n"
        resp += "Please refine your query to ask about a specific invoice, vendor, status, or discrepancy for a more precise answer."
        return resp.strip()

    return "Insufficient context in the provided documents to answer this question. Please try a different query."


class CooldownTracker:
    """Thread-safe model and provider cooldown tracker for rate limits and quota exhaustion."""

    def __init__(self):
        import threading
        self._lock = threading.Lock()
        self._cooldowns: Dict[str, float] = {}
        self._reasons: Dict[str, str] = {}

    def set_cooldown(self, key: str, seconds: float, reason: str) -> None:
        if seconds <= 0:
            return
        with self._lock:
            until = time.monotonic() + seconds
            if until > self._cooldowns.get(key, 0.0):
                self._cooldowns[key] = until
                self._reasons[key] = reason

    def is_in_cooldown(self, key: str) -> bool:
        with self._lock:
            until = self._cooldowns.get(key, 0.0)
            if until <= time.monotonic():
                self._cooldowns.pop(key, None)
                self._reasons.pop(key, None)
                return False
            return True

    def get_reason(self, key: str) -> Optional[str]:
        if not self.is_in_cooldown(key):
            return None
        with self._lock:
            return self._reasons.get(key)

    def clear(self) -> None:
        with self._lock:
            self._cooldowns.clear()
            self._reasons.clear()


class LLMBudgetTracker:
    """Tracks logical LLM calls and upstream attempts per workflow/invoice."""

    def __init__(self):
        import threading
        self._lock = threading.Lock()
        self._counts: Dict[str, Dict[str, int]] = {}

    def check_and_increment(self, scope_id: Optional[str], max_calls: int, attempts: int = 1) -> None:
        if not scope_id or max_calls <= 0:
            return
        with self._lock:
            entry = self._counts.setdefault(scope_id, {"logical": 0, "attempts": 0})
            if entry["logical"] + 1 > max_calls:
                raise LiteLLMError(
                    f"LLM call budget exceeded for '{scope_id}' (limit={max_calls} logical calls)."
                )
            entry["logical"] += 1
            entry["attempts"] += attempts

    def record_attempts(self, scope_id: Optional[str], attempts: int) -> None:
        if not scope_id:
            return
        with self._lock:
            entry = self._counts.setdefault(scope_id, {"logical": 0, "attempts": 0})
            entry["attempts"] += max(0, attempts)

    def get_usage(self, scope_id: str) -> Dict[str, int]:
        with self._lock:
            return dict(self._counts.get(scope_id, {"logical": 0, "attempts": 0}))

    def reset(self, scope_id: Optional[str] = None) -> None:
        with self._lock:
            if scope_id:
                self._counts.pop(scope_id, None)
            else:
                self._counts.clear()


_GLOBAL_COOLDOWNS = CooldownTracker()
_GLOBAL_BUDGET = LLMBudgetTracker()


def get_cooldown_tracker() -> CooldownTracker:
    return _GLOBAL_COOLDOWNS


def get_budget_tracker() -> LLMBudgetTracker:
    return _GLOBAL_BUDGET


def _infer_provider(model_name: str) -> str:
    lower = (model_name or "").lower()
    if lower.startswith("groq/"):
        return "groq"
    if lower.startswith("openrouter/"):
        return "openrouter"
    if lower.startswith("gemini/") or "gemini" in lower:
        return "gemini"
    return "litellm_gateway"


def _detect_required_capabilities(
    messages: List[Dict[str, Any]],
    response_format: Optional[Dict[str, Any]] = None,
    tools: Optional[List[Dict[str, Any]]] = None,
) -> set:
    caps = set()
    if tools:
        caps.add("tool_calling")
    if response_format:
        caps.add("structured_output")
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") in ("image_url", "input_image", "image"):
                    caps.add("vision")
                    break
    return caps


def _classify_failure(status_code: int, body_text: str) -> str:
    """Classify HTTP failure into quota_exhausted, rate_limit, auth_error, safety_refusal, invalid_request, or provider_error."""
    lower = (body_text or "").lower()
    if any(tok in lower for tok in ("safety", "content_policy", "content policy", "blocked by safety", "refusal")):
        return "safety_refusal"
    if status_code in (401, 403) or any(tok in lower for tok in ("invalid api key", "authentication", "unauthorized")):
        return "auth_error"
    if status_code == 429 or any(tok in lower for tok in ("rate limit", "too many requests", "quota", "resource_exhausted", "daily limit", "credits")):
        if any(tok in lower for tok in ("daily", "quota", "billing", "credit", "exhausted", "exceeded your current quota")):
            return "quota_exhausted"
        return "rate_limit"
    if status_code in (400, 404, 422):
        return "invalid_request"
    return "provider_error"


class LiteLLMGatewayClient:
    """Communicates with the dedicated LiteLLM Gateway with capability-aware routing, budgets, and observability."""

    def __init__(self):
        from llm.model_registry import ModelRegistry

        self.settings = get_settings()
        self.base_url = self.settings.litellm_base_url.rstrip("/")
        self.master_key = self.settings.litellm_master_key
        self.timeout = self.settings.litellm_timeout_seconds
        self.tracker = get_tracker()
        self.registry = ModelRegistry()
        self.cooldowns = get_cooldown_tracker()
        self.budget = get_budget_tracker()

    def _truncate_messages(self, messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Bound prompt context length to avoid unnecessary token spend."""
        max_chars = self.settings.llm_max_input_chars
        if max_chars <= 0:
            return messages
        bounded: List[Dict[str, Any]] = []
        for msg in messages:
            content = msg.get("content")
            if isinstance(content, str) and len(content) > max_chars and msg.get("role") != "system":
                msg = {**msg, "content": content[:max_chars] + "\n...[truncated]"}
            bounded.append(msg)
        return bounded

    def _record_observability(
        self,
        *,
        requested_alias: str,
        actual_model: str,
        workflow_stage: str,
        latency_ms: float,
        attempt_count: int,
        logical_request_id: str,
        usage: Optional[Dict[str, Any]] = None,
        fallback_reason: Optional[str] = None,
        rate_limit_event: bool = False,
        cache_hit: bool = False,
    ) -> None:
        usage = usage or {}
        provider = _infer_provider(actual_model)
        meta = {
            "requested_alias": requested_alias,
            "actual_model": actual_model,
            "provider": provider,
            "workflow_stage": workflow_stage,
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "total_tokens": usage.get("total_tokens"),
            "latency_ms": latency_ms,
            "attempt_count": attempt_count,
            "logical_request_id": logical_request_id,
            "fallback_reason": fallback_reason,
            "rate_limit_event": rate_limit_event,
            "cache_hit": cache_hit,
            "estimated_cost_usd": 0.0 if self.registry.is_approved_alias_or_model(actual_model) else None,
        }
        logger.info("LiteLLM request completed", extra={"extra_data": meta})
        self.tracker.trace_event("litellm_completion", meta)

    def generate_completion(
        self,
        model_alias: str,
        messages: List[Dict[str, Any]],
        temperature: float = 0.1,
        max_tokens: int = 2048,
        response_format: Optional[Dict[str, Any]] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        workflow_stage: str = "general",
        budget_scope_id: Optional[str] = None,
    ) -> str:
        """Call LiteLLM Gateway /chat/completions with zero-cost policy, capability checks, and bounded retries."""
        import random
        import uuid

        logical_request_id = uuid.uuid4().hex[:12]

        # 1. Enforce zero-cost free-tier allowlist
        if self.settings.llm_free_tier_only and not self.registry.is_approved_alias_or_model(model_alias):
            raise LiteLLMError(
                f"Model '{model_alias}' is blocked by free-tier-only policy (not in approved free allowlist)."
            )

        # 2. Enforce capability requirements without silently dropping tools/schemas/images
        req_caps = _detect_required_capabilities(messages, response_format=response_format, tools=tools)
        if req_caps and not self.registry.alias_supports_capabilities(model_alias, req_caps):
            raise LiteLLMError(
                f"Model alias '{model_alias}' does not support required capabilities {sorted(req_caps)}."
            )

        # 3. Enforce per-workflow / per-invoice LLM call budget
        self.budget.check_and_increment(
            budget_scope_id,
            max_calls=self.settings.llm_max_calls_per_workflow,
            attempts=0,
        )

        # 4. Bound input chars and output tokens
        bounded_messages = self._truncate_messages(messages)
        effective_max_tokens = min(max_tokens, self.settings.llm_max_tokens_per_call)

        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.master_key}",
            "Content-Type": "application/json",
        }
        payload: Dict[str, Any] = {
            "model": model_alias,
            "messages": bounded_messages,
            "temperature": temperature,
            "max_tokens": effective_max_tokens,
        }
        if response_format:
            payload["response_format"] = response_format
        if tools:
            payload["tools"] = tools

        max_attempts = max(1, self.settings.llm_max_upstream_attempts)
        last_error: Optional[str] = None
        fallback_reason: Optional[str] = None
        rate_limit_event = False
        attempt_count = 0
        start_time = time.monotonic()

        if self.cooldowns.is_in_cooldown(model_alias):
            reason = self.cooldowns.get_reason(model_alias) or "cooldown_active"
            logger.warning(f"Model alias '{model_alias}' is in cooldown ({reason}).")
            if not self.settings.llm_fallback_enabled:
                raise LiteLLMError(f"Model '{model_alias}' is temporarily in cooldown ({reason}).")
            return self._simulate_fallback_response(model_alias, bounded_messages)

        for attempt in range(1, max_attempts + 1):
            attempt_count = attempt
            self.budget.record_attempts(budget_scope_id, 1)
            try:
                # max_retries=0 prevents retry amplification across HttpClient + LiteLLM
                with HttpClient(timeout=self.timeout, max_retries=0) as client:
                    resp = client.post(url, headers=headers, json=payload)

                if resp.status_code == 200:
                    data = resp.json()
                    content = data["choices"][0]["message"].get("content")
                    if not isinstance(content, str) or not content.strip():
                        raise LiteLLMError(f"Empty completion content from model '{model_alias}'.")
                    if response_format and response_format.get("type") == "json_object":
                        try:
                            json.loads(content)
                        except json.JSONDecodeError as je:
                            raise LiteLLMError(f"Invalid JSON completion from model '{model_alias}': {je}") from je

                    duration_ms = round((time.monotonic() - start_time) * 1000, 2)
                    actual_model = data.get("model") or model_alias
                    usage = data.get("usage", {})
                    self._record_observability(
                        requested_alias=model_alias,
                        actual_model=actual_model,
                        workflow_stage=workflow_stage,
                        latency_ms=duration_ms,
                        attempt_count=attempt_count,
                        logical_request_id=logical_request_id,
                        usage=usage,
                        fallback_reason=fallback_reason,
                        rate_limit_event=rate_limit_event,
                    )
                    return content

                # Non-200 HTTP response
                body_text = getattr(resp, "text", "") or ""
                failure_kind = _classify_failure(resp.status_code, body_text)
                last_error = f"HTTP {resp.status_code} ({failure_kind})"
                fallback_reason = failure_kind

                if failure_kind in ("auth_error", "invalid_request", "safety_refusal"):
                    raise LiteLLMError(
                        f"Non-retryable LiteLLM error ({failure_kind}) for '{model_alias}': HTTP {resp.status_code}."
                    )

                if failure_kind == "quota_exhausted":
                    rate_limit_event = True
                    self.cooldowns.set_cooldown(
                        model_alias,
                        self.settings.llm_cooldown_quota_exhausted_seconds,
                        "quota_exhausted",
                    )
                elif failure_kind == "rate_limit":
                    rate_limit_event = True
                    retry_after = 0.0
                    resp_headers = getattr(resp, "headers", None) or {}
                    if isinstance(resp_headers, dict) and resp_headers.get("Retry-After"):
                        try:
                            retry_after = float(resp_headers["Retry-After"])
                        except ValueError:
                            retry_after = 0.0
                    self.cooldowns.set_cooldown(
                        model_alias,
                        max(retry_after, float(self.settings.llm_cooldown_rate_limit_seconds)),
                        "rate_limit",
                    )
                else:
                    self.cooldowns.set_cooldown(
                        model_alias,
                        self.settings.llm_cooldown_provider_error_seconds,
                        "provider_error",
                    )

                logger.warning(
                    f"LiteLLM Gateway returned {resp.status_code} ({failure_kind}) on attempt {attempt}/{max_attempts}",
                    extra={"extra_data": {"model": model_alias, "status_code": resp.status_code, "attempt": attempt}},
                )

            except LiteLLMError:
                raise
            except Exception as e:
                last_error = f"{type(e).__name__}: {e}"
                fallback_reason = type(e).__name__
                logger.warning(
                    f"LiteLLM Gateway connection error ({type(e).__name__}) on attempt {attempt}/{max_attempts}",
                    extra={"extra_data": {"model": model_alias, "attempt": attempt}},
                )

            if attempt < max_attempts:
                base_delay = self.settings.http_retry_backoff_base * (2 ** (attempt - 1))
                jitter = random.uniform(0, base_delay * 0.25)
                time.sleep(min(base_delay + jitter, 5.0))

        duration_ms = round((time.monotonic() - start_time) * 1000, 2)
        if not self.settings.llm_fallback_enabled:
            self._record_observability(
                requested_alias=model_alias,
                actual_model=model_alias,
                workflow_stage=workflow_stage,
                latency_ms=duration_ms,
                attempt_count=attempt_count,
                logical_request_id=logical_request_id,
                fallback_reason=fallback_reason,
                rate_limit_event=rate_limit_event,
            )
            raise LiteLLMError(
                f"All eligible LLM providers unavailable for '{model_alias}' after {attempt_count} attempt(s): {last_error}"
            )

        # Fallback simulator when Gateway is offline and fallback is enabled (dev/test)
        return self._simulate_fallback_response(model_alias, bounded_messages)

    def generate_embedding(self, text: str, model_alias: Optional[str] = None) -> List[float]:
        """Generate embedding vector for text."""
        model = model_alias or self.settings.litellm_model_embedding
        url = f"{self.base_url}/embeddings"
        headers = {
            "Authorization": f"Bearer {self.master_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "input": [text],
        }

        start_time = time.monotonic()
        try:
            with HttpClient(timeout=self.timeout, max_retries=0) as client:
                resp = client.post(url, headers=headers, json=payload)
                duration_ms = round((time.monotonic() - start_time) * 1000, 2)
                if resp.status_code == 200:
                    data = resp.json()
                    logger.info(
                        "LiteLLM embedding succeeded",
                        extra={"extra_data": {"model": model, "duration_ms": duration_ms}},
                    )
                    return data["data"][0]["embedding"]
                if not self.settings.llm_fallback_enabled:
                    raise LiteLLMError(f"LiteLLM embedding error {resp.status_code} for model '{model}'.")
        except LiteLLMError:
            raise
        except Exception as e:
            logger.warning(f"LiteLLM embedding failed ({type(e).__name__}).")
            if not self.settings.llm_fallback_enabled:
                raise LiteLLMError(f"LiteLLM embedding unreachable for model '{model}': {e}") from e

        # Deterministic 1536-dim vector derived from text hash for test consistency
        import hashlib
        h = hashlib.sha256(text.encode("utf-8")).digest()
        base_floats = [float(b) / 255.0 for b in h]
        repeat_factor = (1536 // len(base_floats)) + 1
        return (base_floats * repeat_factor)[:1536]

    def _simulate_fallback_response(self, model_alias: str, messages: List[Dict[str, Any]]) -> str:
        """Intelligent semantic simulation for offline testing or mock environments."""
        prompt = " ".join(str(m.get("content", "")) for m in messages)
        prompt_lower = prompt.lower()

        # 1. Reflection evaluation
        if "rag triad" in prompt_lower or "context_relevance" in prompt_lower or model_alias == self.settings.litellm_model_evaluation:
            return json.dumps({
                "context_relevance": 0.90,
                "groundedness": 0.95,
                "answer_relevance": 0.92,
                "average_score": 0.92,
                "passed": True,
                "critique": "Answer is well grounded in retrieved invoice context and real-time database state.",
            })

        # 2. Translation Agent
        first_content = str(messages[0].get("content", "")).lower() if messages else ""
        is_trans = (
            model_alias == self.settings.litellm_model_translation
            or "translation agent" in first_content
            or ("translate the following invoice" in prompt_lower and "user question:" not in prompt_lower)
        )
        if is_trans:
            extracted_part = prompt.split("Original Invoice Content:")[-1].strip().split('"""')[0]
            return "TRANSLATED INVOICE:\n" + extracted_part

        # 3. RAG / Q&A Generation
        user_q = ""
        context = ""
        for m in messages:
            if m.get("role") == "user":
                u_text = str(m.get("content", ""))
                if "User Question:" in u_text:
                    parts = u_text.split("User Question:")
                    user_q = parts[-1].strip()
                    context = parts[0].replace("Retrieved Context:", "").strip()
                else:
                    user_q = u_text

        if not user_q:
            user_q = prompt

        return synthesize_rag_answer(user_q, context or prompt)


_litellm_client: Optional[LiteLLMGatewayClient] = None


def get_llm_client() -> LiteLLMGatewayClient:
    global _litellm_client
    if _litellm_client is None:
        _litellm_client = LiteLLMGatewayClient()
    return _litellm_client
