"""Regression tests for aggregate bulk work and response budgets."""

import asyncio
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.core.errors import APIError
from app.main import create_app
from app.repositories.dynamodb_repo import DynamoRepository
from app.services.bulk_response import render_bulk_response
from app.services.bulk_verify import verify_csv


class CertificationTable:
    def __init__(self, records, page_size=1):
        self.records = records
        self.page_size = page_size
        self.calls = []

    def query(self, **kwargs):
        self.calls.append(kwargs)
        start = int(kwargs.get("ExclusiveStartKey", {}).get("SK", "0"))
        end = min(len(self.records), start + min(self.page_size, kwargs["Limit"]))
        items = [{"PK": "CERTIFICATION", "SK": str(i), "manufacturer_id": row.manufacturer_id,
                  "payload": row.model_dump()} for i, row in enumerate(self.records[start:end], start=start)]
        result = {"Items": items, "ScannedCount": len(items)}
        if end < len(self.records):
            result["LastEvaluatedKey"] = {"PK": "CERTIFICATION", "SK": str(end)}
        return result


def test_aggregate_pages_and_items_fail_without_partial_results(client):
    records = client.app.state.repo.list_certifications()[:3]
    table = CertificationTable(records)
    repo = DynamoRepository(table)
    data = ("identifier\n" + "\n".join(row.identifier for row in records)).encode()
    for limits in ({"max_query_pages": 2}, {"max_query_items": 2}):
        table.calls.clear()
        with pytest.raises(APIError) as exc:
            verify_csv(repo, "x.csv", None, data, 10, **limits)
        assert exc.value.code == "BULK_QUERY_LIMIT_EXCEEDED"
        assert len(table.calls) == 2


def test_dynamo_partition_read_once_for_distinct_and_duplicate_rows(client):
    records = client.app.state.repo.list_certifications()[:3]
    table = CertificationTable(records, page_size=2)
    data = ("identifier\n" + "\n".join([r.identifier for r in records] + [records[0].identifier])).encode()
    result = verify_csv(DynamoRepository(table), "x.csv", None, data, 10)
    assert len(table.calls) == 2
    assert [r["identifier"] for r in result["results"]] == [r.identifier for r in records] + [records[0].identifier]
    assert result["results"][0]["verification_outcome"] == result["results"][-1]["verification_outcome"]


@pytest.mark.parametrize("hint", ["", "cml", "CM/L"])
def test_valid_and_empty_hints(client, hint):
    result = verify_csv(client.app.state.repo, "x.csv", None,
                        f"identifier,identifier_type\nCM/L-1000001,{hint}\n".encode(), 10)
    assert result["results"][0]["verification_outcome"] == "matched"


def test_unknown_hint_is_rejected_before_lookup(client, monkeypatch):
    monkeypatch.setattr(client.app.state.repo, "list_certifications", lambda **kw: pytest.fail("lookup"))
    with pytest.raises(APIError) as exc:
        verify_csv(client.app.state.repo, "x.csv", None, b"identifier,identifier_type\nCM/L-1000001,crss\n", 10)
    assert exc.value.code == "INVALID_TYPE_HINT"


@pytest.mark.parametrize("limit", ["max_result_rows", "max_certification_ids", "max_manufacturer_ids"])
def test_repeated_rows_count_toward_response_budgets(client, limit):
    data = b"identifier\nCM/L-1000001\nCM/L-1000001\n"
    with pytest.raises(APIError) as exc:
        verify_csv(client.app.state.repo, "x.csv", None, data, 10, **{limit: 1})
    assert exc.value.code == "BULK_RESPONSE_LIMIT_EXCEEDED"


@pytest.mark.parametrize("csv_download", [False, True])
def test_encoded_response_exact_byte_boundary(client, csv_download):
    from app.schemas.common import envelope
    from app.services.bulk_verify import results_to_csv

    payload = verify_csv(client.app.state.repo, "x.csv", None, "identifier\n=é\n".encode(), 10)
    if csv_download:
        expected = results_to_csv(payload).encode()
    else:
        payload = envelope(payload, warnings=["é\n\""])
        expected = render_bulk_response(payload, csv_download=False, max_bytes=100000)
    assert render_bulk_response(payload, csv_download=csv_download, max_bytes=len(expected)) == expected
    with pytest.raises(APIError) as exc:
        render_bulk_response(payload, csv_download=csv_download, max_bytes=len(expected) - 1)
    assert exc.value.code == "BULK_RESPONSE_LIMIT_EXCEEDED"


