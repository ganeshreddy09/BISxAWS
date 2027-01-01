"""Regression coverage for bounded work and validation."""

import asyncio
from threading import Event

import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.core.errors import APIError
from app.core.workloads import Workload
from app.main import create_app
from app.services.bulk_verify import verify_csv


def test_bulk_cache_preserves_rows_and_type_hints(client, monkeypatch):
    repo = client.app.state.repo
    original = repo.list_certifications
    calls = []

    def counted(**kwargs):
        calls.append(kwargs)
        return original(**kwargs)

    monkeypatch.setattr(repo, "list_certifications", counted)
    data = (b"identifier,identifier_type\ncml-1000001,\nCM/L-1000001,cml\n"
            b"CM/L-1000001,crs\nCM/L-1000001,cml\n")
    result = verify_csv(repo, "rows.csv", "text/csv", data, 10, max_lookups=1)["results"]
    assert len(calls) == 1
    assert [r["row_number"] for r in result] == [2, 3, 4, 5]
    assert [r["category"] for r in result] == ["duplicate"] * 4
    assert [r["verification_outcome"] for r in result] == ["matched", "matched", "unknown", "matched"]


def test_bulk_lookup_budget_rejects_before_queries(client, monkeypatch):
    repo = client.app.state.repo
    monkeypatch.setattr(repo, "list_certifications", lambda **kw: pytest.fail("Unexpected query"))
    with pytest.raises(APIError) as exc:
        verify_csv(repo, "rows.csv", None, b"identifier\nCM/L-1000001\nCM/L-1000002\n", 10, max_lookups=1)
    assert exc.value.code == "TOO_MANY_LOOKUPS"


@pytest.mark.parametrize("row", [b'abc"def', b'"abc"x', b'"abc', b'abc,"x"z'])
def test_invalid_csv_quotes(client, row):
    with pytest.raises(APIError) as exc:
        verify_csv(client.app.state.repo, "x.csv", None, b"identifier\n" + row, 10)
    assert exc.value.code == "INVALID_FILE"


def test_csv_quoted_multiline_and_escaped_quotes(client):
    result = verify_csv(client.app.state.repo, "x.csv", None,
                        b'identifier,manufacturer_name\r\nCM/L-1000001,"A, ""B""\r\nC"\r\n', 1)
    assert result["results"][0]["submitted_manufacturer_name"] == 'A, "B"\r\nC'


def test_validation_limits_and_error_details(client):
    url = "/api/v1/compliance/query"
    response = client.post(url, json={"question": "test question", "document_ids": [None] * 10000})
    assert response.status_code == 422
    assert len(response.json()["error"]["details"]) == 1
    response = client.post(url, json={"question": "test question", "document_ids": [None] * 100})
    assert response.status_code == 422
    assert len(response.json()["error"]["details"]) == 20
    for path in (url, "/api/v1/standards/compare"):
        response = client.post(path, content=b"{", headers={"content-type": "application/json"})
        assert response.status_code == 400 and response.json()["error"]["code"] == "INVALID_JSON"


def test_label_limits_include_defaults_and_explicit_values(tmp_path):
    from fastapi.testclient import TestClient
    app = create_app(Settings(app_env="test", auth_enabled=False, allow_local_unauthenticated=True,
                              local_data_dir=str(tmp_path), max_label_chars=3))
    client = TestClient(app)
    url = "/api/v1/standards/compare"
    assert client.post(url, json={"text_a": "a", "text_b": "b"}).status_code == 422
    assert client.post(url, json={"text_a": "a", "text_b": "b", "label_a": "abc", "label_b": "xyz"}).status_code == 200
    assert client.post(url, json={"text_a": "a", "text_b": "b", "label_a": "abcd", "label_b": "xyz"}).status_code == 422


@pytest.mark.parametrize("route", ["bulk", "document"])
def test_concurrent_requests_are_rejected_without_queue(tmp_path, monkeypatch, route):
    from app.api.routes import bulk_verify, standards
    started, release = Event(), Event()
    app = create_app(Settings(app_env="test", auth_enabled=False, allow_local_unauthenticated=True,
                              local_data_dir=str(tmp_path), bulk_max_concurrent=1, document_max_concurrent=1))
    if route == "bulk":
        original = bulk_verify.verify_csv

        def blocked(*args, **kwargs):
            started.set()
            assert release.wait(10)
            return original(*args, **kwargs)

        monkeypatch.setattr(bulk_verify, "verify_csv", blocked)
    else:
        original = standards._from_json

        def blocked(*args, **kwargs):
            started.set()
            assert release.wait(10)
            return original(*args, **kwargs)

        monkeypatch.setattr(standards, "_from_json", blocked)

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            async def post():
                if route == "bulk":
                    return await client.post("/api/v1/bulk-verify", files={"file": ("x.csv", b"identifier\nA\n")})
                return await client.post("/api/v1/standards/compare", json={"text_a": "a", "text_b": "b"})

            first = asyncio.create_task(post())
            try:
                assert await asyncio.to_thread(started.wait, 10)
                response = await post()
                assert response.status_code == 503 and response.json()["error"]["code"] == "WORKLOAD_BUSY"
            finally:
                release.set()
            assert (await first).status_code == 200
            assert (await post()).status_code == 200

    asyncio.run(exercise())


def test_cancelled_waiter_keeps_slot_until_worker_finishes():
    from threading import BoundedSemaphore
    started, release, freed = Event(), Event(), Event()
    workload = Workload("test", 1)
    original = BoundedSemaphore(1)

    class TrackedSlots:
        def acquire(self, **kwargs):
            return original.acquire(**kwargs)

        def release(self):
            original.release()
            freed.set()

    workload._slots = TrackedSlots()

    def blocked():
        started.set()
        assert release.wait(10)

    async def exercise():
        async def run():
            with workload.reserve() as lease:
                await lease.run(blocked)
        task = asyncio.create_task(run())
        try:
            assert await asyncio.to_thread(started.wait, 10)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            with pytest.raises(APIError):
                with workload.reserve():
                    pass
        finally:
            release.set()
        assert await asyncio.to_thread(freed.wait, 10)
        with workload.reserve():
            pass

    asyncio.run(exercise())


def test_workload_releases_slot_after_failure():
    workload = Workload("test", 1)

    def fail():
        raise ValueError("test failure")

    async def exercise():
        with pytest.raises(ValueError):
            with workload.reserve() as lease:
                await lease.run(fail)
        with workload.reserve() as lease:
            assert await lease.run(lambda: "ok") == "ok"

    asyncio.run(exercise())


def test_unisolated_pdf_is_local_opt_in_only(monkeypatch, client):
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    with pytest.raises(ValidationError):
        Settings(app_env="production", allow_unisolated_pdf_local=True)
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "test")
    with pytest.raises(ValidationError):
        Settings(app_env="test", allow_unisolated_pdf_local=True)
    from app.services.standard_change import extract_upload
    with pytest.raises(APIError) as exc:
        extract_upload("x.pdf", b"%PDF-1.7", client.app.state.settings)
    assert exc.value.code == "PDF_DISABLED"
