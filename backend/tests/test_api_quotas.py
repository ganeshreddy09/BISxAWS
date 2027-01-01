"""Local quota, authorization, failure and cancellation regressions."""

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.core.quotas import LocalQuotaStore, QuotaDecision, QuotaIdentity, QuotaRule, QuotaStoreError
from app.main import create_app

ISSUER = "https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_TestPool"


def settings(tmp_path, **overrides):
    return Settings(app_env="test", auth_enabled=True, jwt_issuer=ISSUER, jwt_audience="TestClient123",
                    data_backend="memory", ai_provider="mock", local_data_dir=str(tmp_path), **overrides)


def with_identity(app, subject="user-1", role="reader"):
    async def wrapped(scope, receive, send):
        scope = dict(scope)
        if subject is not None:
            claims = {"sub": subject, "iss": ISSUER, "client_id": "TestClient123", "token_use": "access",
                      "exp": int(time.time()) + 3600, "scope": "bis/analyst" if role == "analyst" else "bis/read",
                      "cognito:groups": ["BIS-Analyst"] if role == "analyst" else []}
            scope["aws.event"] = {"version": "2.0", "requestContext": {
                "http": {"method": scope["method"]}, "authorizer": {"jwt": {"claims": claims}}}}
        await app(scope, receive, send)
    return wrapped


def client_for(app, subject="user-1", role="reader"):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=with_identity(app, subject, role)),
                             base_url="http://test")


def test_user_quotas_roles_and_error_shape(tmp_path):
    store = LocalQuotaStore(100, clock=lambda: 125)
    app = create_app(settings(tmp_path, quota_general_requests=3, quota_bulk_requests=1,
                              quota_compliance_requests=1, quota_document_requests=1), quota_store=store)

    async def exercise():
        async with client_for(app, "reader-1") as reader, client_for(app, "analyst-1", "analyst") as analyst, \
                client_for(app, "reader-2") as other, client_for(app, None) as anonymous:
            assert (await anonymous.get("/health")).status_code == 200
            forged = {"X-User-Id": "analyst-1", "X-Scopes": "bis/analyst", "Authorization": "Bearer forged"}
            assert (await anonymous.get("/api/v1/dashboard", headers=forged)).status_code == 401
            assert (await reader.post("/api/v1/compliance/query", headers=forged, content=b"{" )).status_code == 403
            assert (await reader.get("/api/v1/dashboard")).status_code == 200
            assert (await reader.get("/api/v1/standards")).status_code == 200
            assert (await reader.get("/api/v1/dashboard")).status_code == 200
            denied = await reader.get("/api/v1/dashboard", headers=forged)
            assert denied.status_code == 429 and denied.headers["retry-after"] == "55"
            assert denied.json()["error"] == {"code": "RATE_LIMIT_EXCEEDED", "message": "Request quota exceeded. Retry later.",
                                               "details": [{"retry_after_seconds": 55}]}
            assert (await other.get("/api/v1/dashboard")).status_code == 200
            assert (await analyst.post("/api/v1/compliance/query", json={"question": "What is required?"})).status_code == 200
            # A category rejection does not consume the general quota.
            assert (await analyst.post("/api/v1/compliance/query", json={"question": "What is required?"})).status_code == 429
            assert (await analyst.post("/api/v1/standards/compare", json={"text_a": "a", "text_b": "b"})).status_code == 200
            assert (await analyst.post("/api/v1/bulk-verify", files={"file": ("x.csv", b"identifier\nBAD\n")})).status_code == 200
            assert (await analyst.get("/api/v1/dashboard")).status_code == 429
    asyncio.run(exercise())


@pytest.mark.parametrize("subject", [None, "", "  ", "user\nother", "x" * 257, "é"])
def test_invalid_identity_never_reaches_store_or_workload(tmp_path, subject, monkeypatch):
    class Spy:
        shared = False
        async def consume(self, *args):
            pytest.fail("Invalid identity reached quota store")
    app = create_app(settings(tmp_path), quota_store=Spy())
    monkeypatch.setattr(app.state.bulk_workload, "reserve", lambda: pytest.fail("Workload reserved"))

    async def exercise():
        async with client_for(app, subject, "analyst") as client:
            response = await client.post("/api/v1/bulk-verify", headers={"X-User-Id": "other"}, content=b"invalid")
            assert response.status_code == 401
    asyncio.run(exercise())


