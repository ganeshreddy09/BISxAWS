"""CSV bulk verification against records that are actually present."""

from __future__ import annotations

import csv
import io
from collections import Counter

from app.config import UNMATCHED_DISCLAIMER
from app.core.errors import APIError
from app.utils.identifiers import canonical_type_hint, detect_identifier_type, normalize_identifier
from app.utils.text import csv_safe, decode_text

GENERAL_DISCLAIMER = (
    "This check uses the loaded demo dataset only. It is not an official BIS verification."
)


def verify_csv(repo, filename: str, content_type: str | None, data: bytes, max_rows: int) -> dict:
    _validate_file(filename, content_type, data)
    try:
        text = decode_text(data)
    except ValueError as exc:
        raise APIError(400, "INVALID_FILE", str(exc)) from exc
    if not text.strip():
        raise APIError(400, "INVALID_FILE", "The CSV file is empty.")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise APIError(400, "INVALID_FILE", "The CSV file has no header row.")
    headers = {_header_key(name): name for name in reader.fieldnames if name}
    if "identifier" not in headers:
        raise APIError(
            400,
            "MISSING_COLUMN",
            "The CSV must include an identifier column.",
            details=[{"required": ["identifier"], "accepted_optional": ["identifier_type", "manufacturer_name", "standard_ref"]}],
        )
    prepared = []
    for row_number, row in enumerate(reader, start=2):
        if row is None:
            continue
        if all(not (value or "").strip() for value in row.values()):
            continue
        identifier_raw = (row.get(headers["identifier"]) or "").strip()
        type_raw = (row.get(headers["identifier_type"]) or "").strip() if "identifier_type" in headers else ""
        manufacturer_name = (
            (row.get(headers["manufacturer_name"]) or "").strip() if "manufacturer_name" in headers else ""
        )
        normalized = normalize_identifier(identifier_raw) if identifier_raw else ""
        prepared.append(
            {
                "row_number": row_number,
                "identifier": identifier_raw,
                "normalized_identifier": normalized or None,
                "type_hint": canonical_type_hint(type_raw) if type_raw else None,
                "type_hint_raw": type_raw,
                "manufacturer_name": manufacturer_name,
            }
        )
        if len(prepared) > max_rows:
            raise APIError(400, "TOO_MANY_ROWS", f"The CSV exceeds the maximum of {max_rows} data rows.")
    if not prepared:
        raise APIError(400, "INVALID_FILE", "The CSV file has a header but no data rows.")

    keys = [item["normalized_identifier"] or f"row-{item['row_number']}" for item in prepared]
    counts = Counter(keys)
    results = []
    summary = {name: 0 for name in ("matched", "unmatched", "ambiguous", "duplicate", "unknown")}
    for item in prepared:
        key = item["normalized_identifier"] or f"row-{item['row_number']}"
        outcome = _evaluate(repo, item)
        category = "duplicate" if item["normalized_identifier"] and counts[key] > 1 else outcome["verification_outcome"]
        summary[category] += 1
        results.append(
            {
                "row_number": item["row_number"],
                "identifier": item["identifier"],
                "normalized_identifier": item["normalized_identifier"],
                "identifier_type": outcome["identifier_type"],
                "submitted_manufacturer_name": item["manufacturer_name"] or None,
                "category": category,
                "verification_outcome": outcome["verification_outcome"],
                "record_status": outcome["record_status"],
                "lifecycle_status": outcome["lifecycle_status"],
                "lifecycle_status_supported": outcome["lifecycle_status_supported"],
                "matched_certification_ids": outcome["matched_certification_ids"],
                "matched_manufacturer_ids": outcome["matched_manufacturer_ids"],
                "explanation": _duplicate_prefix(counts[key]) + outcome["explanation"],
                "disclaimer": outcome["disclaimer"],
            }
        )
    return {
        "summary": summary,
        "results": results,
        "dataset": {
            "dataset_id": repo.dataset_meta.get("dataset_id"),
            "classification": repo.dataset_meta.get("classification"),
            "official_bis_records": False,
        },
    }


