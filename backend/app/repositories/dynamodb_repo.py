"""DynamoDB repository. Network calls happen only when a method is used.

The local MVP does not construct this repository unless DATA_BACKEND=dynamodb.
It does not create tables and it does not seed an AWS account.
"""

from __future__ import annotations

from boto3.dynamodb.conditions import Key
from pydantic import ValidationError

from app.core.errors import APIError
from app.models.domain import Certification, CorpusDocument, Manufacturer, Standard, TrustEvent
from app.repositories.seed_loader import load_bis_demo

EXTERNAL_DATASET = {
    "dataset_id": "dynamodb",
    "classification": "external_table",
    "official_bis_records": False,
    "agent_a_dataset_present": True,
    "built_on": None,
    "limitation": (
        "Reading the configured DynamoDB table. This process does not seed AWS and does "
        "not treat table rows as official BIS records. Trust each row's provenance field. "
        "Agent A's separately curated standard metadata catalog is loaded from the repository dataset."
    ),
}


class DynamoRepository:
    def __init__(self, table, max_query_pages: int = 100, max_query_items: int = 10000):
        if max_query_pages < 1 or max_query_items < 1:
            raise ValueError("DynamoDB query bounds must be positive.")
        self._table = table
        self._max_query_pages = max_query_pages
        self._max_query_items = max_query_items
        self.dataset_meta = dict(EXTERNAL_DATASET)
        self._standards = [Standard.model_validate(item) for item in load_bis_demo()["standards"]]

    def list_manufacturers(self) -> list[Manufacturer]:
        items = self._query_type("MANUFACTURER")
        return sorted(
            (_model(Manufacturer, item) for item in items),
            key=lambda item: (item.legal_name.lower(), item.city.lower()),
        )

    def get_manufacturer(self, manufacturer_id: str) -> Manufacturer | None:
        item = self._get_item("MANUFACTURER", manufacturer_id)
        return _model(Manufacturer, item) if item is not None else None

    def list_certifications(
        self,
        manufacturer_id: str | None = None,
        category: str | None = None,
        record_status: str | None = None,
        identifier: str | None = None,
    ) -> list[Certification]:
        if manufacturer_id:
            items = self._query_manufacturer(manufacturer_id, "CERTIFICATION")
        else:
            items = self._query_type("CERTIFICATION")
        rows = [_model(Certification, item) for item in items]
        if category:
            rows = [row for row in rows if row.category == category]
        if record_status:
            rows = [row for row in rows if row.record_status == record_status]
        if identifier:
            rows = [row for row in rows if row.identifier == identifier]
        return sorted(rows, key=lambda row: (row.identifier, row.certification_id))

    def load_bulk_certifications(self, budget, keys: set[tuple[str, str]]) -> list[Certification]:
        """Read the certification partition once under the bulk request budget."""
        items = self._query_all(entity_type="CERTIFICATION", budget=budget,
                                KeyConditionExpression=Key("PK").eq("CERTIFICATION"))
        rows = (_model(Certification, item) for item in items)
        return [row for row in rows if (row.identifier, row.category) in keys]

    def list_trust_events(
        self,
        manufacturer_id: str | None = None,
        event_type: str | None = None,
        event_time_context: str | None = None,
        link_status: str | None = None,
    ) -> list[TrustEvent]:
        if manufacturer_id:
            items = self._query_manufacturer(manufacturer_id, "TRUST_EVENT")
        else:
            items = self._query_type("TRUST_EVENT")
        rows = [_model(TrustEvent, item) for item in items]
        if event_type:
            rows = [row for row in rows if row.event_type == event_type]
        if event_time_context:
            rows = [row for row in rows if row.event_time_context == event_time_context]
        if link_status:
            rows = [row for row in rows if row.link_status == link_status]
        return sorted(rows, key=lambda row: row.publication_date, reverse=True)

    def list_documents(self) -> list[CorpusDocument]:
        return [_model(CorpusDocument, item) for item in self._query_type("DOCUMENT")]

    def get_document(self, document_id: str) -> CorpusDocument | None:
        item = self._get_item("DOCUMENT", document_id)
        return _model(CorpusDocument, item) if item is not None else None

    def _get_item(self, entity_type: str, identifier: str) -> dict | None:
        response = self._table.get_item(Key={"PK": entity_type, "SK": identifier})
        if not isinstance(response, dict):
            raise APIError(503, "INVALID_DATA_RESPONSE", "The lookup returned an invalid response.")
        if "Item" not in response:
            return None
        item = response["Item"]
        _validate_identity(item, entity_type, None)
        if item["SK"] != identifier:
            raise APIError(503, "INVALID_DATA_RESPONSE", "The lookup returned an unexpected key.")
        return item

    def list_standards(self) -> list[Standard]:
        return sorted(self._standards, key=lambda item: item.standard_id)

    def _query_type(self, entity_type: str) -> list[dict]:
        conditions = {"KeyConditionExpression": Key("PK").eq(entity_type)}
        if entity_type == "DOCUMENT":
            conditions["ConsistentRead"] = True
        return self._query_all(entity_type=entity_type, **conditions)

    def _query_manufacturer(self, manufacturer_id: str, entity_type: str) -> list[dict]:
        items = self._query_all(
            manufacturer_id=manufacturer_id,
            IndexName="manufacturer-index",
            KeyConditionExpression=Key("manufacturer_id").eq(manufacturer_id),
        )
        for item in items:
            if item["PK"] in {"DOCUMENT", "CERTIFICATION"}:
                _validate_payload_identity(item)
        return [item for item in items if item.get("PK") == entity_type]

    def _query_all(self, *, entity_type=None, manufacturer_id=None, budget=None, **conditions) -> list[dict]:
        """Read a bounded query completely or fail without returning partial results."""
        items = []
        start_key = None
        for _ in range(self._max_query_pages):
            remaining = self._max_query_items - len(items)
            if remaining <= 0:
                break
            if budget is not None:
                remaining = budget.begin_page(remaining)
            kwargs = {**conditions, "Limit": remaining}
            if start_key:
                kwargs["ExclusiveStartKey"] = start_key
            try:
                response = self._table.query(**kwargs)
            except Exception as exc:
                raise APIError(503, "DATA_QUERY_FAILED", "The data query could not be completed.") from exc
            if not isinstance(response, dict) or not isinstance(response.get("Items"), list):
                raise APIError(503, "INVALID_DATA_RESPONSE", "The data query returned an invalid response.")
            page = response["Items"]
            if len(page) > remaining:
                raise APIError(503, "INVALID_DATA_RESPONSE", "The data query returned an invalid response.")
            if budget is not None:
                scanned = response.get("ScannedCount", len(page))
                if isinstance(scanned, bool) or not isinstance(scanned, int) or not len(page) <= scanned <= remaining:
                    raise APIError(503, "INVALID_DATA_RESPONSE", "The data query returned an invalid response.")
                budget.record_items(scanned)
            for item in page:
                _validate_identity(item, entity_type, manufacturer_id)
            key = response.get("LastEvaluatedKey", {})
            if key != {}:
                _validate_identity(key, entity_type, manufacturer_id, key_only=True)
            items.extend(page)
            start_key = key
            if not start_key:
                return items
        raise APIError(
            503, "DATA_QUERY_LIMIT_EXCEEDED",
            "The data query exceeded its configured safety limit. Results are unavailable.",
        )


