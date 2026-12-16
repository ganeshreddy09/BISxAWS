"""CertiTrace search, ambiguity, and certification provenance."""

from __future__ import annotations

import json
from pathlib import Path


def test_seed_is_labelled_synthetic_and_has_no_official_hosts():
    seed = json.loads(Path("app/data/synthetic_seed.json").read_text(encoding="utf-8"))
    assert seed["dataset"]["classification"] == "synthetic_demo"
    assert seed["dataset"]["official_bis_records"] is False
    blob = json.dumps(seed).lower()
    assert "bis.gov.in" not in blob
    assert "manakonline.in" not in blob
    for group in ("certifications", "trust_events"):
        for record in seed[group]:
            assert record["provenance"]["classification"] == "synthetic_demo"
            assert record["provenance"]["source_url"] is None


def test_search_exact_and_ambiguous_names(client):
    exact = client.get("/api/v1/manufacturers", params={"q": "Nexus Demo Metals"})
    assert exact.status_code == 200
    rows = exact.json()["data"]
    assert len(rows) == 1
    assert rows[0]["manufacturer"]["manufacturer_id"] == "mfr_syn_001"
    assert rows[0]["ambiguous"] is False
    assert rows[0]["confidence"] >= 0.9
    assert "Normalized legal name" in rows[0]["match_explanation"]

    ambiguous = client.get("/api/v1/manufacturers", params={"q": "Apex Demo Industries"})
    assert ambiguous.status_code == 200
    matches = ambiguous.json()["data"]
    assert len(matches) == 2
    assert {item["manufacturer"]["city"] for item in matches} == {"Ahmedabad", "Ludhiana"}
    assert all(item["ambiguous"] is True for item in matches)
    assert all(item["confidence"] <= 0.58 for item in matches)
    assert "matches 2 manufacturers" in matches[0]["match_explanation"]


def test_manufacturer_pagination_and_detail(client):
    page = client.get("/api/v1/manufacturers", params={"page": 2, "page_size": 1})
    assert page.status_code == 200
    body = page.json()
    assert body["meta"]["total"] == 5
    assert body["data"][0]["manufacturer"]["manufacturer_id"] == "mfr_syn_003"

    missing = client.get("/api/v1/manufacturers/does-not-exist")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"

    detail = client.get("/api/v1/manufacturers/mfr_syn_001")
    assert detail.status_code == 200
    data = detail.json()["data"]
    identifiers = {item["identifier"] for item in data["certifications"]}
    assert "CM/L-1000001" in identifiers
    assert "CM/L-1000002" in identifiers
    expired = next(item for item in data["certifications"] if item["identifier"] == "CM/L-1000002")
    assert expired["record_status"] == "historical"
    assert expired["lifecycle_status"] == "expired"
    assert expired["lifecycle_status_supported"] is True
    assert expired["provenance"]["classification"] == "synthetic_demo"
    assert data["name_collision"]["ambiguous"] is False


def test_apex_detail_reports_name_collision(client):
    response = client.get("/api/v1/manufacturers/mfr_syn_002")
    data = response.json()["data"]
    assert data["name_collision"]["ambiguous"] is True
    assert data["name_collision"]["matching_manufacturer_ids"] == ["mfr_syn_003"]


def test_certification_filters_and_unsupported_lifecycle(client):
    current_crs = client.get(
        "/api/v1/certifications",
        params={"category": "crs", "record_status": "current"},
    )
    assert current_crs.status_code == 200
    rows = current_crs.json()["data"]
    assert [item["identifier"] for item in rows] == ["R-41000001"]
    assert rows[0]["provenance"]["retrieved_at"] is None

    unknown = client.get("/api/v1/certifications", params={"identifier": "CM/L-1000008"})
    record = unknown.json()["data"][0]
    assert record["record_status"] == "unknown"
    assert record["lifecycle_status"] is None
    assert record["lifecycle_status_supported"] is False

    unverified = client.get("/api/v1/certifications", params={"identifier": "R-41000099"})
    assert unverified.json()["data"][0]["record_status"] == "unverified"

    bad_category = client.get("/api/v1/certifications", params={"category": "hallmark"})
    assert bad_category.status_code == 422
