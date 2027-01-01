"""TrustLedger notices."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.config import DATASET_WARNING
from app.schemas.common import envelope
from app.schemas.requests import validate_filter
from app.services.trust_ledger import list_events

router = APIRouter(prefix="/api/v1", tags=["TrustLedger"])


@router.get("/trust-ledger")
def trust_ledger(
    request: Request,
    manufacturer_id: str | None = None,
    event_type: str | None = Query(
        default=None,
        pattern="^(certification_granted|certification_status_notice|publication|enforcement_notice)$",
    ),
    event_time_context: str | None = Query(default=None, pattern="^(historical|current)$"),
    link_status: str | None = Query(default=None, pattern="^(linked|unlinked)$"),
    page: int = Query(default=1, ge=1, le=1000000),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict:
    validate_filter(manufacturer_id, "manufacturer_id", request.app.state.settings.max_document_id_chars)
    rows, meta = list_events(
        request.app.state.repo,
        page,
        page_size,
        manufacturer_id=manufacturer_id,
        event_type=event_type,
        event_time_context=event_time_context,
        link_status=link_status,
    )
    return envelope(
        rows,
        warnings=[
            DATASET_WARNING,
            "Historical notices are not current certification status. No enforcement action was invented for this dataset.",
        ],
        meta=meta,
    )
