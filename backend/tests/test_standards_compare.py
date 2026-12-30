"""Standard document comparison."""

from __future__ import annotations


def test_agent_a_standard_catalog_is_loaded_with_source_and_unknown_status(client):
    response = client.get("/api/v1/standards", params={"q": "IS 13108"})
    assert response.status_code == 200
    body = response.json()
    assert body["meta"]["total"] == 1
    record = body["data"][0]
    assert record["standard_id"] == "IS 13108:2019"
    assert record["designation"] == "IS 13108 : 2019"
    assert record["status"] is None
    assert record["synthetic"] is False
    assert record["source"]["evidence_type"] == "official_document"
    assert "current-status determination" in body["warnings"][0]


def test_seed_documents_report_added_removed_and_modified(client):
    response = client.post(
        "/api/v1/standards/compare",
        json={
            "document_id_a": "doc_syn_std_100_2024",
            "document_id_b": "doc_syn_std_100_2026",
            "explain_implications": False,
        },
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["summary"] == {"added": 1, "removed": 1, "modified": 1, "unchanged": 2}
    assert data["confidence"] == "high"
    assert data["implications"] is None
    by_type = {item["clause_id"]: item["change_type"] for item in data["changes"]}
    assert by_type == {"1": "unchanged", "2": "modified", "3": "unchanged", "4": "added", "5": "removed"}
    modified = next(item for item in data["changes"] if item["clause_id"] == "2")
    assert modified["page_a"] == 1
    assert modified["page_b"] == 1
    added = next(item for item in data["changes"] if item["clause_id"] == "4")
    assert added["page_b"] == 3
    assert "not a Bureau of Indian Standards publication" in " ".join(data["extraction_warnings"]) or data["copyright_notice"]
    assert "copyright" in data["copyright_notice"].lower() or "copyrighted" in data["copyright_notice"].lower()


def test_explanation_stays_inside_supplied_changes(client):
    response = client.post(
        "/api/v1/standards/compare",
        json={
            "document_id_a": "doc_syn_std_100_2024",
            "document_id_b": "doc_syn_std_100_2026",
            "explain_implications": True,
        },
    )
    assert response.status_code == 200
    implications = response.json()["data"]["implications"]
    assert "Mock AI provider" in implications
    assert "no Bedrock call" in implications
    assert "clause 4" in implications
    assert "IS 13252" not in implications


def test_unstructured_text_lowers_confidence_and_bad_inputs_fail(client):
    response = client.post(
        "/api/v1/standards/compare",
        json={"text_a": "alpha beta", "text_b": "alpha gamma", "explain_implications": False},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["confidence"] == "low"
    assert data["extraction_warnings"]

    missing = client.post("/api/v1/standards/compare", json={"text_a": "only one side"})
    assert missing.status_code == 400
    assert missing.json()["error"]["code"] == "INVALID_REQUEST"

    unknown = client.post(
        "/api/v1/standards/compare",
        json={"document_id_a": "missing", "document_id_b": "doc_syn_std_100_2024"},
    )
    assert unknown.status_code == 404

    broken = client.post(
        "/api/v1/standards/compare",
        content=b"{",
        headers={"content-type": "application/json"},
    )
    assert broken.status_code == 400


def test_multipart_text_and_invalid_pdf(client):
    files = {
        "file_a": ("a.txt", b"PAGE 1\nCLAUSE 1 Scope\nOriginal demo scope.\n", "text/plain"),
        "file_b": ("b.txt", b"PAGE 1\nCLAUSE 1 Scope\nRevised demo scope.\n", "text/plain"),
    }
    response = client.post("/api/v1/standards/compare", files=files)
    assert response.status_code == 200
    change = response.json()["data"]["changes"][0]
    assert change["change_type"] == "modified"
    assert change["page_a"] == 1

    rejected = client.post(
        "/api/v1/standards/compare",
        files={
            "file_a": ("a.pdf", b"not a pdf", "application/pdf"),
            "file_b": ("b.txt", b"PAGE 1\nCLAUSE 1 Scope\nText.\n", "text/plain"),
        },
    )
    assert rejected.status_code == 400
    assert rejected.json()["error"]["code"] == "INVALID_DOCUMENT"


def test_multipart_explanation_and_missing_upload(client):
    files = {
        "file_a": ("a.txt", b"PAGE 1\nCLAUSE 1 Scope\nOriginal scope.\n", "text/plain"),
        "file_b": ("b.txt", b"PAGE 1\nCLAUSE 1 Scope\nRevised scope.\n", "text/plain"),
    }
    response = client.post("/api/v1/standards/compare", files=files, data={"explain_implications": "true"})
    assert response.status_code == 200
    result = response.json()["data"]
    assert result["summary"]["modified"] == 1
    assert "Mock AI provider" in result["implications"]
    assert "clause 1" in result["implications"]

    missing = client.post(
        "/api/v1/standards/compare", files={"file_a": files["file_a"]}, data={"explain_implications": "true"}
    )
    assert missing.status_code == 400
    assert missing.json()["error"]["code"] == "INVALID_REQUEST"
