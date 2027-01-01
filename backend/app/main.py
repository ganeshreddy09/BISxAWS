"""FastAPI application and Lambda handler."""

from __future__ import annotations

import logging
import time
import uuid

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum

from app.api.routes import bulk_verify, certifications, compliance, dashboard, health, manufacturers, standards, trust_ledger
from app.ai.provider import build_provider
from app.ai.cost_guard import AIUsageStore, ProtectedAI, build_ai_usage_store
from app.ai.rag import RagIndex
from app.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging_config import configure_logging
from app.core.quotas import (QuotaOperations, QuotaStore, build_quota_store, require_bulk_quota, require_compliance_quota,
                             require_reader_quota)
from app.core.request_limits import RequestBodyLimitMiddleware
from app.core.workloads import Workload
from app.repositories.factory import build_repository
from app.services.storage import build_store

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, quota_store: QuotaStore | None = None,
               ai_usage_store: AIUsageStore | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.validate_auth_configuration()
    quotas = build_quota_store(settings, quota_store)
    configure_logging(settings.log_level)
    repository = build_repository(settings)
    store = build_store(settings)
    provider = ProtectedAI(build_provider(settings), settings, build_ai_usage_store(settings, ai_usage_store))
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
        docs_url=None if settings.auth_enabled else "/docs",
        redoc_url=None if settings.auth_enabled else "/redoc",
        openapi_url=None if settings.auth_enabled else "/openapi.json",
    )
    app.add_middleware(RequestBodyLimitMiddleware, max_bytes=settings.max_request_bytes)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list(),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
    )
    app.state.settings = settings
    app.state.quota_store = quotas
    app.state.quota_operations = QuotaOperations(settings.quota_store_max_in_flight)
    app.state.bulk_workload = Workload("bulk", settings.bulk_max_concurrent)
    app.state.document_workload = Workload("documents", settings.document_max_concurrent)
    app.state.compliance_workload = Workload("compliance", settings.compliance_max_concurrent)
    app.state.repo = repository
    app.state.store = store
    app.state.ai = provider
    app.state.rag = RagIndex(provider, documents, settings.rag_max_documents, settings.rag_max_chunks,
                             settings.rag_max_document_chars)
    register_exception_handlers(app)
    app.include_router(health.router)
    for router in (dashboard.router, manufacturers.router, certifications.router, trust_ledger.router):
        app.include_router(router, dependencies=[Depends(require_reader_quota)])
    app.include_router(standards.router)
    app.include_router(bulk_verify.router, dependencies=[Depends(require_bulk_quota)])
    app.include_router(compliance.router, dependencies=[Depends(require_compliance_quota)])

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
_lambda_adapter = Mangum(app)


def handler(event, context):
    if not app.state.settings.auth_enabled:
        raise RuntimeError("Lambda requires authentication to be enabled.")
    return _lambda_adapter(event, context)