def test_expiry_capacity_and_atomic_budgets():
    now = [59.0]
    store = LocalQuotaStore(2, clock=lambda: now[0])
    identity = QuotaIdentity("issuer", "user")
    rules = (QuotaRule("general", 2, 60), QuotaRule("bulk", 1, 60))
    async def exercise():
        assert (await store.consume(identity, rules)).allowed
        assert await store.consume(identity, rules) == QuotaDecision(False, 1)
        assert (await store.consume(identity, rules[:1])).allowed
        with pytest.raises(QuotaStoreError):
            await store.consume(QuotaIdentity("issuer", "other"), rules[:1])
        now[0] = 60
        assert (await store.consume(QuotaIdentity("issuer", "other"), rules)).allowed
        assert not (await store.consume(QuotaIdentity("issuer", "other"), rules)).allowed
    asyncio.run(exercise())


def test_concurrent_consumption_is_atomic():
    store = LocalQuotaStore(100, clock=lambda: 10)
    identity = QuotaIdentity("issuer", "user")
    rules = (QuotaRule("general", 7, 60), QuotaRule("bulk", 7, 60))
    def consume(_):
        return asyncio.run(store.consume(identity, rules)).allowed
    with ThreadPoolExecutor(max_workers=12) as pool:
        assert sum(pool.map(consume, range(50))) == 7


def test_concurrent_http_requests_share_one_user_budget(tmp_path):
    app = create_app(settings(tmp_path, quota_general_requests=5), quota_store=LocalQuotaStore(100, clock=lambda: 10))
    async def exercise():
        async with client_for(app) as client:
            responses = await asyncio.gather(*(client.get("/api/v1/dashboard") for _ in range(20)))
            assert sum(r.status_code == 200 for r in responses) == 5
            assert sum(r.status_code == 429 for r in responses) == 15
    asyncio.run(exercise())


@pytest.mark.parametrize("failure", ["error", "invalid", "timeout"])
def test_store_failures_fail_closed_before_workload(tmp_path, monkeypatch, failure):
    class Broken:
        shared = False
        async def consume(self, *args):
            if failure == "error":
                raise RuntimeError("private backend detail")
            if failure == "timeout":
                await asyncio.Event().wait()
            return "invalid"
    app = create_app(settings(tmp_path, quota_store_timeout_seconds=0.05), quota_store=Broken())
    monkeypatch.setattr(app.state.compliance_workload, "reserve", lambda: pytest.fail("Workload reserved"))

    async def exercise():
        async with client_for(app, role="analyst") as client:
            response = await client.post("/api/v1/compliance/query", content=b"{")
            assert response.status_code == 503 and response.json()["error"]["code"] == "QUOTA_STORE_UNAVAILABLE"
            assert "private" not in response.text
    asyncio.run(exercise())


