"""Integration tests for PostgreSQL, Redis, and Qdrant service containers.

These tests require live PostgreSQL, Redis, and Qdrant instances (provided by
GitHub Actions `services:` in CI or Docker Compose locally) and use synthetic
data with deterministic cleanup. No live LLM/Gemini API calls are made.
"""

import time
import uuid

import pytest
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

from cache.redis_client import RedisManager
from orchestrator.persistence.database import DatabaseManager
from orchestrator.persistence.repositories.invoice_repository import InvoiceRepository
from shared.config.settings import get_settings, reset_settings_cache

pytestmark = pytest.mark.integration


def _wait_for(check_fn, timeout_seconds: int = 20, interval: float = 1.0, label: str = "service") -> None:
    """Poll check_fn until it returns truthy or raise TimeoutError."""
    deadline = time.monotonic() + timeout_seconds
    last_exc = None
    while time.monotonic() < deadline:
        try:
            if check_fn():
                return
        except Exception as exc:
            last_exc = exc
        time.sleep(interval)
    raise TimeoutError(f"Timed out waiting for {label} readiness ({last_exc})")


def test_postgres_schema_and_repository_roundtrip():
    """Verify PostgreSQL schemas exist and InvoiceRepository persists & reads real rows."""
    reset_settings_cache()
    db = DatabaseManager()
    _wait_for(db.check_connection, label="PostgreSQL")

    with db.get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT schema_name FROM information_schema.schemata "
                "WHERE schema_name IN ('erp', 'audit', 'langgraph')"
            )
            schemas = {row[0] for row in cur.fetchall()}
    assert {"erp", "audit", "langgraph"}.issubset(schemas)

    repo = InvoiceRepository()
    inv_id = str(uuid.uuid4())
    checksum = f"ci-integ-{inv_id}"

    try:
        saved_id = repo.save_invoice(
            {
                "invoice_id": inv_id,
                "file_checksum": checksum,
                "file_path": "/tmp/ci-synthetic-invoice.pdf",
                "invoice_number": f"INV-CI-{inv_id[:8]}",
                "vendor_name": "CI Synthetic Vendor",
                "po_number": "PO-2024-001",
                "total_amount": 1250.0,
                "currency": "USD",
                "validation_status": "PASSED",
                "recommendation": "APPROVE",
                "processing_status": "COMPLETED",
            }
        )
        assert saved_id == inv_id

        fetched = repo.get_by_checksum(checksum)
        assert fetched is not None
        assert fetched["invoice_id"] == inv_id
        assert fetched["recommendation"] == "APPROVE"
    finally:
        with db.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM audit.invoice_audit WHERE invoice_id = %s", (inv_id,))


def test_postgres_atomic_claim_deduplication_and_status_lifecycle():
    """Verify PostgreSQL ON CONFLICT(file_checksum) atomically prevents concurrent duplicate claims."""
    reset_settings_cache()
    db = DatabaseManager()
    _wait_for(db.check_connection, label="PostgreSQL")

    repo = InvoiceRepository()
    inv_id_1 = str(uuid.uuid4())
    inv_id_2 = str(uuid.uuid4())
    checksum = f"ci-atomic-{inv_id_1}"

    try:
        claimed_1, rec_1 = repo.claim_invoice_for_processing(
            invoice_id=inv_id_1,
            file_path="/tmp/ci-atomic-1.pdf",
            file_checksum=checksum,
            thread_id=f"thread-{inv_id_1}",
        )
        assert claimed_1 is True
        assert rec_1["invoice_id"] == inv_id_1
        assert rec_1["processing_status"] == "QUEUED"

        # Second claim with same checksum must be rejected atomically
        claimed_2, rec_2 = repo.claim_invoice_for_processing(
            invoice_id=inv_id_2,
            file_path="/tmp/ci-atomic-2.pdf",
            file_checksum=checksum,
            thread_id=f"thread-{inv_id_2}",
        )
        assert claimed_2 is False
        assert rec_2["invoice_id"] == inv_id_1

        assert repo.update_processing_status(inv_id_1, "TRANSLATED") is True
        interrupted = repo.list_interrupted_invoices()
        assert any(row["invoice_id"] == inv_id_1 for row in interrupted)

        assert repo.mark_failed(inv_id_1, "Simulated failure") is True
        failed_row = repo.get_invoice(inv_id_1)
        assert failed_row["processing_status"] == "FAILED"
        assert failed_row["error_message"] == "Simulated failure"

        # Failed invoice can be reclaimed when allow_retry_failed=True
        claimed_retry, rec_retry = repo.claim_invoice_for_processing(
            invoice_id=str(uuid.uuid4()),
            file_path="/tmp/ci-atomic-retry.pdf",
            file_checksum=checksum,
            thread_id=f"thread-retry-{inv_id_1}",
            allow_retry_failed=True,
        )
        assert claimed_retry is True
        assert rec_retry["invoice_id"] == inv_id_1
        assert rec_retry["processing_status"] == "QUEUED"
    finally:
        with db.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM audit.invoice_audit WHERE file_checksum = %s", (checksum,))


def test_redis_distributed_lock_roundtrip():
    """Verify Redis atomic SET NX EX lock acquisition and token-checked release."""
    reset_settings_cache()
    mgr = RedisManager()
    if not mgr._is_connected:
        pytest.skip("Redis not connected")

    lock_key = f"ci:integ:lock:{uuid.uuid4().hex}"
    try:
        assert mgr.acquire_lock(lock_key, "token-a", ttl_seconds=30) is True
        assert mgr.acquire_lock(lock_key, "token-b", ttl_seconds=30) is False
        assert mgr.is_locked(lock_key) is True
        assert mgr.release_lock(lock_key, "token-b") is False
        assert mgr.release_lock(lock_key, "token-a") is True
        assert mgr.is_locked(lock_key) is False
    finally:
        mgr.delete(lock_key)


def test_redis_cache_roundtrip():
    """Verify Redis connectivity and set/get/delete lifecycle."""
    reset_settings_cache()
    mgr_holder = {}

    def _connect_redis():
        mgr = RedisManager()
        if mgr._is_connected:
            mgr_holder["mgr"] = mgr
            return True
        return False

    _wait_for(_connect_redis, label="Redis")
    mgr = mgr_holder["mgr"]

    key = f"ci:integ:test:{uuid.uuid4().hex}"
    try:
        assert mgr.set(key, "synthetic-cached-value", ex=60) is True
        assert mgr.get(key) == "synthetic-cached-value"
    finally:
        mgr.delete(key)
        assert mgr.get(key) is None


def test_qdrant_collection_upsert_and_search():
    """Verify Qdrant connectivity, collection creation, vector upsert, search, and cleanup."""
    reset_settings_cache()
    settings = get_settings()
    client = QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port, timeout=15)

    _wait_for(lambda: client.get_collections() is not None, label="Qdrant")

    collection_name = f"ci_test_{uuid.uuid4().hex[:12]}"
    try:
        client.create_collection(
            collection_name=collection_name,
            vectors_config=VectorParams(size=8, distance=Distance.COSINE),
        )
        point_id = str(uuid.uuid4())
        client.upsert(
            collection_name=collection_name,
            points=[
                PointStruct(
                    id=point_id,
                    vector=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8],
                    payload={"invoice_number": "INV-CI-VEC-001"},
                )
            ],
        )
        hits = client.query_points(
            collection_name=collection_name,
            query=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8],
            limit=1,
        )
        assert len(hits.points) == 1
        assert hits.points[0].payload["invoice_number"] == "INV-CI-VEC-001"
    finally:
        client.delete_collection(collection_name=collection_name)
