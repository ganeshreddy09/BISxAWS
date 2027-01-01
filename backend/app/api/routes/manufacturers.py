"""CertiTrace manufacturer search."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.config import DATASET_WARNING
from app.core.errors import APIError
from app.schemas.common import envelope
from app.schemas.requests import validate_filter
from app.services.certitrace import get_manufacturer_detail, search_manufacturers

router = APIRouter(prefix="/api/v1", tags=["CertiTrace"])


@router.get("/manufacturers")
def list_manufacturers(
    request: Request,
    q: str | None = Query(default=None, max_length=200),
    state: str | None = Query(default=None, max_length=80),
    page: int = Query(default=1, ge=1, le=1000000),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict:
    rows, meta = search_manufacturers(request.app.state.repo, q, state, page, page_size)
    return envelope(rows, warnings=[DATASET_WARNING], meta=meta)


@router.get("/manufacturers/{manufacturer_id}")
def get_manufacturer(manufacturer_id: str, request: Request) -> dict:
    validate_filter(manufacturer_id, "manufacturer_id", request.app.state.settings.max_document_id_chars)
    detail = get_manufacturer_detail(request.app.state.repo, manufacturer_id)
    if detail is None:
        raise APIError(404, "NOT_FOUND", "Manufacturer was not found in the loaded dataset.")
    return envelope(detail, warnings=[DATASET_WARNING])