@pytest.mark.parametrize("download", [False, True])
def test_http_response_budget_errors_for_both_formats(tmp_path, download):
    app = create_app(Settings(app_env="test", auth_enabled=False, allow_local_unauthenticated=True,
                              local_data_dir=str(tmp_path), max_bulk_response_bytes=1024))
    with TestClient(app) as client:
        response = client.post("/api/v1/bulk-verify", params={"download": "csv"} if download else {},
                               files={"file": ("x.csv", b"identifier\n" + b"CM/L-1000001\n" * 20)})
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "BULK_RESPONSE_LIMIT_EXCEEDED"


def test_compliance_admission_covers_rendering(tmp_path, monkeypatch):
    from app.api.routes import compliance
    started, release = Event(), Event()
    original = compliance._answer_and_render

    def blocked(*args):
        started.set()
        assert release.wait(10)
        return original(*args)

    monkeypatch.setattr(compliance, "_answer_and_render", blocked)
    app = create_app(Settings(app_env="test", auth_enabled=False, allow_local_unauthenticated=True,
                              local_data_dir=str(tmp_path), compliance_max_concurrent=1))

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            async def post():
                return await client.post("/api/v1/compliance/query", json={"question": "What is required?"})
            task = asyncio.create_task(post())
            try:
                assert await asyncio.to_thread(started.wait, 10)
                busy = await post()
                assert busy.status_code == 503 and busy.json()["error"]["code"] == "WORKLOAD_BUSY"
            finally:
                release.set()
            assert (await task).status_code == 200
            assert (await post()).status_code == 200
    asyncio.run(exercise())


@pytest.mark.parametrize("download", [False, True])
def test_bulk_admission_covers_rendering(tmp_path, monkeypatch, download):
    from app.api.routes import bulk_verify
    started, release = Event(), Event()
    original = bulk_verify.render_bulk_response

    def blocked(*args, **kwargs):
        started.set()
        assert release.wait(10)
        return original(*args, **kwargs)

    monkeypatch.setattr(bulk_verify, "render_bulk_response", blocked)
    app = create_app(Settings(app_env="test", auth_enabled=False, allow_local_unauthenticated=True,
                              local_data_dir=str(tmp_path), bulk_max_concurrent=1))

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            async def post():
                return await client.post("/api/v1/bulk-verify", params={"download": "csv"} if download else {},
                                         files={"file": ("x.csv", b"identifier\nBAD\n")})
            task = asyncio.create_task(post())
            try:
                assert await asyncio.to_thread(started.wait, 10)
                assert (await post()).status_code == 503
            finally:
                release.set()
            assert (await task).status_code == 200
    asyncio.run(exercise())


def test_slow_multipart_times_out_and_releases_slot(tmp_path):
    app = create_app(Settings(app_env="test", auth_enabled=False, allow_local_unauthenticated=True,
                              local_data_dir=str(tmp_path), bulk_max_concurrent=1, request_body_read_timeout_seconds=0.05))

    async def exercise():
        async def slow_body():
            yield b'--boundary\r\nContent-Disposition: form-data; name="file"; filename="x.csv"\r\n\r\n'
            await asyncio.Event().wait()

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/api/v1/bulk-verify", content=slow_body(),
                                         headers={"content-type": "multipart/form-data; boundary=boundary"})
            assert response.status_code == 408 and response.json()["error"]["code"] == "UPLOAD_TIMEOUT"
            response = await client.post("/api/v1/bulk-verify", files={"file": ("x.csv", b"identifier\nBAD\n")})
            assert response.status_code == 200
    asyncio.run(exercise())


def test_slow_compliance_json_times_out_and_releases_slot(tmp_path):
    app = create_app(Settings(app_env="test", auth_enabled=False, allow_local_unauthenticated=True,
                              local_data_dir=str(tmp_path), compliance_max_concurrent=1,
                              request_body_read_timeout_seconds=0.05))

    async def exercise():
        async def slow_body():
            yield b'{"question":'
            await asyncio.Event().wait()

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/api/v1/compliance/query", content=slow_body(),
                                         headers={"content-type": "application/json"})
            assert response.status_code == 408 and response.json()["error"]["code"] == "REQUEST_READ_TIMEOUT"
            response = await client.post("/api/v1/compliance/query", json={"question": "What is required?"})
            assert response.status_code == 200
    asyncio.run(exercise())
