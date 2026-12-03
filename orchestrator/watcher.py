"""Filesystem watcher background service monitoring incoming directory."""

import os
import threading
import time
from collections import deque
from pathlib import Path

from orchestrator.services.invoice_processor import get_invoice_processor
from shared.config.settings import get_settings
from shared.utils.logger import get_logger

logger = get_logger("invoice_watcher")
settings = get_settings()


class InvoiceWatcher:
    """Monitors INCOMING_DIR for newly placed invoices and delegates to the authoritative processor."""

    def __init__(self, watch_dir: str = None, interval_seconds: int = 5):
        self.watch_dir = watch_dir or settings.incoming_dir
        self.interval = interval_seconds
        self._running = False
        self._thread = None
        self._seen_lock = threading.Lock()
        self._processed_order = deque(maxlen=5000)
        self._processed_files = set()

    def mark_file_seen(self, file_path: str) -> None:
        """Record a path as already seen so watcher polling skips it."""
        if not file_path:
            return
        resolved = str(Path(file_path).resolve())
        with self._seen_lock:
            for p in (file_path, resolved):
                if p not in self._processed_files:
                    if len(self._processed_order) == self._processed_order.maxlen:
                        oldest = self._processed_order.popleft()
                        self._processed_files.discard(oldest)
                    self._processed_order.append(p)
                    self._processed_files.add(p)

    def _is_file_seen(self, file_path: str) -> bool:
        resolved = str(Path(file_path).resolve())
        with self._seen_lock:
            return file_path in self._processed_files or resolved in self._processed_files

    def start(self):
        """Start directory polling in a background thread."""
        os.makedirs(self.watch_dir, exist_ok=True)
        get_invoice_processor().register_watcher(self)
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True, name="invoice-watcher")
        self._thread.start()
        logger.info(f"Invoice watcher started monitoring: {self.watch_dir}")

    def stop(self):
        """Stop background watcher."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
            logger.info("Invoice watcher stopped.")

    def poll_once(self) -> None:
        """Scan watch_dir once and submit unseen files through the authoritative processor."""
        if not os.path.exists(self.watch_dir):
            return

        processor = get_invoice_processor()
        for filename in sorted(os.listdir(self.watch_dir)):
            if filename.startswith(".") or filename.endswith(".tmp"):
                continue

            file_path = os.path.join(self.watch_dir, filename)
            if not os.path.isfile(file_path):
                continue

            if self._is_file_seen(file_path) or processor.is_path_claimed(file_path):
                self.mark_file_seen(file_path)
                continue

            self.mark_file_seen(file_path)
            logger.info(f"Watcher detected new invoice file: {filename}")
            self._trigger_workflow(file_path)

    def _run(self):
        while self._running:
            try:
                self.poll_once()
            except Exception as e:
                logger.error(f"Watcher poll error: {e}")
            time.sleep(self.interval)

    def _trigger_workflow(self, file_path: str):
        """Submit detected invoice file through the authoritative InvoiceProcessor."""
        try:
            res = get_invoice_processor().submit_file(file_path, source="watcher")
            if res.get("is_duplicate"):
                logger.info(
                    f"Watcher skipped duplicate invoice for file {os.path.basename(file_path)}",
                    extra={"extra_data": {"invoice_id": res.get("invoice_id"), "status": res.get("status")}},
                )
            else:
                logger.info(
                    f"Watcher queued invoice {res.get('invoice_id')} for file {os.path.basename(file_path)}",
                    extra={"extra_data": {"invoice_id": res.get("invoice_id"), "status": res.get("status")}},
                )
        except Exception as e:
            logger.error(f"Error submitting watched invoice {file_path}: {e}")
