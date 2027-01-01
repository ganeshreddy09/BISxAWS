"""CSV bulk verification against records that are actually present."""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict

from app.config import UNMATCHED_DISCLAIMER
from app.core.errors import APIError
from app.core.bulk_budgets import QueryBudget, ResultBudget, response_limit_exceeded
from app.utils.identifiers import canonical_type_hint, detect_identifier_type, normalize_identifier
from app.utils.text import csv_safe, decode_text

GENERAL_DISCLAIMER = (
    "This check uses the loaded demo dataset only. It is not an official BIS verification."
)


def verify_csv(repo, filename: str, content_type: str | None, data: bytes, max_rows: int,
               max_field_chars: int = 512, field_limits: dict[str, int] | None = None,
               max_lookups: int = 1000, *, max_result_rows: int = 1000,
               max_certification_ids: int = 10000, max_manufacturer_ids: int = 10000,
               max_query_pages: int = 25, max_query_items: int = 10000) -> dict:
    _validate_file(filename, content_type, data)
    try:
        text = decode_text(data)
    except ValueError as exc:
        raise APIError(400, "INVALID_FILE", str(exc)) from exc
    if not text.strip():
        raise APIError(400, "INVALID_FILE", "The CSV file is empty.")
    _validate_csv_dialect(text, max_field_chars, max_rows)
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        raw_headers = next(reader, None)
    except csv.Error:
        raise APIError(400, "INVALID_FILE", "Malformed CSV header.") from None
    if not raw_headers:
        raise APIError(400, "INVALID_FILE", "The CSV file has no header row.")
    names = [name.strip().lower() for name in raw_headers]
    allowed = {"identifier", "identifier_type", "manufacturer_name", "standard_ref"}
    if len(names) != len(set(names)) or any(name not in allowed for name in names):
        raise APIError(400, "INVALID_HEADER", "CSV headers must be unique and use supported column names.")
    headers = {name: index for index, name in enumerate(names)}
    if "identifier" not in headers:
        raise APIError(
            400,
            "MISSING_COLUMN",
            "The CSV must include an identifier column.",
            details=[{"required": ["identifier"], "accepted_optional": ["identifier_type", "manufacturer_name", "standard_ref"]}],
        )
    prepared = []
    try:
        for row_number, row in enumerate(reader, start=2):
            if row_number - 1 > max_rows:
                raise APIError(400, "TOO_MANY_ROWS", f"The CSV exceeds the maximum of {max_rows} data rows.")
            if not row:
                continue
            if len(row) != len(names):
                raise APIError(400, "INVALID_FILE", "CSV rows must match the header column count.")
            if any(len(value) > min(max_field_chars, (field_limits or {}).get(name, max_field_chars))
                   for name, value in zip(names, row)):
                raise APIError(400, "CSV_FIELD_TOO_LONG", "A CSV field exceeds the configured limit.")
            if all(not value.strip() for value in row):
                continue
            identifier_raw = row[headers["identifier"]].strip()
            type_raw = row[headers["identifier_type"]].strip() if "identifier_type" in headers else ""
            type_hint = canonical_type_hint(type_raw) if type_raw else None
            if type_raw and type_hint is None:
                raise APIError(400, "INVALID_TYPE_HINT", "A CSV identifier type is not recognized.")
            manufacturer_name = row[headers["manufacturer_name"]].strip() if "manufacturer_name" in headers else ""
            normalized = normalize_identifier(identifier_raw) if identifier_raw else ""
            prepared.append({"row_number": row_number, "identifier": identifier_raw,
                             "normalized_identifier": normalized or None,
                             "type_hint": type_hint,
                             "type_hint_raw": type_raw, "manufacturer_name": manufacturer_name})
    except csv.Error:
        raise APIError(400, "INVALID_FILE", "Malformed CSV data.") from None
    if not prepared:
        raise APIError(400, "INVALID_FILE", "The CSV file has a header but no data rows.")
    if len(prepared) > max_result_rows:
        response_limit_exceeded()

    keys = [item["normalized_identifier"] or f"row-{item['row_number']}" for item in prepared]
    counts = Counter(keys)
    def cache_key(item):
        normalized = item["normalized_identifier"]
        return normalized, item["type_hint"] or (detect_identifier_type(normalized) if normalized else None)

    lookup_keys = set()
    for item in prepared:
        normalized, hint = cache_key(item)
        detected = detect_identifier_type(normalized) if normalized else None
        if detected and (not hint or hint == detected):
            lookup_keys.add((normalized, hint))
            if len(lookup_keys) > max_lookups:
                raise APIError(400, "TOO_MANY_LOOKUPS", "The CSV exceeds the configured lookup limit.")
    lookup_repo = repo
    if lookup_keys and hasattr(repo, "load_bulk_certifications"):
        budget = QueryBudget(max_query_pages, max_query_items)
        lookup_repo = _BulkIndex(repo.load_bulk_certifications(budget, lookup_keys))
    result_budget = ResultBudget(max_result_rows, max_certification_ids, max_manufacturer_ids)
    cache = {}
    results = []
    summary = {name: 0 for name in ("matched", "unmatched", "ambiguous", "duplicate", "unknown")}
    for item in prepared:
        key = item["normalized_identifier"] or f"row-{item['row_number']}"
        evaluation_key = cache_key(item)
        if evaluation_key not in cache:
            cache[evaluation_key] = _evaluate(lookup_repo, item, result_budget)
        outcome = cache[evaluation_key]
        result_budget.add_row(len(outcome["matched_certification_ids"]), len(outcome["matched_manufacturer_ids"]))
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


