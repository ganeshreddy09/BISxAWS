"""FastAPI application and Lambda handler."""

from __future__ import annotations

import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum

from app.api.routes import bulk_verify, certifications, compliance, dashboard, health, manufacturers, standards, trust_ledger
from app.ai.provider import build_provider
from app.ai.rag import RagIndex
from app.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging_config import configure_logging
from app.repositories.factory import build_repository
from app.services.storage import build_store

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    repository = build_repository(settings)
    store = build_store(settings)
    provider = build_provider(settings)
    # Defer DynamoDB reads until retrieval, avoiding network I/O at cold start.
    documents = repository.list_documents() if settings.data_backend == "memory" else repository.list_documents
    if settings.app_env == "local" and settings.data_backend == "memory":
        for document in documents:
            store.put_text(f"documents/{document.document_id}.txt", document.text)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        summary="Local BIS Nexus backend MVP.",
        description=(
            "Certification discovery, bulk identifier checks, document comparison, "
            "passage-grounded compliance questions, and source-linked notice timelines. "
            "The default dataset is synthetic. Official BIS records are not included. "
            "Amazon Bedrock is not called unless AI_PROVIDER=bedrock."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list(),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
    )
    app.state.settings = settings
    app.state.repo = repository
    app.state.store = store
    app.state.ai = provider
    app.state.rag = RagIndex(provider, documents, settings.rag_max_documents, settings.rag_max_chunks,
                             settings.rag_max_document_chars)
    register_exception_handlers(app)
    app.include_router(health.router)
    app.include_router(dashboard.router)
    app.include_router(manufacturers.router)
    app.include_router(certifications.router)
    app.include_router(bulk_verify.router)
    app.include_router(standards.router)
    app.include_router(compliance.router)
    app.include_router(trust_ledger.router)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        response.headers["X-Request-ID"] = request_id
        logger.info("%s %s %s %sms", request.method, request.url.path, response.status_code, elapsed_ms)
        return response

    return app


app = create_app()
handler = Mangum(app)
