"""TrustLedger timeline and local adapters."""

from __future__ import annotations

import logging

from app.core.logging_config import RedactingFilter
from app.repositories.dynamodb_repo import DynamoRepository
from app.repositories.factory import build_repository
from app.services.storage import LocalObjectStore


class FakeTable:
    def __init__(self):
        self.calls = []

    def query(self, **kwargs):
        self.calls.append(kwargs)
        return {"Items": []}

    def get_item(self, **kwargs):
        self.calls.append(kwargs)
        return {}


def test_trust_ledger_keeps_historical_events_and_unlinked_notice(client):
    response = client.get("/api/v1/trust-ledger")
    assert response.status_code == 200
    body = response.json()
    rows = body["data"]
    assert len(rows) == 4
    assert all(item["event_time_context"] == "historical" for item in rows)
    assert all(item["provenance"]["classification"] == "synthetic_demo" for item in rows)
    assert all(item["source_url"] is None for item in rows)
    assert all("historical notice" in item["current_status_implication"] for item in rows)
    assert not any(item["event_type"] == "enforcement_notice" for item in rows)

    unlinked = client.get("/api/v1/trust-ledger", params={"link_status": "unlinked"})
    unlinked_rows = unlinked.json()["data"]
    assert len(unlinked_rows) == 1
    assert unlinked_rows[0]["manufacturer_id"] is None
    assert "does not identify" in unlinked_rows[0]["link_explanation"]

    current = client.get("/api/v1/trust-ledger", params={"event_time_context": "current"})
    assert current.json()["data"] == []
    assert current.json()["meta"]["total"] == 0

    linked = client.get("/api/v1/trust-ledger", params={"manufacturer_id": "mfr_syn_001"})
    assert {item["event_id"] for item in linked.json()["data"]} == {"evt_syn_001", "evt_syn_002"}


def test_memory_factory_and_dynamodb_query_shape(tmp_path):
    from app.config import Settings

    settings = Settings(data_backend="memory", local_data_dir=str(tmp_path))
    repo = build_repository(settings)
    assert len(repo.list_manufacturers()) == 5

    table = FakeTable()
    dynamo = DynamoRepository(table)
    assert dynamo.list_manufacturers() == []
    assert dynamo.get_manufacturer("mfr_syn_001") is None
    assert dynamo.dataset_meta["official_bis_records"] is False
    assert "IndexName" not in table.calls[0]
    assert table.calls[1]["Key"] == {"PK": "MANUFACTURER", "SK": "mfr_syn_001"}


def test_local_store_rejects_path_traversal(tmp_path):
    store = LocalObjectStore(tmp_path)
    store.put_text("documents/example.txt", "synthetic")
    assert store.get_bytes("documents/example.txt") == b"synthetic"
    try:
        store.put_text("../escape.txt", "nope")
        raised = False
    except ValueError:
        raised = True
    assert raised is True
    assert not (tmp_path.parent / "escape.txt").exists()


def test_log_filter_redacts_access_keys():
    record = logging.LogRecord(
        name="app",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="aws_secret_access_key=supersecretvalue",
        args=(),
        exc_info=None,
    )
    assert RedactingFilter().filter(record) is True
    assert "supersecretvalue" not in record.getMessage()
    assert "[redacted]" in record.getMessage()
