"""Compliance Navigator query."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.config import COPYRIGHT_NOTICE, DATASET_WARNING
from app.schemas.common import envelope
from app.schemas.requests import ComplianceQueryRequest
from app.services.compliance import answer_query

router = APIRouter(prefix="/api/v1", tags=["ComplianceNavigator"])


@router.post("/compliance/query")
def compliance_query(payload: ComplianceQueryRequest, request: Request) -> dict:
    result = answer_query(
        request.app.state.repo,
        request.app.state.rag,
        request.app.state.ai,
        request.app.state.settings,
        payload.model_dump(),
    )
    return envelope(result, warnings=[DATASET_WARNING, COPYRIGHT_NOTICE])
