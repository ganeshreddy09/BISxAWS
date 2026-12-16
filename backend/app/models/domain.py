"""Domain records loaded from the local dataset or DynamoDB payloads."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import AnyUrl, BaseModel, ConfigDict, Field


class Provenance(BaseModel):
    classification: str
    source_url: str | None = None
    retrieved_at: str | None = None
    note: str


class SourceRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: AnyUrl
    publisher: str = Field(min_length=1)
    retrieved_at: datetime
    published_at: date | None = None
    evidence_type: Literal["official_page", "official_document", "official_app_listing", "authorized_api"]
    content_hash: str | None = None


class Standard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    standard_id: str = Field(min_length=1)
    designation: str = Field(min_length=1)
    title: str | None = None
    status: str | None = None
    status_raw: str | None = None
    published_date: date | None = None
    source: SourceRef
    synthetic: bool


class Manufacturer(BaseModel):
    manufacturer_id: str
    legal_name: str
    city: str
    state: str
    country: str = "India"
    aliases: list[str] = Field(default_factory=list)


class Certification(BaseModel):
    certification_id: str
    manufacturer_id: str
    category: Literal["cml", "crs", "management_system"]
    identifier: str
    record_status: Literal["current", "historical", "unknown", "unverified"]
    lifecycle_status: Literal["active", "expired", "suspended", "cancelled", "surrendered", "application"] | None = None
    status_raw: str | None = None
    validity_from: str | None = None
    validity_to: str | None = None
    scope: str | None = None
    standard_ref: str | None = None
    product_or_scope: str | None = None
    provenance: Provenance

    @property
    def lifecycle_status_supported(self) -> bool:
        return self.lifecycle_status is not None


class TrustEvent(BaseModel):
    event_id: str
    event_type: Literal[
        "certification_granted",
        "certification_status_notice",
        "publication",
        "enforcement_notice",
    ]
    title: str
    summary: str
    publication_date: str
    source_url: str | None = None
    event_time_context: Literal["historical", "current"]
    manufacturer_id: str | None = None
    link_status: Literal["linked", "unlinked"]
    link_explanation: str
    provenance: Provenance


class CorpusDocument(BaseModel):
    document_id: str
    name: str
    edition: str
    classification: str
    copyright_note: str
    media_type: str = "text/plain"
    text: str
