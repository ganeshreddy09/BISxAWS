"""Compliance Navigator query."""

from __future__ import annotations

from fastapi import APIRouter, Request
from starlette.responses import JSONResponse

from app.config import COPYRIGHT_NOTICE, DATASET_WARNING
from app.core.auth import require_analyst
from app.core.request_limits import parse_json_body
from app.schemas.common import envelope
from app.schemas.requests import ComplianceQueryRequest, validate_request_limits
from app.services.compliance import answer_query

router = APIRouter(prefix="/api/v1", tags=["ComplianceNavigator"])


@router.post("/compliance/query", openapi_extra={"requestBody": {"required": True, "content": {
    "application/json": {"schema": ComplianceQueryRequest.model_json_schema()}
}}})
async def compliance_query(request: Request):
    # Router dependencies authorize the analyst before the body is read.
    state = request.app.state
    with state.compliance_workload.reserve() as work:
        payload = await parse_json_body(request, ComplianceQueryRequest)
        validate_request_limits(payload, state.settings)
        return await state.ai.run(work, require_analyst(request), _answer_and_render,
                                  state.repo, state.rag, state.ai, state.settings, payload.model_dump())


def _answer_and_render(repo, rag, ai, settings, payload):
    result = answer_query(repo, rag, ai, settings, payload)
    return JSONResponse(envelope(result, warnings=[DATASET_WARNING, COPYRIGHT_NOTICE]))
