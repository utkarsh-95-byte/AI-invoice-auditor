"""Regression tests for async upload, atomic deduplication, watcher/API race prevention, recovery, and frontend timeouts."""

import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
import requests
from fastapi.testclient import TestClient

import orchestrator.main as main_mod
import orchestrator.persistence.repositories.invoice_repository as repo_mod
import orchestrator.services.invoice_processor as proc_mod
from orchestrator.persistence.repositories.invoice_repository import InvoiceRepository
from orchestrator.services.invoice_processor import InvoiceProcessor, reset_invoice_processor
from orchestrator.watcher import InvoiceWatcher
from shared.utils.http import HttpClient, SimpleResponse
from streamlit_ui.api_client import OrchestratorAPIClient


@pytest.fixture(autouse=True)
def _clean_async_state(monkeypatch, tmp_path):
    """Isolate in-memory repository, processor singleton, and incoming directory per test."""
    def _clear_mem():
        with repo_mod._IN_MEMORY_LOCK:
            repo_mod.IN_MEMORY_INVOICES.clear()
            repo_mod.IN_MEMORY_CHECKSUMS.clear()
            repo_mod.IN_MEMORY_FEEDBACK.clear()
            repo_mod.IN_MEMORY_DISCREPANCIES.clear()
            repo_mod.IN_MEMORY_REPORTS.clear()

    reset_invoice_processor()
    _clear_mem()

    monkeypatch.setattr(main_mod.settings, "api_auth_key", None)
    monkeypatch.setattr(main_mod.settings, "rate_limit_rpm", 1000)
    incoming = tmp_path / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(proc_mod, "_processor", None)
    yield incoming
    reset_invoice_processor()
    _clear_mem()


def _make_sample_pdf_bytes(tag: str = "1") -> bytes:
    return (
        f"INVOICE NUMBER: INV-ASYNC-{tag}\n"
        "DATE: 2024-01-15\n"
        "VENDOR: Acme Industrial Supplies\n"
        "PURCHASE ORDER: PO-2024-001\n"
        "LINE ITEMS:\n"
        "SKU-1001 Heavy Duty Pallet Rack 4.0 250.00 1000.00\n"
        "TOTAL AMOUNT: $1000.00\n"
    ).encode("utf-8")


def test_async_upload_returns_promptly_even_during_slow_translation(monkeypatch, _clean_async_state):
    """POST /invoices/upload must return 202 immediately even when translation takes significant time."""
    import orchestrator.api.invoices as inv_api

    incoming_dir = _clean_async_state
    monkeypatch.setattr(inv_api.settings, "incoming_dir", str(incoming_dir))

    processor = InvoiceProcessor(max_workers=2)
    monkeypatch.setattr(proc_mod, "_processor", processor)
    monkeypatch.setattr(inv_api, "get_invoice_processor", lambda: processor)

    started = threading.Event()
    release_translation = threading.Event()

    def slow_graph_invoke(state, config=None):
        started.set()
        release_translation.wait(timeout=5.0)
        processor.repo.save_invoice({
            "invoice_id": state["invoice_id"],
            "file_path": state["file_path"],
            "file_checksum": state["file_checksum"],
            "thread_id": state["thread_id"],
            "invoice_number": "INV-SLOW-001",
            "validation_status": "PASSED",
            "recommendation": "APPROVE",
            "processing_status": "COMPLETED",
        })
        return {
            **state,
            "recommendation": "APPROVE",
            "requires_human_review": False,
            "processing_status": "COMPLETED",
        }

    client = TestClient(main_mod.app)
    with patch.object(proc_mod.invoice_graph, "invoke", side_effect=slow_graph_invoke):
        t0 = time.monotonic()
        resp = client.post(
            "/invoices/upload",
            files={"file": ("slow_invoice.pdf", _make_sample_pdf_bytes("slow"), "application/pdf")},
        )
        elapsed = time.monotonic() - t0

        assert resp.status_code == 202
        assert elapsed < 1.5
        body = resp.json()
        assert body["status"] == "QUEUED"
        assert body["is_duplicate"] is False
        assert body["invoice_id"] == body["job_id"]
        assert started.wait(timeout=2.0)

        # While still running, status endpoint reports active state without blocking
        st_resp = client.get(f"/invoices/{body['invoice_id']}/status")
        assert st_resp.status_code == 200
        assert st_resp.json()["processing_status"] in ("QUEUED", "PROCESSING")

        # Unblock slow translation and verify completion
        release_translation.set()
        processor.wait_for_idle(timeout=5.0)

        done_resp = client.get(f"/invoices/{body['invoice_id']}/status")
        assert done_resp.status_code == 200
        assert done_resp.json()["processing_status"] == "COMPLETED"
        assert done_resp.json()["recommendation"] == "APPROVE"


