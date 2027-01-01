"""StandardChange document comparison."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from pydantic import ValidationError
from starlette.responses import JSONResponse

from app.config import COPYRIGHT_NOTICE, DATASET_WARNING
from app.core.auth import require_analyst
from app.core.errors import APIError
from app.core.quotas import require_document_quota, require_reader_quota
from app.core.request_limits import bounded_multipart, read_upload, parse_json_body
from app.schemas.common import envelope
from app.schemas.requests import StandardCompareRequest, validate_request_limits, validate_filter
from app.services.standard_change import compare_texts, extract_upload
from app.utils.pagination import paginate

router = APIRouter(prefix="/api/v1", tags=["StandardChange"])


@router.get("/standards", dependencies=[Depends(require_reader_quota)])
def list_standards(
    request: Request,
    q: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1, le=1000000),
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


@router.post("/standards/compare", dependencies=[Depends(require_document_quota)], openapi_extra={
    "requestBody": {"required": True, "content": {
        "application/json": {"schema": StandardCompareRequest.model_json_schema()},
        "multipart/form-data": {"schema": {"type": "object", "required": ["file_a", "file_b"], "properties": {
            "file_a": {"type": "string", "format": "binary"}, "file_b": {"type": "string", "format": "binary"},
            "label_a": {"type": "string"}, "label_b": {"type": "string"},
            "explain_implications": {"type": "boolean"}}}}
    }}
})
async def compare_standards(request: Request):
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type == "multipart/form-data":
        with request.app.state.document_workload.reserve() as work:
            return await _from_multipart(request, work)
    if content_type == "application/json" or content_type == "":
        with request.app.state.document_workload.reserve() as work:
            payload = await parse_json_body(request, StandardCompareRequest)
            validate_request_limits(payload, request.app.state.settings)
            return await request.app.state.ai.run(work, require_analyst(request), _render_comparison, _from_json, request, payload)
    raise APIError(415, "UNSUPPORTED_MEDIA_TYPE", "Use application/json or multipart/form-data.")


def _from_json(request: Request, payload: StandardCompareRequest) -> dict:
    repo = request.app.state.repo
    text_a, id_a, label_a, extra_warnings = _resolve_side(
        repo, payload.document_id_a, payload.text_a, payload.label_a, "A"
    )
    text_b, id_b, label_b, extra_b = _resolve_side(
        repo, payload.document_id_b, payload.text_b, payload.label_b, "B"
    )
    validate_filter(label_a, "label_a", request.app.state.settings.max_label_chars)
    validate_filter(label_b, "label_b", request.app.state.settings.max_label_chars)
    limit = request.app.state.settings.max_extracted_text_chars
    if len(text_a) > limit or len(text_b) > limit:
        raise APIError(413, "DOCUMENT_TOO_LARGE", "Document text exceeds the configured limit.")
    result = compare_texts(text_a, text_b, label_a, label_b, id_a, id_b,
                           max_clauses=request.app.state.settings.max_document_clauses)
    result["extraction_warnings"] = extra_warnings + extra_b + result["extraction_warnings"]
    if payload.explain_implications:
        result["implications"] = request.app.state.ai.generate(
            "Explain only the clause changes in the user message. Do not invent BIS requirements.",
            _implication_prompt(result),
        )
    return result


async def _from_multipart(request: Request, work) -> dict:
    settings = request.app.state.settings
    async with bounded_multipart(request, {"file_a", "file_b", "label_a", "label_b", "explain_implications"},
                                 max_files=2, max_fields=3) as form:
        if form.get("file_a") is None or form.get("file_b") is None:
            raise APIError(400, "INVALID_REQUEST", "Multipart comparison requires file_a and file_b.")
        name_a, _, data_a = await read_upload(form.get("file_a"), settings.max_upload_bytes)
        name_b, _, data_b = await read_upload(form.get("file_b"), settings.max_upload_bytes)
        try:
            options = StandardCompareRequest(label_a=form.get("label_a") or name_a,
                                             label_b=form.get("label_b") or name_b,
                                             explain_implications=form.get("explain_implications") or False)
        except ValidationError:
            raise APIError(422, "VALIDATION_ERROR", "Invalid comparison options.") from None
        validate_request_limits(options, settings)
    return await request.app.state.ai.run(work, require_analyst(request), _render_comparison, _compare_uploaded,
                                           request, name_a, data_a, name_b, data_b, options, settings)


def _render_comparison(function, *args):
    return JSONResponse(envelope(function(*args), warnings=[DATASET_WARNING, COPYRIGHT_NOTICE]))


def _compare_uploaded(request, name_a, data_a, name_b, data_b, options, settings):
    text_a, warnings_a = extract_upload(name_a, data_a, settings)
    text_b, warnings_b = extract_upload(name_b, data_b, settings)
    label_a, label_b = options.label_a, options.label_b
    result = compare_texts(text_a, text_b, label_a, label_b, max_clauses=settings.max_document_clauses)
    result["extraction_warnings"] = warnings_a + warnings_b + result["extraction_warnings"]
    if options.explain_implications:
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
