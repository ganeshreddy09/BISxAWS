"""In-process repository used for local development and tests."""

from __future__ import annotations

from app.models.domain import Certification, CorpusDocument, Manufacturer, Standard, TrustEvent
from app.repositories.seed_loader import load_bis_demo, load_seed


class MemoryRepository:
    def __init__(self, seed: dict | None = None):
        data = seed if seed is not None else load_seed()
        self.dataset_meta = data["dataset"]
        self._manufacturers = {
            item["manufacturer_id"]: Manufacturer.model_validate(item) for item in data["manufacturers"]
        }
        self._certifications = [Certification.model_validate(item) for item in data["certifications"]]
        self._events = [TrustEvent.model_validate(item) for item in data["trust_events"]]
        self._documents = {
            item["document_id"]: CorpusDocument.model_validate(item) for item in data["documents"]
        }
        demo = load_bis_demo()
        self._standards = [Standard.model_validate(item) for item in demo["standards"]]

    def list_manufacturers(self) -> list[Manufacturer]:
        return sorted(self._manufacturers.values(), key=lambda item: (item.legal_name.lower(), item.city.lower()))

    def get_manufacturer(self, manufacturer_id: str) -> Manufacturer | None:
        return self._manufacturers.get(manufacturer_id)

    def list_certifications(
        self,
        manufacturer_id: str | None = None,
        category: str | None = None,
        record_status: str | None = None,
        identifier: str | None = None,
    ) -> list[Certification]:
        rows = self._certifications
        if manufacturer_id:
            rows = [row for row in rows if row.manufacturer_id == manufacturer_id]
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
        rows = self._events
        if manufacturer_id:
            rows = [row for row in rows if row.manufacturer_id == manufacturer_id]
        if event_type:
            rows = [row for row in rows if row.event_type == event_type]
        if event_time_context:
            rows = [row for row in rows if row.event_time_context == event_time_context]
        if link_status:
            rows = [row for row in rows if row.link_status == link_status]
        return sorted(rows, key=lambda row: row.publication_date, reverse=True)

    def list_documents(self) -> list[CorpusDocument]:
        return sorted(self._documents.values(), key=lambda item: item.document_id)

    def get_document(self, document_id: str) -> CorpusDocument | None:
        return self._documents.get(document_id)

    def list_standards(self) -> list[Standard]:
        return sorted(self._standards, key=lambda item: item.standard_id)
