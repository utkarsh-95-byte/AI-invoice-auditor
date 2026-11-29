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