def test_concurrent_duplicate_uploads_execute_workflow_only_once(monkeypatch, _clean_async_state):
    """Concurrent identical uploads must atomically deduplicate and invoke the workflow once."""
    import orchestrator.api.invoices as inv_api

    incoming_dir = _clean_async_state
    monkeypatch.setattr(inv_api.settings, "incoming_dir", str(incoming_dir))

    processor = InvoiceProcessor(max_workers=4)
    monkeypatch.setattr(proc_mod, "_processor", processor)
    monkeypatch.setattr(inv_api, "get_invoice_processor", lambda: processor)

    invoke_count = {"n": 0}
    count_lock = threading.Lock()
    release_run = threading.Event()

    def mocked_invoke(state, config=None):
        with count_lock:
            invoke_count["n"] += 1
        release_run.wait(timeout=5.0)
        processor.repo.save_invoice({
            "invoice_id": state["invoice_id"],
            "file_path": state["file_path"],
            "file_checksum": state["file_checksum"],
            "thread_id": state["thread_id"],
            "validation_status": "PASSED",
            "recommendation": "APPROVE",
            "processing_status": "COMPLETED",
        })
        return {**state, "processing_status": "COMPLETED", "recommendation": "APPROVE"}

    payload = _make_sample_pdf_bytes("concurrent")
    num_threads = 5
    barrier = threading.Barrier(num_threads)
    results = []
    res_lock = threading.Lock()

    def _upload_worker():
        local_client = TestClient(main_mod.app)
        barrier.wait()
        r = local_client.post(
            "/invoices/upload",
            files={"file": ("dup.pdf", payload, "application/pdf")},
        )
        with res_lock:
            results.append((r.status_code, r.json()))

    with patch.object(proc_mod.invoice_graph, "invoke", side_effect=mocked_invoke):
        threads = [threading.Thread(target=_upload_worker) for _ in range(num_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5.0)

        release_run.set()
        processor.wait_for_idle(timeout=5.0)

    assert len(results) == num_threads
    accepted = [r for code, r in results if code == 202]
    duplicates = [r for code, r in results if code == 200]
    assert len(accepted) == 1
    assert len(duplicates) == num_threads - 1
    assert all(d["is_duplicate"] is True for d in duplicates)
    assert all(d["invoice_id"] == accepted[0]["invoice_id"] for d in duplicates)
    assert invoke_count["n"] == 1


def test_watcher_and_api_race_condition_prevented(monkeypatch, _clean_async_state):
    """InvoiceWatcher polling an API-uploaded file in incoming_dir must not trigger a second workflow."""
    import orchestrator.api.invoices as inv_api

    incoming_dir = _clean_async_state
    monkeypatch.setattr(inv_api.settings, "incoming_dir", str(incoming_dir))

    processor = InvoiceProcessor(max_workers=2)
    watcher = InvoiceWatcher(watch_dir=str(incoming_dir), interval_seconds=5)
    processor.register_watcher(watcher)
    monkeypatch.setattr(proc_mod, "_processor", processor)
    monkeypatch.setattr(inv_api, "get_invoice_processor", lambda: processor)

    invoke_count = {"n": 0}
    release_run = threading.Event()

    def slow_invoke(state, config=None):
        invoke_count["n"] += 1
        release_run.wait(timeout=5.0)
        processor.repo.save_invoice({
            "invoice_id": state["invoice_id"],
            "file_path": state["file_path"],
            "file_checksum": state["file_checksum"],
            "thread_id": state["thread_id"],
            "validation_status": "PASSED",
            "recommendation": "APPROVE",
            "processing_status": "COMPLETED",
        })
        return {**state, "processing_status": "COMPLETED", "recommendation": "APPROVE"}

    client = TestClient(main_mod.app)
    payload = _make_sample_pdf_bytes("race")

    with patch.object(proc_mod.invoice_graph, "invoke", side_effect=slow_invoke):
        up_resp = client.post(
            "/invoices/upload",
            files={"file": ("race.pdf", payload, "application/pdf")},
        )
        assert up_resp.status_code == 202
        inv_id = up_resp.json()["invoice_id"]

        # Simulate watcher polling immediately while upload job is still running
        watcher.poll_once()

        # Also simulate direct submit_file race (e.g. second copy of identical file dropped into incoming_dir)
        second_copy = incoming_dir / "manual_drop_same_content.pdf"
        second_copy.write_bytes(payload)
        watcher.poll_once()

        release_run.set()
        processor.wait_for_idle(timeout=5.0)

    assert invoke_count["n"] == 1
    inv = processor.repo.get_invoice(inv_id)
    assert inv["processing_status"] == "COMPLETED"


def test_http_client_does_not_amplify_timeouts_and_a2a_uses_safe_timeout():
    """HttpClient(retry_on_timeout=False) must fail fast on TimeoutError without retry amplification."""
    client = HttpClient(timeout=1.0, max_retries=3, backoff_base=0.001, retry_on_timeout=False)
    calls = {"n": 0}

    def raise_timeout(*args, **kwargs):
        calls["n"] += 1
        raise requests.exceptions.ReadTimeout("slow A2A translation")

    with patch("shared.utils.http.HAS_HTTPX", False), \
         patch("shared.utils.http.HAS_REQUESTS", True), \
         patch("shared.utils.http.requests.request", side_effect=raise_timeout):
        with pytest.raises(requests.exceptions.ReadTimeout):
            client.post("http://translation-agent:9001/tasks/send", json={"task_id": "t1"})

    assert calls["n"] == 1

    # Confirm A2A and MCP clients use timeouts > litellm_timeout_seconds and disable timeout retries
    from orchestrator.clients.a2a_client import A2AClient
    from orchestrator.clients.mcp_client import MCPClient

    a2a = A2AClient()
    mcp = MCPClient()
    with patch("orchestrator.clients.a2a_client.HttpClient") as mock_http:
        mock_http.return_value.__enter__.return_value.post.return_value = SimpleResponse(
            200, '{"status": "COMPLETED", "result": {"translated_text": "ok"}}'
        )
        a2a.send_task("translation-agent", "t-1", {"text": "hola"})
        _, kwargs = mock_http.call_args
        assert kwargs["timeout"] >= 90
        assert kwargs["retry_on_timeout"] is False

    with patch("orchestrator.clients.mcp_client.HttpClient") as mock_http:
        mock_http.return_value.__enter__.return_value.post.return_value = SimpleResponse(
            200, '{"content": [{"text": "{\\"ok\\": true}"}]}'
        )
        mcp.call_tool("document", "detect_document_type", {"file_path": "x.pdf"})
        _, kwargs = mock_http.call_args
        assert kwargs["timeout"] >= 60
        assert kwargs["retry_on_timeout"] is False


def test_background_failure_marking_and_retry_on_reupload(monkeypatch, _clean_async_state):
    """Failed background jobs must persist FAILED + error_message, allow API retry, and never be retried by watcher."""
    import orchestrator.api.invoices as inv_api

    incoming_dir = _clean_async_state
    monkeypatch.setattr(inv_api.settings, "incoming_dir", str(incoming_dir))

    processor = InvoiceProcessor(max_workers=2)
    monkeypatch.setattr(proc_mod, "_processor", processor)
    monkeypatch.setattr(inv_api, "get_invoice_processor", lambda: processor)

    client = TestClient(main_mod.app)
    payload = _make_sample_pdf_bytes("fail_recover")

    with patch.object(proc_mod.invoice_graph, "invoke", side_effect=RuntimeError("Upstream A2A timeout")):
        r1 = client.post("/invoices/upload", files={"file": ("broken.pdf", payload, "application/pdf")})
        assert r1.status_code == 202
        inv_id = r1.json()["invoice_id"]
        processor.wait_for_idle(timeout=5.0)

    st_failed = client.get(f"/invoices/{inv_id}/status").json()
    assert st_failed["processing_status"] == "FAILED"
    assert "Upstream A2A timeout" in (st_failed["error_message"] or "")

    # Watcher must not auto-retry failed files
    failed_copy = incoming_dir / "copy_broken.pdf"
    failed_copy.write_bytes(payload)
    watcher_res = processor.submit_file(str(failed_copy), source="watcher")
    assert watcher_res["is_duplicate"] is True

    # Manual re-upload retries the failed invoice cleanly
    def succeed_invoke(state, config=None):
        processor.repo.save_invoice({
            "invoice_id": state["invoice_id"],
            "file_path": state["file_path"],
            "file_checksum": state["file_checksum"],
            "thread_id": state["thread_id"],
            "validation_status": "PASSED",
            "recommendation": "APPROVE",
            "processing_status": "COMPLETED",
            "error_message": None,
        })
        return {**state, "processing_status": "COMPLETED", "recommendation": "APPROVE"}

    with patch.object(proc_mod.invoice_graph, "invoke", side_effect=succeed_invoke):
        r2 = client.post("/invoices/upload", files={"file": ("fixed.pdf", payload, "application/pdf")})
        assert r2.status_code == 202
        assert r2.json()["invoice_id"] == inv_id
        processor.wait_for_idle(timeout=5.0)

    st_ok = client.get(f"/invoices/{inv_id}/status").json()
    assert st_ok["processing_status"] == "COMPLETED"
    assert st_ok["error_message"] is None


def test_startup_interrupted_recovery_and_stale_reconciliation(monkeypatch, _clean_async_state):
    """Interrupted in-flight jobs must be recovered on startup or marked FAILED if stale/missing."""
    incoming_dir = _clean_async_state
    processor = InvoiceProcessor(max_workers=2)
    monkeypatch.setattr(proc_mod, "_processor", processor)

    # 1. Interrupted job with existing source file -> recovered and completed
    existing_file = incoming_dir / "recoverable.pdf"
    existing_file.write_bytes(_make_sample_pdf_bytes("recover"))
    id_recoverable = str(uuid.uuid4())
    processor.repo.claim_invoice_for_processing(
        invoice_id=id_recoverable,
        file_path=str(existing_file),
        file_checksum="chk-recoverable",
        thread_id=f"thread-{id_recoverable}",
    )
    processor.repo.update_processing_status(id_recoverable, "TRANSLATED")

    # 2. Interrupted job with missing source file -> marked FAILED
    id_missing = str(uuid.uuid4())
    processor.repo.claim_invoice_for_processing(
        invoice_id=id_missing,
        file_path=str(incoming_dir / "deleted.pdf"),
        file_checksum="chk-missing",
        thread_id=f"thread-{id_missing}",
    )
    processor.repo.update_processing_status(id_missing, "PROCESSING")

    def recover_invoke(state, config=None):
        processor.repo.save_invoice({
            "invoice_id": state["invoice_id"],
            "file_path": state["file_path"],
            "file_checksum": state["file_checksum"],
            "thread_id": state["thread_id"],
            "validation_status": "PASSED",
            "recommendation": "APPROVE",
            "processing_status": "COMPLETED",
        })
        return {**state, "processing_status": "COMPLETED", "recommendation": "APPROVE"}

    with patch.object(proc_mod.invoice_graph, "invoke", side_effect=recover_invoke):
        recovered = processor.recover_interrupted_jobs()
        processor.wait_for_idle(timeout=5.0)

    assert id_recoverable in recovered
    assert processor.repo.get_invoice(id_recoverable)["processing_status"] == "COMPLETED"
    assert processor.repo.get_invoice(id_missing)["processing_status"] == "FAILED"

    # 3. Stale job reconciliation when updated_at exceeds processing timeout without active lock
    id_stale = str(uuid.uuid4())
    processor.repo.claim_invoice_for_processing(
        invoice_id=id_stale,
        file_path=str(incoming_dir / "stale.pdf"),
        file_checksum="chk-stale",
        thread_id=f"thread-{id_stale}",
    )
    with repo_mod._IN_MEMORY_LOCK:
        repo_mod.IN_MEMORY_INVOICES[id_stale]["updated_at"] = (
            datetime.now(timezone.utc) - timedelta(seconds=600)
        ).isoformat()
    monkeypatch.setattr(processor.settings, "invoice_processing_timeout_seconds", 60)

    reconciled = processor.reconcile_if_stale(id_stale)
    assert reconciled["processing_status"] == "FAILED"
    assert "timed out or worker was interrupted" in reconciled["error_message"]


def test_feedback_blocked_while_in_flight_and_allowed_after_hitl_pause(monkeypatch, _clean_async_state):
    """HITL feedback returns 409 while background processing is in-flight and succeeds once AWAITING_REVIEW."""
    import orchestrator.api.invoices as inv_api

    incoming_dir = _clean_async_state
    monkeypatch.setattr(inv_api.settings, "incoming_dir", str(incoming_dir))

    processor = InvoiceProcessor(max_workers=1)
    monkeypatch.setattr(proc_mod, "_processor", processor)
    monkeypatch.setattr(inv_api, "get_invoice_processor", lambda: processor)

    inv_id = str(uuid.uuid4())
    processor.repo.claim_invoice_for_processing(
        invoice_id=inv_id,
        file_path=str(incoming_dir / "hitl.pdf"),
        file_checksum="chk-hitl",
        thread_id=f"thread-{inv_id}",
    )
    client = TestClient(main_mod.app)

    # While QUEUED, feedback submission must be rejected with 409 Conflict
    r_conflict = client.post(
        "/feedback/submit",
        json={"invoice_id": inv_id, "action": "APPROVE", "corrections": {}},
    )
    assert r_conflict.status_code == 409

    # Once workflow reaches AWAITING_REVIEW, feedback submission succeeds
    processor.repo.save_invoice({
        "invoice_id": inv_id,
        "file_path": str(incoming_dir / "hitl.pdf"),
        "file_checksum": "chk-hitl",
        "thread_id": f"thread-{inv_id}",
        "invoice_number": "INV-HITL-1",
        "validation_status": "REVIEW",
        "recommendation": "MANUAL_REVIEW",
        "processing_status": "AWAITING_REVIEW",
    })
    r_ok = client.post(
        "/feedback/submit",
        json={"invoice_id": inv_id, "action": "APPROVE", "corrections": {}, "comments": "Verified"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["status"] == "COMPLETED"


def test_frontend_api_client_async_polling_and_timeout_handling():
    """Streamlit OrchestratorAPIClient handles 202 Accepted, stage polling, failures, and timeouts gracefully."""
    api = OrchestratorAPIClient(base_url="http://orchestrator:8000", api_key="k")

    # 1. 202 Accepted upload
    mock_202 = SimpleResponse(202, '{"invoice_id": "inv-1", "status": "QUEUED", "is_duplicate": false}')
    with patch("streamlit_ui.api_client.requests.post", return_value=mock_202):
        up = api.upload_invoice(b"pdf-bytes", "inv.pdf")
        assert up["invoice_id"] == "inv-1"
        assert up["status"] == "QUEUED"

    # 2. ReadTimeout during upload returns structured timeout error instead of raising
    with patch("streamlit_ui.api_client.requests.post", side_effect=requests.exceptions.ReadTimeout("timed out")):
        up_timeout = api.upload_invoice(b"pdf-bytes", "inv.pdf")
        assert up_timeout["timed_out"] is True
        assert "timed out" in up_timeout["error"].lower()

    # 3. Polling tolerates transient timeout, tracks stages, and returns full invoice on completion
    poll_responses = [
        requests.exceptions.ReadTimeout("transient"),
        SimpleResponse(200, '{"invoice_id": "inv-1", "processing_status": "TRANSLATED"}'),
        SimpleResponse(200, '{"invoice_id": "inv-1", "processing_status": "COMPLETED", "recommendation": "APPROVE"}'),
    ]
    full_invoice_resp = SimpleResponse(
        200,
        '{"invoice_id": "inv-1", "processing_status": "COMPLETED", "recommendation": "APPROVE", "discrepancies": []}',
    )
    seen_stages = []

    def fake_get(url, **kwargs):
        if url.endswith("/status"):
            nxt = poll_responses.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt
        return full_invoice_resp

    with patch("streamlit_ui.api_client.requests.get", side_effect=fake_get):
        result = api.poll_invoice_until_complete(
            "inv-1",
            timeout_seconds=10.0,
            poll_interval=0.01,
            on_status=lambda s: seen_stages.append(s["processing_status"]),
        )
        assert seen_stages == ["TRANSLATED", "COMPLETED"]
        assert result["processing_status"] == "COMPLETED"
        assert result["recommendation"] == "APPROVE"

    # 4. Polling returns TIMEOUT payload cleanly if deadline expires
    still_running = SimpleResponse(200, '{"invoice_id": "inv-2", "processing_status": "TRANSLATED"}')
    with patch("streamlit_ui.api_client.requests.get", return_value=still_running):
        timeout_res = api.poll_invoice_until_complete("inv-2", timeout_seconds=0.05, poll_interval=0.01)
        assert timeout_res["timed_out"] is True
        assert timeout_res["processing_status"] == "TIMEOUT"


def test_monitor_node_ignores_own_preclaimed_record(monkeypatch, tmp_path):
    """monitor_node must not treat its own pre-claimed QUEUED row as a duplicate."""
    from orchestrator.graph.nodes import monitor_node

    sample = tmp_path / "own.pdf"
    sample.write_bytes(_make_sample_pdf_bytes("own"))
    repo = InvoiceRepository()
    inv_id = str(uuid.uuid4())

    from shared.utils.hash import calculate_file_checksum
    chk = calculate_file_checksum(str(sample))
    repo.claim_invoice_for_processing(
        invoice_id=inv_id,
        file_path=str(sample),
        file_checksum=chk,
        thread_id=f"thread-{inv_id}",
    )

    out = monitor_node({"invoice_id": inv_id, "file_path": str(sample), "thread_id": f"thread-{inv_id}"})
    assert out["is_duplicate"] is False
    assert out["processing_status"] == "MONITORED"
