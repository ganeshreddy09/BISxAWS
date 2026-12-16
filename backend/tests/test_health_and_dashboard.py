"""Health, dashboard, and OpenAPI paths."""

from __future__ import annotations


REQUIRED_PATHS = {
    "/health",
    "/api/v1/dashboard",
    "/api/v1/manufacturers",
    "/api/v1/manufacturers/{manufacturer_id}",
    "/api/v1/certifications",
    "/api/v1/bulk-verify",
    "/api/v1/standards",
    "/api/v1/standards/compare",
    "/api/v1/compliance/query",
    "/api/v1/trust-ledger",
}


def test_health(client):
    response = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 200
    body = response.json()
    assert body["data"]["status"] == "ok"
    assert body["data"]["mode"] == "local"
    assert body["data"]["ai_provider"] == "mock"
    assert body["data"]["data_backend"] == "memory"
    assert body["data"]["version"] == "0.1.0"
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert response.headers["x-request-id"]


def test_dashboard_counts_match_seed(client):
    response = client.get("/api/v1/dashboard")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["dataset"]["classification"] == "synthetic_demo"
    assert data["dataset"]["official_bis_records"] is False
    assert data["dataset"]["agent_a_dataset_present"] is True
    assert data["counts"]["standards"] == 1
    assert data["counts"]["manufacturers"] == 5
    assert data["counts"]["certifications"] == 10
    assert data["counts"]["certifications_by_category"] == {
        "cml": 5,
        "crs": 3,
        "management_system": 2,
    }
    assert data["counts"]["trust_events"] == 4
    assert data["counts"]["documents"] == 2
    assert {item["id"] for item in data["modules"]} == {
        "certitrace",
        "bulk_verify",
        "standard_change",
        "compliance_navigator",
        "trust_ledger",
    }
    document_ids = {item["document_id"] for item in data["documents"]}
    assert document_ids == {"doc_syn_std_100_2024", "doc_syn_std_100_2026"}


def test_openapi_contains_contract_paths(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = set(response.json()["paths"])
    assert REQUIRED_PATHS <= paths


def test_validation_error_shape(client):
    response = client.get("/api/v1/manufacturers", params={"page_size": 0})
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert "details" in body["error"]
