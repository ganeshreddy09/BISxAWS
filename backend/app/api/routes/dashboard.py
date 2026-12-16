"""Dashboard counts."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.config import DATASET_WARNING
from app.schemas.common import envelope
from app.services.dashboard import build_dashboard

router = APIRouter(prefix="/api/v1", tags=["Dashboard"])


@router.get("/dashboard")
def dashboard(request: Request) -> dict:
    return envelope(build_dashboard(request.app.state.repo), warnings=[DATASET_WARNING])
