"""StandardChange document comparison."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.config import COPYRIGHT_NOTICE, DATASET_WARNING
from app.core.errors import APIError
from app.schemas.common import envelope
from app.schemas.requests import StandardCompareRequest
from app.services.standard_change import compare_texts, extract_upload
from app.utils.pagination import paginate

router = APIRouter(prefix="/api/v1", tags=["StandardChange"])


@router.get("/standards")
def list_standards(
    request: Request,
    q: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict:
    rows = [item.model_dump() for item in request.app.state.repo.list_standards()]
    if q and q.strip():
        query = q.strip().casefold()
        rows = [item for item in rows if query in item["standard_id"].casefold()
                or query in item["designation"].casefold()
                or query in (item["title"] or "").casefold()]
    page_rows, meta = paginate(rows, page, page_size)
    return envelope(page_rows, warnings=[
        "Sourced standard metadata is not a current-status determination or a standard document. Verify current details with BIS.",
        COPYRIGHT_NOTICE,
    ], meta=meta)


@router.post("/standards/compare")
async def compare_standards(request: Request) -> dict:
    content_type = request.headers.get("content-type", "")
    if "multipart/form-data" in content_type:
        return envelope(await _from_multipart(request), warnings=[DATASET_WARNING, COPYRIGHT_NOTICE])
    if "application/json" in content_type or content_type == "":
        payload = await _parse_json_compare(request)
        return envelope(_from_json(request, payload), warnings=[DATASET_WARNING, COPYRIGHT_NOTICE])
    raise APIError(415, "UNSUPPORTED_MEDIA_TYPE", "Use application/json or multipart/form-data.")


async def _parse_json_compare(request: Request) -> StandardCompareRequest:
    from pydantic import ValidationError

    try:
        raw = await request.json()
    except Exception as exc:
        raise APIError(400, "INVALID_REQUEST", "The compare body is not valid JSON.") from exc
    try:
        return StandardCompareRequest.model_validate(raw)
    except ValidationError as exc:
        details = [
            {
                "loc": [str(part) for part in err.get("loc", [])],
                "msg": str(err.get("msg", "")),
                "type": str(err.get("type", "")),
            }
            for err in exc.errors()
        ]
        raise APIError(422, "VALIDATION_ERROR", "Request validation failed.", details) from exc


def _from_json(request: Request, payload: StandardCompareRequest) -> dict:
    repo = request.app.state.repo
    text_a, id_a, label_a, extra_warnings = _resolve_side(
        repo, payload.document_id_a, payload.text_a, payload.label_a, "A"
    )
    text_b, id_b, label_b, extra_b = _resolve_side(
        repo, payload.document_id_b, payload.text_b, payload.label_b, "B"
    )
    result = compare_texts(text_a, text_b, label_a, label_b, id_a, id_b)
    result["extraction_warnings"] = extra_warnings + extra_b + result["extraction_warnings"]
    if payload.explain_implications:
        result["implications"] = request.app.state.ai.generate(
            "Explain only the clause changes in the user message. Do not invent BIS requirements.",
            _implication_prompt(result),
        )
    return result


async def _from_multipart(request: Request) -> dict:
    form = await request.form()
    file_a = form.get("file_a")
    file_b = form.get("file_b")
    if file_a is None or file_b is None or not hasattr(file_a, "read") or not hasattr(file_b, "read"):
        raise APIError(400, "INVALID_REQUEST", "Multipart comparison requires file_a and file_b.")
    settings = request.app.state.settings
    data_a = await file_a.read(settings.max_upload_bytes + 1)
    data_b = await file_b.read(settings.max_upload_bytes + 1)
    if len(data_a) > settings.max_upload_bytes or len(data_b) > settings.max_upload_bytes:
        raise APIError(413, "FILE_TOO_LARGE", f"Each document must be at most {settings.max_upload_bytes} bytes.")
    text_a, warnings_a = extract_upload(getattr(file_a, "filename", "") or "", data_a)
    text_b, warnings_b = extract_upload(getattr(file_b, "filename", "") or "", data_b)
    label_a = str(form.get("label_a") or getattr(file_a, "filename", None) or "Document A")
    label_b = str(form.get("label_b") or getattr(file_b, "filename", None) or "Document B")
    result = compare_texts(text_a, text_b, label_a, label_b)
    result["extraction_warnings"] = warnings_a + warnings_b + result["extraction_warnings"]
    explain = str(form.get("explain_implications") or "").lower() in {"1", "true", "yes"}
    if explain:
        result["implications"] = request.app.state.ai.generate(
            "Explain only the clause changes in the user message. Do not invent BIS requirements.",
            _implication_prompt(result),
        )
    return result


def _resolve_side(repo, document_id: str | None, text: str | None, label: str, side: str):
    warnings: list[str] = []
    if document_id:
        document = repo.get_document(document_id)
        if document is None:
            raise APIError(404, "NOT_FOUND", f"Document {document_id} was not found in the loaded corpus.")
        resolved_label = label if label not in {"Document A", "Document B"} else f"{document.name} {document.edition}"
        warnings.append(document.copyright_note)
        return document.text, document.document_id, resolved_label, warnings
    if text and text.strip():
        warnings.append("Caller-supplied text was compared. The service does not check that the caller is licensed to hold it.")
        return text, None, label, warnings
    raise APIError(400, "INVALID_REQUEST", f"Provide document_id_{side.lower()} or text_{side.lower()}.")


def _implication_prompt(result: dict) -> str:
    lines = [
        "These clause changes came from the supplied documents. Discuss only this text.",
        "State that this is not an official BIS compliance determination.",
    ]
    for change in result["changes"]:
        if change["change_type"] == "unchanged":
            continue
        lines.append(
            f"{change['change_type']} clause {change['clause_id']} "
            f"page_a={change['page_a']} page_b={change['page_b']} "
            f"text_a={change['text_a']} text_b={change['text_b']}"
        )
    return "\n".join(lines)
