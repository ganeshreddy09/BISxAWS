"""BulkVerify CSV upload."""

from __future__ import annotations

from fastapi import APIRouter, File, Query, Request, UploadFile
from fastapi.responses import Response

from app.config import DATASET_WARNING, UNMATCHED_DISCLAIMER
from app.core.errors import APIError
from app.schemas.common import envelope
from app.services.bulk_verify import results_to_csv, verify_csv

router = APIRouter(prefix="/api/v1", tags=["BulkVerify"])


@router.post("/bulk-verify")
async def bulk_verify(
    request: Request,
    file: UploadFile = File(...),
    download: str | None = Query(default=None, pattern="^(csv)?$"),
):
    settings = request.app.state.settings
    content = await file.read(settings.max_upload_bytes + 1)
    if len(content) > settings.max_upload_bytes:
        raise APIError(413, "FILE_TOO_LARGE", f"The file exceeds {settings.max_upload_bytes} bytes.")
    payload = verify_csv(
        request.app.state.repo,
        file.filename or "",
        file.content_type,
        content,
        settings.max_bulk_rows,
    )
    if download == "csv":
        body = results_to_csv(payload)
        return Response(
            content=body,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="bulk-verify-results.csv"'},
        )
    return envelope(
        payload,
        warnings=[
            DATASET_WARNING,
            UNMATCHED_DISCLAIMER,
            "Expired, suspended, and cancelled values appear only when the matched record states them.",
        ],
    )
