"""Isolated app instances for tests. No AWS clients are created."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        app_env="local",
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