def _validate_identity(item, entity_type, manufacturer_id, key_only=False):
    required = {"PK", "SK"} | ({"manufacturer_id"} if manufacturer_id is not None else set())
    if (not isinstance(item, dict) or
            (key_only and set(item) != required) or
            any(not isinstance(item.get(name), str) or not item[name] for name in required) or
            (entity_type is not None and item["PK"] != entity_type) or
            (manufacturer_id is not None and item["PK"] not in {"MANUFACTURER", "CERTIFICATION", "TRUST_EVENT", "DOCUMENT"}) or
            (manufacturer_id is not None and item["manufacturer_id"] != manufacturer_id)):
        raise APIError(503, "INVALID_DATA_RESPONSE", "The data query returned an invalid key or item identity.")


def _validate_payload_identity(item: dict) -> None:
    payload = item.get("payload")
    if not isinstance(payload, dict):
        raise APIError(503, "INVALID_DATA_RESPONSE", "The record payload is missing or invalid.")
    if item.get("PK") == "DOCUMENT":
        matches = isinstance(item.get("SK"), str) and bool(item["SK"]) and payload.get("document_id") == item["SK"]
    elif item.get("PK") == "CERTIFICATION":
        identity = item.get("manufacturer_id")
        matches = isinstance(identity, str) and bool(identity) and payload.get("manufacturer_id") == identity
    else:
        return
    if not matches:
        raise APIError(503, "INVALID_DATA_RESPONSE", "The record payload identity does not match its key.")


def _model(model_type, item: dict):
    if model_type in (CorpusDocument, Certification):
        _validate_payload_identity(item)
    payload = item.get("payload")
    if not isinstance(payload, dict):
        raise APIError(503, "INVALID_DATA_RESPONSE", "The record payload is missing or invalid.")
    try:
        return model_type.model_validate(payload)
    except ValidationError as exc:
        raise APIError(503, "INVALID_DATA_RESPONSE", "The record payload failed validation.") from exc