class _BulkIndex:
    def __init__(self, rows):
        self._rows = defaultdict(list)
        for row in rows:
            self._rows[(row.identifier, row.category)].append(row)
        for matches in self._rows.values():
            matches.sort(key=lambda row: (row.identifier, row.certification_id))

    def list_certifications(self, *, identifier, category):
        return self._rows.get((identifier, category), [])


def _validate_csv_dialect(text: str, max_field_chars: int, max_rows: int) -> None:
    """Comma CSV, double-quote escaping, LF/CRLF/CR and quoted newlines."""
    state = "start"
    field_chars = columns = records = 0
    i = 0
    while i < len(text):
        char = text[i]
        if state == "quoted":
            if char == '"':
                state = "closed"
            else:
                field_chars += 1
        elif state == "closed" and char == '"':
            field_chars += 1
            state = "quoted"
        elif char == ',':
            columns += 1
            if columns >= 4:
                raise APIError(400, "INVALID_FILE", "CSV has too many columns.")
            field_chars = 0
            state = "start"
        elif char in "\r\n":
            records += 1
            if records > max_rows + 1:
                raise APIError(400, "TOO_MANY_ROWS", f"The CSV exceeds the maximum of {max_rows} data rows.")
            if char == "\r" and i + 1 < len(text) and text[i + 1] == "\n":
                i += 1
            field_chars = columns = 0
            state = "start"
        elif state == "closed" or (char == '"' and state != "start"):
            raise APIError(400, "INVALID_FILE", "Malformed CSV quoting.")
        elif char == '"':
            state = "quoted"
        else:
            state = "plain"
            field_chars += 1
        if field_chars > (64 if records == 0 else max_field_chars):
            raise APIError(400, "CSV_FIELD_TOO_LONG", "A CSV field exceeds the configured limit.")
        i += 1
    if state == "quoted":
        raise APIError(400, "INVALID_FILE", "Malformed CSV quoting.")


CSV_FIELDS = [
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
CSV_LINETERMINATOR = "\r\n"


def results_to_csv(payload: dict) -> str:
    fieldnames = CSV_FIELDS
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, lineterminator=CSV_LINETERMINATOR)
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


def _evaluate(repo, item: dict, result_budget: ResultBudget) -> dict:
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
    result_budget.check_matches(len(matches))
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
    if data.startswith((b"PK\x03\x04", b"%PDF-", b"\x89PNG", b"\xff\xd8\xff")):
        raise APIError(400, "INVALID_FILE", "The file looks like a spreadsheet workbook. Export it as CSV.")
    if b"\x00" in data:
        raise APIError(400, "INVALID_FILE", "The file is not a text CSV.")


def _header_key(name: str) -> str:
    import re

    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