def results_to_csv(payload: dict) -> str:
    fieldnames = [
        "row_number",
        "identifier",
        "normalized_identifier",
        "identifier_type",
        "category",
        "verification_outcome",
        "record_status",
        "lifecycle_status",
        "lifecycle_status_supported",
        "matched_certification_ids",
        "matched_manufacturer_ids",
        "explanation",
        "disclaimer",
    ]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    for row in payload["results"]:
        exported = {key: csv_safe("" if row.get(key) is None else _cell(row.get(key))) for key in fieldnames}
        writer.writerow(exported)
    return buffer.getvalue()


def _cell(value) -> str:
    if isinstance(value, list):
        return "|".join(str(item) for item in value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _duplicate_prefix(count: int) -> str:
    if count > 1:
        return "This identifier repeats within the uploaded file, so the row category is duplicate. "
    return ""


def _evaluate(repo, item: dict) -> dict:
    normalized = item["normalized_identifier"]
    if not normalized:
        return _unknown(None, "The identifier cell is empty, so the row was not checked.")
    detected = detect_identifier_type(normalized)
    if detected is None:
        return _unknown(
            None,
            "The identifier does not match the demo format rules for CM/L, CRS R-number, or management-system identifiers, so it was not checked.",
        )
    if item["type_hint"] and item["type_hint"] != detected:
        return _unknown(
            detected,
            "The identifier_type column does not match the identifier format, so the row was not treated as a match.",
        )
    matches = repo.list_certifications(identifier=normalized, category=detected)
    if len(matches) > 1:
        return {
            "verification_outcome": "ambiguous",
            "identifier_type": detected,
            "record_status": None,
            "lifecycle_status": None,
            "lifecycle_status_supported": False,
            "matched_certification_ids": [row.certification_id for row in matches],
            "matched_manufacturer_ids": [row.manufacturer_id for row in matches],
            "explanation": "The identifier matches more than one certification record. Those records were not merged.",
            "disclaimer": UNMATCHED_DISCLAIMER,
        }
    if len(matches) == 1:
        record = matches[0]
        lifecycle_sentence = (
            f" Lifecycle status {record.lifecycle_status} is shown because the stored record states it."
            if record.lifecycle_status
            else " No expired, suspended, or cancelled status is shown because the stored record does not state one."
        )
        return {
            "verification_outcome": "matched",
            "identifier_type": detected,
            "record_status": record.record_status,
            "lifecycle_status": record.lifecycle_status,
            "lifecycle_status_supported": record.lifecycle_status_supported,
            "matched_certification_ids": [record.certification_id],
            "matched_manufacturer_ids": [record.manufacturer_id],
            "explanation": f"Exactly one loaded record uses this identifier. Record status is {record.record_status}."
            + lifecycle_sentence,
            "disclaimer": GENERAL_DISCLAIMER,
        }
    return {
        "verification_outcome": "unmatched",
        "identifier_type": detected,
        "record_status": None,
        "lifecycle_status": None,
        "lifecycle_status_supported": False,
        "matched_certification_ids": [],
        "matched_manufacturer_ids": [],
        "explanation": "No loaded record uses this identifier.",
        "disclaimer": UNMATCHED_DISCLAIMER,
    }


def _unknown(identifier_type: str | None, explanation: str) -> dict:
    return {
        "verification_outcome": "unknown",
        "identifier_type": identifier_type,
        "record_status": None,
        "lifecycle_status": None,
        "lifecycle_status_supported": False,
        "matched_certification_ids": [],
        "matched_manufacturer_ids": [],
        "explanation": explanation,
        "disclaimer": UNMATCHED_DISCLAIMER,
    }


def _validate_file(filename: str | None, content_type: str | None, data: bytes) -> None:
    name = (filename or "").lower()
    if not name.endswith(".csv"):
        raise APIError(415, "UNSUPPORTED_MEDIA_TYPE", "Upload a .csv file.")
    if content_type and content_type.split(";")[0].strip().lower() in {"image/png", "image/jpeg", "application/pdf"}:
        raise APIError(415, "UNSUPPORTED_MEDIA_TYPE", "Upload a CSV file, not a binary document.")
    if data.startswith(b"PK\x03\x04"):
        raise APIError(400, "INVALID_FILE", "The file looks like a spreadsheet workbook. Export it as CSV.")
    if b"\x00" in data[:200]:
        raise APIError(400, "INVALID_FILE", "The file is not a text CSV.")


def _header_key(name: str) -> str:
    import re

    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
