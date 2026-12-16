"""Liveness."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.schemas.common import envelope

router = APIRouter(tags=["Health"])


@router.get("/health")
def health(request: Request) -> dict:
    settings = request.app.state.settings
    return envelope(
        {
            "status": "ok",
            "mode": settings.app_env,
            "data_backend": settings.data_backend,
            "ai_provider": settings.ai_provider,
            "version": settings.app_version,
        }
    )
