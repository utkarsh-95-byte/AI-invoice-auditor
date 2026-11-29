"""Filesystem watcher background service monitoring incoming directory."""

import os
import threading
import time
import uuid
from collections import deque

from orchestrator.graph.main_graph import invoice_graph
from shared.config.settings import get_settings
from shared.utils.logger import get_logger

logger = get_logger("invoice_watcher")
settings = get_settings()


class InvoiceWatcher:
    """Monitors INCOMING_DIR for newly placed invoices and triggers workflow."""

    def __init__(self, watch_dir: str = None, interval_seconds: int = 5):
        self.watch_dir = watch_dir or settings.incoming_dir
        self.interval = interval_seconds
        self._running = False
        self._thread = None
        self._processed_order = deque(maxlen=5000)
        self._processed_files = set()

    def start(self):
        """Start directory polling in a background thread."""
        os.makedirs(self.watch_dir, exist_ok=True)
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        logger.info(f"Invoice watcher started monitoring: {self.watch_dir}")

    def stop(self):
        """Stop background watcher."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
            logger.info("Invoice watcher stopped.")

    def _run(self):
        while self._running:
            try:
                if os.path.exists(self.watch_dir):
                    for filename in os.listdir(self.watch_dir):
                        file_path = os.path.join(self.watch_dir, filename)
                        if os.path.isfile(file_path) and file_path not in self._processed_files:
                            # Avoid temporary hidden files
                            if filename.startswith(".") or filename.endswith(".tmp"):
                                continue

                            logger.info(f"Watcher detected new invoice file: {filename}")
                            if len(self._processed_order) == self._processed_order.maxlen:
                                oldest = self._processed_order.popleft()
                                self._processed_files.discard(oldest)
                            self._processed_order.append(file_path)
                            self._processed_files.add(file_path)
                            self._trigger_workflow(file_path)
            except Exception as e:
                logger.error(f"Watcher poll error: {e}")
            time.sleep(self.interval)

    def _trigger_workflow(self, file_path: str):
        """Trigger LangGraph workflow for detected invoice."""
        invoice_id = str(uuid.uuid4())
        thread_id = f"watcher-thread-{invoice_id}"
        state = {
            "invoice_id": invoice_id,
            "file_path": file_path,
            "thread_id": thread_id,
            "processing_status": "QUEUED"
        }
        try:
            config = {"configurable": {"thread_id": thread_id}}
            invoice_graph.invoke(state, config=config)
            logger.info(f"Watcher processed invoice {invoice_id} for file {os.path.basename(file_path)}")
        except Exception as e:
            logger.error(f"Error processing watched invoice {file_path}: {e}")
