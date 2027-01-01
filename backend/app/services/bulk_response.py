"""Render complete bulk responses within an encoded-byte budget."""

import csv
import json

from app.core.bulk_budgets import response_limit_exceeded
from app.services.bulk_verify import CSV_FIELDS, CSV_LINETERMINATOR, _cell
from app.utils.text import csv_safe


class _BoundedBytes:
    def __init__(self, limit: int):
        self.limit = limit
        self.data = bytearray()

    def write(self, text: str):
        # UTF-8 requires at least one byte per character.
        if len(text) > self.limit - len(self.data):
            response_limit_exceeded()
        encoded = text.encode("utf-8")
        if len(encoded) > self.limit - len(self.data):
            response_limit_exceeded()
        self.data.extend(encoded)
        return len(text)


def _check_string_budget(value, remaining: int, *, normalize_newlines: bool = False) -> int:
    """Bound individual encoder chunks and repeated strings before encoding."""
    if isinstance(value, str):
        remaining -= len(value) - (value.count("\r\n") if normalize_newlines else 0)
    elif isinstance(value, dict):
        for key, item in value.items():
            remaining = _check_string_budget(key, remaining, normalize_newlines=normalize_newlines)
            remaining = _check_string_budget(item, remaining, normalize_newlines=normalize_newlines)
    elif isinstance(value, (list, tuple)):
        for item in value:
            remaining = _check_string_budget(item, remaining, normalize_newlines=normalize_newlines)
    if remaining < 0:
        response_limit_exceeded()
    return remaining


def render_bulk_response(payload: dict, *, csv_download: bool, max_bytes: int) -> bytes:
    output = _BoundedBytes(max_bytes)
    if csv_download:
        writer = csv.DictWriter(output, fieldnames=CSV_FIELDS, lineterminator=CSV_LINETERMINATOR)
        writer.writeheader()
        for row in payload["results"]:
            values = {key: row.get(key) for key in CSV_FIELDS}
            _check_string_budget(list(values.values()), max_bytes - len(output.data), normalize_newlines=True)
            writer.writerow({key: csv_safe("" if value is None else _cell(value)) for key, value in values.items()})
    else:
        _check_string_budget(payload, max_bytes)
        encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        for chunk in encoder.iterencode(payload):
            output.write(chunk)
    return bytes(output.data)
