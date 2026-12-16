"""CSV validation and verification categories."""

from __future__ import annotations

CSV = """identifier,identifier_type,manufacturer_name
CM/L-1000001,cml,Nexus Demo Metals
CM/L-1000001,cml,Nexus Demo Metals
CM/L-9999999,cml,Nobody
CM/L-1000099,cml,Apex Demo Industries
NOT-A-LICENCE,cml,Nobody
R-41000001,cml,Harbour Demo Electronics
CM/L-1000002,cml,Nexus Demo Metals
MSC-SYN1002,management_system,Apex Demo Industries
R-41000099,crs,Nexus Demo Metals
CM/L-1000008,cml,Riverbank Demo Components
=BAD,cml,Formula
"""


def _upload(client, content: str, name: str = "rows.csv", content_type: str = "text/csv"):
    return client.post(
        "/api/v1/bulk-verify",
        files={"file": (name, content.encode("utf-8"), content_type)},
    )


def test_categories_for_duplicates_ambiguous_and_lifecycle(client):
    response = _upload(client, CSV)
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["summary"] == {
        "matched": 4,
        "unmatched": 1,
        "ambiguous": 1,
        "duplicate": 2,
        "unknown": 3,
    }
    by_row = {row["row_number"]: row for row in data["results"]}
    assert by_row[2]["category"] == "duplicate"
    assert by_row[2]["verification_outcome"] == "matched"
    assert by_row[3]["category"] == "duplicate"
    assert by_row[4]["category"] == "unmatched"
    assert "not evidence of fraud" in by_row[4]["disclaimer"].lower()
    assert by_row[5]["category"] == "ambiguous"
    assert set(by_row[5]["matched_manufacturer_ids"]) == {"mfr_syn_002", "mfr_syn_003"}
    assert by_row[6]["category"] == "unknown"
    assert by_row[7]["category"] == "unknown"
    assert "does not match" in by_row[7]["explanation"]
    assert by_row[8]["category"] == "matched"
    assert by_row[8]["lifecycle_status"] == "expired"
    assert by_row[8]["record_status"] == "historical"
    assert by_row[9]["lifecycle_status"] == "cancelled"
    assert by_row[10]["record_status"] == "unverified"
    assert by_row[10]["lifecycle_status_supported"] is False
    assert by_row[11]["record_status"] == "unknown"
    assert by_row[11]["lifecycle_status"] is None
    assert by_row[12]["category"] == "unknown"
    warnings = " ".join(response.json()["warnings"]).lower()
    assert "fraud" in warnings


def test_lowercase_identifier_normalizes_and_csv_download_escapes_formulas(client):
    content = "identifier,identifier_type\ncml-1000001,cml\n=BAD,cml\n"
    response = client.post(
        "/api/v1/bulk-verify",
        params={"download": "csv"},
        files={"file": ("rows.csv", content.encode("utf-8"), "text/csv")},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    text = response.text
    assert "CM/L-1000001" in text
    assert "matched" in text
    assert "'=BAD" in text


def test_rejects_malformed_files(client, settings):
    assert _upload(client, "name,city\nA,B\n").status_code == 400
    assert _upload(client, "identifier\n").json()["error"]["code"] == "INVALID_FILE"
    assert _upload(client, "").status_code == 400
    assert _upload(client, "identifier\nCM/L-1000001\n", name="rows.txt").status_code == 415
    workbook = client.post(
        "/api/v1/bulk-verify",
        files={"file": ("rows.csv", b"PK\x03\x04fake", "application/vnd.ms-excel")},
    )
    assert workbook.status_code == 400
    assert workbook.json()["error"]["code"] == "INVALID_FILE"
    binary = client.post(
        "/api/v1/bulk-verify",
        files={"file": ("rows.csv", b"identifier\n\x00\xff", "text/csv")},
    )
    assert binary.status_code == 400
    missing = client.post("/api/v1/bulk-verify")
    assert missing.status_code == 422

    too_many = "identifier\n" + "\n".join(f"CM/L-{1000000 + i}" for i in range(settings.max_bulk_rows + 1))
    overflow = _upload(client, too_many)
    assert overflow.status_code == 400
    assert overflow.json()["error"]["code"] == "TOO_MANY_ROWS"

    quoted = 'identifier,manufacturer_name\nCM/L-1000001,"Nexus, Demo"\n'
    assert _upload(client, quoted).status_code == 200
