"""Authoritative single-path invoice ingestion, deduplication, and background processing."""

import os
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from cache.redis_client import get_redis_manager
from observability.tracing import (
    get_current_correlation_id,
    get_current_trace_id,
    set_current_correlation_id,
    set_current_invoice_id,
    set_current_trace_id,
)
from orchestrator.graph.main_graph import invoice_graph
from orchestrator.persistence.repositories.invoice_repository import (
    IN_FLIGHT_STATUSES,
    InvoiceRepository,
)
from shared.config.settings import get_settings
from shared.utils.hash import calculate_file_checksum, calculate_sha256
from shared.utils.logger import get_logger

logger = get_logger("invoice_processor")


class InvoiceProcessor:
    """Coordinates single-path atomic deduplication and background LangGraph execution."""

    def __init__(self, max_workers: Optional[int] = None):
        self.settings = get_settings()
        self.repo = InvoiceRepository()
        self.redis = get_redis_manager()
        workers = max(1, max_workers if max_workers is not None else self.settings.invoice_worker_concurrency)
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="invoice-worker")
        self._lock = threading.Lock()
        self._futures: Dict[str, Future] = {}
        self._claimed_paths: Set[str] = set()
        self._watcher: Optional[Any] = None

    def register_watcher(self, watcher: Any) -> None:
        """Register active InvoiceWatcher so API uploads immediately mark paths as handled."""
        self._watcher = watcher

    def mark_path_claimed(self, file_path: str) -> None:
        """Mark a filesystem path as already claimed so watcher ignores it."""
        if not file_path:
            return
        resolved = str(Path(file_path).resolve())
        with self._lock:
            self._claimed_paths.add(file_path)
            self._claimed_paths.add(resolved)
        if self._watcher is not None and hasattr(self._watcher, "mark_file_seen"):
            self._watcher.mark_file_seen(file_path)

    def is_path_claimed(self, file_path: str) -> bool:
        """Check if a filesystem path has already been claimed by upload or watcher."""
        if not file_path:
            return False
        resolved = str(Path(file_path).resolve())
        with self._lock:
            return file_path in self._claimed_paths or resolved in self._claimed_paths

    def _build_duplicate_response(self, existing: Dict[str, Any], source: str, checksum: str) -> Dict[str, Any]:
        existing_id = str(existing.get("invoice_id", ""))
        existing_status = existing.get("processing_status") or "COMPLETED"
        is_in_flight = existing_status in IN_FLIGHT_STATUSES
        response_status = existing_status if is_in_flight else "SKIPPED_DUPLICATE"

        logger.info(
            "Duplicate invoice prevented",
            extra={
                "extra_data": {
                    "event": "duplicate_prevented",
                    "source": source,
                    "file_checksum": checksum,
                    "existing_invoice_id": existing_id,
                    "existing_status": existing_status,
                }
            },
        )
        return {
            "invoice_id": existing_id,
            "job_id": existing_id,
            "thread_id": existing.get("thread_id"),
            "status": response_status,
            "processing_status": existing_status,
            "is_duplicate": True,
            "existing_invoice": existing,
            "recommendation": existing.get("recommendation"),
            "discrepancies": existing.get("discrepancies", []),
            "requires_human_review": existing_status == "AWAITING_REVIEW" or existing.get("recommendation") == "MANUAL_REVIEW",
            "message": (
                f"Invoice is already in progress (ID: {existing_id}, status: {existing_status})."
                if is_in_flight
                else f"Duplicate invoice detected (ID: {existing_id})."
            ),
        }

    def submit_upload(
        self,
        *,
        content: bytes,
        safe_filename: str,
        incoming_dir: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """
        Authoritative API upload entrypoint.
        Computes checksum, atomically claims in DB/Redis, writes file only if claimed,
        and enqueues background workflow without blocking the HTTP response.
        """
        target_dir = (incoming_dir or Path(self.settings.incoming_dir)).resolve()
        target_dir.mkdir(parents=True, exist_ok=True)

        checksum = calculate_sha256(content)
        candidate_id = str(uuid.uuid4())
        thread_id = f"thread-{candidate_id}"
        dest_path = (target_dir / f"{candidate_id[:8]}_{safe_filename}").resolve()
        if not str(dest_path).startswith(str(target_dir)):
            raise ValueError("Invalid destination path outside incoming directory.")

        claim_lock_key = f"lock:invoice:checksum:{checksum}"
        claim_token = uuid.uuid4().hex
        lock_acquired = self.redis.acquire_lock(claim_lock_key, claim_token, ttl_seconds=30)

        try:
            if not lock_acquired:
                existing = self.repo.get_by_checksum(checksum)
                if existing:
                    full_existing = self.repo.get_invoice(existing["invoice_id"]) or existing
                    return self._build_duplicate_response(full_existing, "api_upload", checksum)

            claimed, record = self.repo.claim_invoice_for_processing(
                invoice_id=candidate_id,
                file_path=str(dest_path),
                file_checksum=checksum,
                thread_id=thread_id,
                allow_retry_failed=True,
            )

            if not claimed:
                return self._build_duplicate_response(record, "api_upload", checksum)

            actual_invoice_id = str(record["invoice_id"])
            actual_thread_id = record.get("thread_id") or thread_id

            # Write atomically via .tmp file so watcher never reads partial bytes,
            # and mark path claimed before rename so watcher skips it completely.
            self.mark_path_claimed(str(dest_path))
            tmp_path = target_dir / f".{actual_invoice_id[:8]}_{uuid.uuid4().hex[:6]}.tmp"
            with open(tmp_path, "wb") as f:
                f.write(content)
            os.replace(tmp_path, dest_path)

            self._enqueue_job(
                invoice_id=actual_invoice_id,
                file_path=str(dest_path),
                file_checksum=checksum,
                thread_id=actual_thread_id,
                source="api_upload",
                trace_id=get_current_trace_id(),
                correlation_id=get_current_correlation_id(),
            )

            logger.info(
                "Invoice upload queued for background processing",
                extra={
                    "extra_data": {
                        "event": "invoice_queued",
                        "source": "api_upload",
                        "invoice_id": actual_invoice_id,
                        "thread_id": actual_thread_id,
                        "file_checksum": checksum,
                        "status": "QUEUED",
                    }
                },
            )
            return {
                "invoice_id": actual_invoice_id,
                "job_id": actual_invoice_id,
                "thread_id": actual_thread_id,
                "status": "QUEUED",
                "processing_status": "QUEUED",
                "is_duplicate": False,
                "message": "Invoice accepted and queued for background processing.",
            }
        finally:
            if lock_acquired:
                self.redis.release_lock(claim_lock_key, claim_token)

    def submit_file(self, file_path: str, source: str = "watcher") -> Dict[str, Any]:
        """
        Authoritative filesystem ingestion entrypoint (used by InvoiceWatcher).
        Performs the exact same atomic deduplication and single background queue submission.
        """
        if self.is_path_claimed(file_path):
            return {"is_duplicate": True, "status": "SKIPPED_DUPLICATE", "skipped_claimed_path": True}

        existing_by_path = self.repo.get_by_file_path(file_path)
        if existing_by_path:
            self.mark_path_claimed(file_path)
            return self._build_duplicate_response(existing_by_path, source, existing_by_path.get("file_checksum", ""))

        if not os.path.isfile(file_path):
            return {"is_duplicate": False, "status": "SKIPPED_MISSING"}

        checksum = calculate_file_checksum(file_path)
        candidate_id = str(uuid.uuid4())
        thread_id = f"thread-{candidate_id}"

        claim_lock_key = f"lock:invoice:checksum:{checksum}"
        claim_token = uuid.uuid4().hex
        lock_acquired = self.redis.acquire_lock(claim_lock_key, claim_token, ttl_seconds=30)

        try:
            if not lock_acquired:
                existing = self.repo.get_by_checksum(checksum)
                if existing:
                    self.mark_path_claimed(file_path)
                    full_existing = self.repo.get_invoice(existing["invoice_id"]) or existing
                    return self._build_duplicate_response(full_existing, source, checksum)

            # Watcher must NOT automatically retry FAILED files every 5s poll
            claimed, record = self.repo.claim_invoice_for_processing(
                invoice_id=candidate_id,
                file_path=file_path,
                file_checksum=checksum,
                thread_id=thread_id,
                allow_retry_failed=False,
            )

            self.mark_path_claimed(file_path)

            if not claimed:
                return self._build_duplicate_response(record, source, checksum)

            actual_invoice_id = str(record["invoice_id"])
            actual_thread_id = record.get("thread_id") or thread_id

            self._enqueue_job(
                invoice_id=actual_invoice_id,
                file_path=file_path,
                file_checksum=checksum,
                thread_id=actual_thread_id,
                source=source,
                trace_id=uuid.uuid4().hex,
                correlation_id=actual_invoice_id,
            )

            logger.info(
                "Detected invoice file queued for background processing",
                extra={
                    "extra_data": {
                        "event": "invoice_queued",
                        "source": source,
                        "invoice_id": actual_invoice_id,
                        "thread_id": actual_thread_id,
                        "file_checksum": checksum,
                        "status": "QUEUED",
                    }
                },
            )
            return {
                "invoice_id": actual_invoice_id,
                "job_id": actual_invoice_id,
                "thread_id": actual_thread_id,
                "status": "QUEUED",
                "processing_status": "QUEUED",
                "is_duplicate": False,
            }
        finally:
            if lock_acquired:
                self.redis.release_lock(claim_lock_key, claim_token)

    def _enqueue_job(
        self,
        *,
        invoice_id: str,
        file_path: str,
        file_checksum: str,
        thread_id: str,
        source: str,
        trace_id: Optional[str] = None,
        correlation_id: Optional[str] = None,
    ) -> Future:
        with self._lock:
            existing_future = self._futures.get(invoice_id)
            if existing_future is not None and not existing_future.done():
                return existing_future
            future = self._executor.submit(
                self._process_job,
                invoice_id=invoice_id,
                file_path=file_path,
                file_checksum=file_checksum,
                thread_id=thread_id,
                source=source,
                trace_id=trace_id or uuid.uuid4().hex,
                correlation_id=correlation_id or invoice_id,
            )
            self._futures[invoice_id] = future
            return future

    def _process_job(
        self,
        *,
        invoice_id: str,
        file_path: str,
        file_checksum: str,
        thread_id: str,
        source: str,
        trace_id: str,
        correlation_id: str,
    ) -> Dict[str, Any]:
        """Execute LangGraph invoice workflow in background worker with lock, status updates, and error recovery."""
        set_current_trace_id(trace_id)
        set_current_correlation_id(correlation_id)
        set_current_invoice_id(invoice_id)

        run_lock_key = f"lock:invoice:run:{invoice_id}"
        run_token = uuid.uuid4().hex
        if not self.redis.acquire_lock(run_lock_key, run_token, ttl_seconds=self.settings.invoice_lock_ttl_seconds):
            logger.info(
                "Skipping duplicate background execution; worker lock already active",
                extra={"extra_data": {"invoice_id": invoice_id, "thread_id": thread_id, "source": source}},
            )
            return {"invoice_id": invoice_id, "status": "PROCESSING"}

        start_time = time.monotonic()
        try:
            self.repo.update_processing_status(invoice_id, "PROCESSING", clear_error=True)
            logger.info(
                "Background invoice processing started",
                extra={
                    "extra_data": {
                        "event": "job_started",
                        "invoice_id": invoice_id,
                        "thread_id": thread_id,
                        "source": source,
                        "file_checksum": file_checksum,
                        "status": "PROCESSING",
                    }
                },
            )

            initial_state = {
                "invoice_id": invoice_id,
                "file_path": file_path,
                "file_checksum": file_checksum,
                "thread_id": thread_id,
                "trace_id": trace_id,
                "processing_status": "PROCESSING",
            }
            config = {"configurable": {"thread_id": thread_id}}
            final_state = invoice_graph.invoke(initial_state, config=config)

            duration_ms = round((time.monotonic() - start_time) * 1000, 2)
            final_status = final_state.get("processing_status") or "COMPLETED"
            if final_state.get("requires_human_review") or final_status == "AWAITING_REVIEW":
                final_status = "AWAITING_REVIEW"
                self.repo.update_processing_status(invoice_id, "AWAITING_REVIEW")

            logger.info(
                "Background invoice processing finished",
                extra={
                    "extra_data": {
                        "event": "job_finished",
                        "invoice_id": invoice_id,
                        "thread_id": thread_id,
                        "source": source,
                        "status": final_status,
                        "recommendation": final_state.get("recommendation"),
                        "duration_ms": duration_ms,
                    }
                },
            )
            return final_state
        except Exception as exc:
            duration_ms = round((time.monotonic() - start_time) * 1000, 2)
            logger.error(
                f"Background invoice processing failed: {exc}",
                extra={
                    "extra_data": {
                        "event": "job_failed",
                        "invoice_id": invoice_id,
                        "thread_id": thread_id,
                        "source": source,
                        "status": "FAILED",
                        "duration_ms": duration_ms,
                        "error": str(exc),
                    }
                },
            )
            self.repo.mark_failed(invoice_id, str(exc))
            return {"invoice_id": invoice_id, "processing_status": "FAILED", "error_message": str(exc)}
        finally:
            self.redis.release_lock(run_lock_key, run_token)
            with self._lock:
                self._futures.pop(invoice_id, None)

    def has_active_job(self, invoice_id: str) -> bool:
        """Return True if invoice_id has an active worker future or distributed run lock."""
        with self._lock:
            fut = self._futures.get(invoice_id)
            if fut is not None and not fut.done():
                return True
        return self.redis.is_locked(f"lock:invoice:run:{invoice_id}")

    def recover_interrupted_jobs(self) -> List[str]:
        """
        Recover invoices left in non-terminal in-flight statuses after an unexpected restart.
        Re-enqueues jobs whose source files exist and marks missing-file jobs as FAILED.
        """
        recovered_ids: List[str] = []
        interrupted = self.repo.list_interrupted_invoices()
        for inv in interrupted:
            invoice_id = str(inv.get("invoice_id", ""))
            if not invoice_id or self.has_active_job(invoice_id):
                continue

            file_path = inv.get("file_path") or ""
            checksum = inv.get("file_checksum") or ""
            thread_id = inv.get("thread_id") or f"thread-{invoice_id}"

            if file_path and os.path.isfile(file_path):
                self.mark_path_claimed(file_path)
                self.repo.update_processing_status(invoice_id, "QUEUED", clear_error=True)
                self._enqueue_job(
                    invoice_id=invoice_id,
                    file_path=file_path,
                    file_checksum=checksum or calculate_file_checksum(file_path),
                    thread_id=thread_id,
                    source="startup_recovery",
                    trace_id=uuid.uuid4().hex,
                    correlation_id=invoice_id,
                )
                recovered_ids.append(invoice_id)
                logger.warning(
                    "Recovered interrupted invoice job on startup",
                    extra={
                        "extra_data": {
                            "event": "job_recovered",
                            "invoice_id": invoice_id,
                            "previous_status": inv.get("processing_status"),
                            "thread_id": thread_id,
                        }
                    },
                )
            else:
                self.repo.mark_failed(
                    invoice_id,
                    "Processing interrupted by service restart; source document unavailable for recovery.",
                )
                logger.warning(
                    "Marked interrupted invoice as FAILED (source file missing)",
                    extra={
                        "extra_data": {
                            "event": "job_recovery_failed",
                            "invoice_id": invoice_id,
                            "previous_status": inv.get("processing_status"),
                        }
                    },
                )
        return recovered_ids

    def reconcile_if_stale(self, invoice_id: str) -> Optional[Dict[str, Any]]:
        """
        Check whether an in-flight invoice has exceeded the processing timeout without
        an active worker and transition it to FAILED so callers never wait forever.
        """
        inv = self.repo.get_invoice(invoice_id)
        if not inv:
            return None

        status_val = inv.get("processing_status")
        if status_val not in IN_FLIGHT_STATUSES:
            return inv

        if self.has_active_job(str(inv.get("invoice_id", invoice_id))):
            return inv

        updated_raw = inv.get("updated_at") or inv.get("processed_at")
        if not updated_raw:
            return inv

        try:
            updated_dt = datetime.fromisoformat(str(updated_raw).replace("Z", "+00:00"))
            if updated_dt.tzinfo is None:
                updated_dt = updated_dt.replace(tzinfo=timezone.utc)
            age_seconds = (datetime.now(timezone.utc) - updated_dt).total_seconds()
        except Exception:
            return inv

        if age_seconds >= max(1, self.settings.invoice_processing_timeout_seconds):
            msg = f"Processing timed out or worker was interrupted after {int(age_seconds)}s without active execution."
            logger.warning(
                "Marking stale interrupted invoice as FAILED",
                extra={
                    "extra_data": {
                        "event": "stale_job_failed",
                        "invoice_id": invoice_id,
                        "age_seconds": round(age_seconds, 2),
                        "previous_status": status_val,
                    }
                },
            )
            self.repo.mark_failed(invoice_id, msg)
            return self.repo.get_invoice(invoice_id)

        return inv

    def wait_for_idle(self, timeout: Optional[float] = None) -> None:
        """Wait for currently queued background futures (primarily for tests)."""
        with self._lock:
            pending = list(self._futures.values())
        for fut in pending:
            fut.result(timeout=timeout)

    def shutdown(self, wait: bool = False) -> None:
        """Shutdown background worker executor gracefully."""
        self._executor.shutdown(wait=wait, cancel_futures=not wait)


_processor: Optional[InvoiceProcessor] = None
_processor_lock = threading.Lock()


def get_invoice_processor() -> InvoiceProcessor:
    global _processor
    if _processor is None:
        with _processor_lock:
            if _processor is None:
                _processor = InvoiceProcessor()
    return _processor


def reset_invoice_processor() -> None:
    """Reset singleton processor (for unit tests)."""
    global _processor
    with _processor_lock:
        if _processor is not None:
            _processor.shutdown(wait=False)
            _processor = None
