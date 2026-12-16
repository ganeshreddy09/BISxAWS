"""CertiTrace certification records."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.config import DATASET_WARNING
from app.schemas.common import envelope
from app.services.certitrace import list_certifications

router = APIRouter(prefix="/api/v1", tags=["CertiTrace"])


@router.get("/certifications")
def get_certifications(
    request: Request,
    manufacturer_id: str | None = None,
    category: str | None = Query(default=None, pattern="^(cml|crs|management_system)$"),
    record_status: str | None = Query(default=None, pattern="^(current|historical|unknown|unverified)$"),
    identifier: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict:
    rows, meta = list_certifications(
        request.app.state.repo,
        manufacturer_id=manufacturer_id,
        category=category,
        record_status=record_status,
        identifier=identifier,
        page=page,
        page_size=page_size,
    )
    return envelope(rows, warnings=[DATASET_WARNING], meta=meta)