def test_cancellation_propagates_without_workload_admission(tmp_path, monkeypatch):
    async def exercise():
        started, cancelled = asyncio.Event(), asyncio.Event()
        class Slow:
            shared = False
            async def consume(self, *args):
                started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    cancelled.set()
        app = create_app(settings(tmp_path), quota_store=Slow())
        monkeypatch.setattr(app.state.bulk_workload, "reserve", lambda: pytest.fail("Workload reserved"))
        async with client_for(app, role="analyst") as client:
            task = asyncio.create_task(client.post("/api/v1/bulk-verify", content=b"invalid"))
            await asyncio.wait_for(started.wait(), 2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert cancelled.is_set()
    asyncio.run(exercise())


@pytest.mark.parametrize("allowed", [True, False])
@pytest.mark.parametrize("finish_on_cancel", [True, False])
def test_late_store_decisions_never_admit_or_replace_timeout(tmp_path, allowed, finish_on_cancel):
    async def exercise():
        cancelled, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()

        class Late:
            shared = False
            async def consume(self, *args):
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    cancelled.set()
                    if not finish_on_cancel:
                        await release.wait()
                    return QuotaDecision(allowed, 0 if allowed else 1)
                finally:
                    finished.set()

        app = create_app(settings(tmp_path, quota_store_timeout_seconds=0.05), quota_store=Late())
        async with client_for(app) as client:
            response = await client.get("/api/v1/dashboard")
            assert response.status_code == 503
            assert response.json()["error"]["code"] == "QUOTA_STORE_UNAVAILABLE"
            await asyncio.wait_for(cancelled.wait(), 2)
            release.set()
            await asyncio.wait_for(finished.wait(), 2)
            assert response.status_code == 503
    asyncio.run(exercise())


def test_caller_cancellation_cannot_be_suppressed_by_store(tmp_path, monkeypatch):
    async def exercise():
        started, cancelled, release, finished = (asyncio.Event() for _ in range(4))

        class Suppresses:
            shared = False
            async def consume(self, *args):
                started.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    cancelled.set()
                    await release.wait()
                    return QuotaDecision(True)
                finally:
                    finished.set()

        app = create_app(settings(tmp_path), quota_store=Suppresses())
        monkeypatch.setattr(app.state.bulk_workload, "reserve", lambda: pytest.fail("Workload reserved"))
        async with client_for(app, role="analyst") as client:
            task = asyncio.create_task(client.post("/api/v1/bulk-verify", content=b"invalid"))
            await asyncio.wait_for(started.wait(), 2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            await asyncio.wait_for(cancelled.wait(), 2)
            release.set()
            await asyncio.wait_for(finished.wait(), 2)
    asyncio.run(exercise())


def test_timeout_storm_keeps_abandoned_operations_bounded(tmp_path):
    async def exercise():
        release, all_finished = asyncio.Event(), asyncio.Event()

        class Stuck:
            shared = False
            calls = 0
            completions = 0
            async def consume(self, *args):
                self.calls += 1
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    await release.wait()
                    return QuotaDecision(True)
                finally:
                    self.completions += 1
                    if self.completions == 2:
                        all_finished.set()

        store = Stuck()
        app = create_app(settings(tmp_path, quota_store_timeout_seconds=0.05, quota_store_max_in_flight=2),
                         quota_store=store)
        try:
            async with client_for(app) as client:
                responses = await asyncio.gather(*(client.get("/api/v1/dashboard") for _ in range(20)))
                assert all(r.status_code == 503 for r in responses)
                assert store.calls == 2
                assert (await client.get("/api/v1/dashboard")).json()["error"]["code"] == "QUOTA_STORE_BUSY"
                assert store.calls == 2
                release.set()
                await asyncio.wait_for(all_finished.wait(), 2)
                await asyncio.sleep(0)  # Let completion callbacks release the slots.
                await asyncio.sleep(0)
                assert (await client.get("/api/v1/dashboard")).status_code == 503
                assert store.calls == 3
        finally:
            release.set()
    asyncio.run(exercise())


def test_store_exception_after_timeout_is_retrieved(tmp_path):
    async def exercise():
        finished = asyncio.Event()
        class LateError:
            shared = False
            async def consume(self, *args):
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    raise RuntimeError("late private error")
                finally:
                    finished.set()
        app = create_app(settings(tmp_path, quota_store_timeout_seconds=0.05), quota_store=LateError())
        async with client_for(app) as client:
            response = await client.get("/api/v1/dashboard")
            assert response.status_code == 503 and "private" not in response.text
            await asyncio.wait_for(finished.wait(), 2)
            await asyncio.sleep(0)
            assert not app.state.quota_operations._pending
    asyncio.run(exercise())


def test_nonlocal_requires_shared_store(tmp_path):
    config = Settings(app_env="aws", auth_enabled=True, jwt_issuer=ISSUER, jwt_audience="TestClient123",
                      data_backend="memory", ai_provider="mock", local_data_dir=str(tmp_path))
    with pytest.raises(ValueError, match="shared quota store"):
        create_app(config, quota_store=LocalQuotaStore(10))
    app = create_app(config)
    async def exercise():
        async with client_for(app) as client:
            assert (await client.get("/health")).status_code == 200
            response = await client.get("/api/v1/dashboard")
            assert response.status_code == 503 and response.json()["error"]["code"] == "QUOTA_STORE_UNAVAILABLE"
    asyncio.run(exercise())


@pytest.mark.parametrize(("name", "low", "high"), [
    ("quota_window_seconds", 1, 3600), ("quota_general_requests", 1, 100000),
    ("quota_bulk_requests", 1, 100000), ("quota_compliance_requests", 1, 100000),
    ("quota_document_requests", 1, 100000), ("quota_local_max_entries", 2, 100000),
    ("quota_store_timeout_seconds", 0.05, 10),
    ("quota_store_max_in_flight", 1, 256),
])
def test_quota_configuration_bounds(tmp_path, name, low, high):
    for value in (low, high):
        assert getattr(settings(tmp_path, **{name: value}), name) == value
    for value in (low - 1, high + 1, float("nan"), float("inf")):
        with pytest.raises(ValidationError):
            settings(tmp_path, **{name: value})
