"""BulkVerify CSV upload."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response

from app.config import DATASET_WARNING, UNMATCHED_DISCLAIMER
from app.core.errors import APIError
from app.core.request_limits import bounded_multipart, read_upload
from app.schemas.common import envelope
from app.services.bulk_response import render_bulk_response
from app.services.bulk_verify import verify_csv

router = APIRouter(prefix="/api/v1", tags=["BulkVerify"])


@router.post("/bulk-verify", openapi_extra={"requestBody": {"required": True, "content": {
    "multipart/form-data": {"schema": {"type": "object", "required": ["file"],
                                       "properties": {"file": {"type": "string", "format": "binary"}}}}
}}})
async def bulk_verify(
    request: Request,
    download: str | None = Query(default=None, pattern="^(csv)?$"),
):
    settings = request.app.state.settings
    if not request.headers.get("content-type"):
        raise APIError(422, "VALIDATION_ERROR", "A file upload is required.")
    with request.app.state.bulk_workload.reserve() as work:
        async with bounded_multipart(request, {"file"}, max_files=1, max_fields=0) as form:
            filename, content_type, content = await read_upload(form.get("file"), settings.max_upload_bytes)
        return await work.run(_verify_and_render, request.app.state.repo, settings, filename, content_type,
                              content, download == "csv")


def _verify_and_render(repo, settings, filename, content_type, content, csv_download):
    payload = verify_csv(
        repo, filename, content_type, content, settings.max_bulk_rows, settings.max_csv_field_chars,
        {"standard_ref": settings.max_standard_ref_chars, "manufacturer_name": settings.max_product_name_chars},
        settings.max_bulk_lookups, max_result_rows=settings.max_bulk_result_rows,
        max_certification_ids=settings.max_bulk_certification_ids,
        max_manufacturer_ids=settings.max_bulk_manufacturer_ids,
        max_query_pages=settings.max_bulk_query_pages, max_query_items=settings.max_bulk_query_items,
    )
    if not csv_download:
        payload = envelope(payload, warnings=[DATASET_WARNING, UNMATCHED_DISCLAIMER,
            "Expired, suspended, and cancelled values appear only when the matched record states them."])
    body = render_bulk_response(payload, csv_download=csv_download, max_bytes=settings.max_bulk_response_bytes)
    return Response(content=body, media_type="text/csv" if csv_download else "application/json",
                    headers={"Content-Disposition": 'attachment; filename="bulk-verify-results.csv"'} if csv_download else None)
