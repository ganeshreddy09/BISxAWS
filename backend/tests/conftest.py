"""Isolated app instances for tests. No AWS clients are created."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

# The module-level ASGI app is constructed during import. Tests deliberately
# opt into local-only unauthenticated mode before importing it.
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("AUTH_ENABLED", "false")
os.environ.setdefault("ALLOW_LOCAL_UNAUTHENTICATED", "true")

from app.config import Settings
from app.main import create_app


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        app_env="local",
        auth_enabled=False,
        allow_local_unauthenticated=True,
        data_backend="memory",
        ai_provider="mock",
        local_data_dir=str(tmp_path),
        cors_origins="http://localhost:5173",
        max_upload_bytes=1_048_576,
        max_bulk_rows=1000,
        retrieval_score_threshold=0.25,
    )


@pytest.fixture
def client(settings) -> TestClient:
    return TestClient(create_app(settings))
