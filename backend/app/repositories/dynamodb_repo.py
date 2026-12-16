"""DynamoDB repository. Network calls happen only when a method is used.

The local MVP does not construct this repository unless DATA_BACKEND=dynamodb.
It does not create tables and it does not seed an AWS account.
"""

from __future__ import annotations

import logging

from boto3.dynamodb.conditions import Key

from app.models.domain import Certification, CorpusDocument, Manufacturer, Standard, TrustEvent
from app.repositories.seed_loader import load_bis_demo

logger = logging.getLogger(__name__)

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
    def __init__(self, table):
        self._table = table
        self.dataset_meta = dict(EXTERNAL_DATASET)
        self._standards = [Standard.model_validate(item) for item in load_bis_demo()["standards"]]

    def list_manufacturers(self) -> list[Manufacturer]:
        items = self._query_type("MANUFACTURER")
        return sorted(
            (_model(Manufacturer, item) for item in items),
            key=lambda item: (item.legal_name.lower(), item.city.lower()),
        )

    def get_manufacturer(self, manufacturer_id: str) -> Manufacturer | None:
        response = self._table.get_item(Key={"PK": "MANUFACTURER", "SK": manufacturer_id})
        item = response.get("Item")
        if not item:
            return None
        return _model(Manufacturer, item)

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
        response = self._table.get_item(Key={"PK": "DOCUMENT", "SK": document_id})
        item = response.get("Item")
        if not item:
            return None
        return _model(CorpusDocument, item)

    def list_standards(self) -> list[Standard]:
        return sorted(self._standards, key=lambda item: item.standard_id)

    def _query_type(self, entity_type: str) -> list[dict]:
        response = self._table.query(KeyConditionExpression=Key("PK").eq(entity_type))
        return list(response.get("Items", []))

    def _query_manufacturer(self, manufacturer_id: str, entity_type: str) -> list[dict]:
        response = self._table.query(
            IndexName="manufacturer-index",
            KeyConditionExpression=Key("manufacturer_id").eq(manufacturer_id),
        )
        return [item for item in response.get("Items", []) if item.get("PK") == entity_type]


def _model(model_type, item: dict):
    payload = item.get("payload")
    if not isinstance(payload, dict):
        logger.warning("Skipping DynamoDB item without a payload map pk=%s", item.get("PK"))
        raise ValueError("DynamoDB item payload is missing.")
    return model_type.model_validate(payload)
