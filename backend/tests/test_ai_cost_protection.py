"""Local AI budgets, deadlines, accounting and authorization regressions."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock

import boto3
import pytest
from pydantic import ValidationError

from app.ai.cost_guard import (LocalAIUsageStore, ProtectedAI, SharedAIUsageStore, TokenUsage, UsageTicket,
                               build_ai_usage_store, estimate_tokens)
from app.ai.provider import BedrockProvider, MockProvider
from app.ai.rag import RagIndex
from app.config import Settings
from app.core.auth import Principal
from app.core.errors import APIError
from app.core.quotas import QuotaIdentity
from app.core.workloads import Workload as WorkloadPool
from app.main import create_app
from app.models.domain import CorpusDocument
from test_api_quotas import client_for, settings


def config(**kwargs):
    return Settings(app_env="test", auth_enabled=True,
                    jwt_issuer="https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_TestPool",
                    jwt_audience="TestClient123", **kwargs)


class Workload(WorkloadPool):
    async def run(self, function, *args):
        with self.reserve() as lease:
            return await lease.run(function, *args)


class Counting(MockProvider):
    def __init__(self):
        self.calls = []
        self.embeds = []
        self.lock = Lock()

    def embed(self, text):
        with self.lock:
            self.embeds.append(text)
        return super().embed(text)

    def generate_with_usage(self, system, user, max_tokens):
        with self.lock:
            self.calls.append((system, user, max_tokens))
        return "answer", TokenUsage(3, 2)


def principal(subject="user-1"):
    return Principal(subject, frozenset({"bis/analyst"}))


async def generate(guard, work, subject="user-1", text="question"):
    return await guard.run(work, principal(subject), guard.generate, "system", text)


def test_budget_reset_independent_users_and_atomic_consumption():
    now = [59.0]
    store = LocalAIUsageStore(10, clock=lambda: now[0])
    identity = QuotaIdentity("issuer", "one")
    def reserve(_):
        return store.reserve(identity, "generate", 5, 10, 3, 60)
    with ThreadPoolExecutor(max_workers=12) as pool:
        assert sum(isinstance(ticket, UsageTicket) for ticket in pool.map(reserve, range(40))) == 3
    assert store.reserve(QuotaIdentity("issuer", "two"), "embed", 1, 0, 3, 60)
    now[0] = 60
    assert reserve(0)


def test_per_user_budget_and_output_limit():
    async def exercise():
        provider = Counting()
        cfg = config(ai_user_invocations=1, ai_max_output_tokens=17)
        guard = ProtectedAI(provider, cfg, LocalAIUsageStore(10))
        work = Workload("test", 2)
        assert await generate(guard, work) == "answer"
        with pytest.raises(APIError, match="budget") as caught:
            await generate(guard, work)
        assert caught.value.code == "AI_BUDGET_EXCEEDED"
        assert await generate(guard, work, "user-2") == "answer"
        assert [call[2] for call in provider.calls] == [17, 17]
    asyncio.run(exercise())


def test_input_limit_kill_switch_and_missing_identity():
    async def exercise():
        provider = Counting()
        work = Workload("test", 1)
        cfg = config(ai_max_input_tokens=3)
        guard = ProtectedAI(provider, cfg, LocalAIUsageStore(10))
        assert estimate_tokens("éé") == 4
        with pytest.raises(APIError) as caught:
            await generate(guard, work, text="x" * 10)
        assert caught.value.code == "AI_INPUT_LIMIT_EXCEEDED"
        disabled = ProtectedAI(provider, config(ai_enabled=False), LocalAIUsageStore(10))
        with pytest.raises(APIError) as caught:
            await generate(disabled, work)
        assert caught.value.code == "AI_DISABLED"
        for identity in (None, principal("bad\nidentity"), principal("x" * 257)):
            with pytest.raises(APIError):
                await guard.run(work, identity, guard.generate, "a", "b")
        with pytest.raises(APIError) as caught:
            guard.generate("a", "b")
        assert caught.value.code == "AI_CONTEXT_REQUIRED"
        assert not provider.calls and not provider.embeds
    asyncio.run(exercise())


@pytest.mark.parametrize("failure", ["reserve", "record", "invalid", "provider"])
def test_accounting_and_provider_fail_closed(failure):
    class Store(LocalAIUsageStore):
        def reserve(self, *args):
            if failure == "reserve":
                raise RuntimeError("private")
            if failure == "invalid":
                return "bad"
            return super().reserve(*args)
        def record(self, *args):
            if failure == "record":
                raise RuntimeError("private")
    class Provider(Counting):
        def generate_with_usage(self, *args):
            if failure == "provider":
                raise RuntimeError("private")
            return super().generate_with_usage(*args)
    async def exercise():
        provider = Provider()
        guard = ProtectedAI(provider, config(), Store(10))
        with pytest.raises(APIError) as caught:
            await generate(guard, Workload("test", 1))
        assert caught.value.code == ("AI_PROVIDER_ERROR" if failure == "provider" else "AI_ACCOUNTING_UNAVAILABLE")
        assert "private" not in caught.value.message
        if failure in {"reserve", "invalid"}:
            assert not provider.calls
    asyncio.run(exercise())


def test_timeout_and_cancellation_hold_slot_until_worker_finishes():
    async def exercise(cancel):
        entered, release, finished = Event(), Event(), Event()
        class Blocking(Counting):
            def generate_with_usage(self, *args):
                entered.set()
                try:
                    assert release.wait(5)
                    return super().generate_with_usage(*args)
                finally:
                    finished.set()
        provider = Blocking()
        guard = ProtectedAI(provider, config(ai_max_concurrent=1, ai_timeout_seconds=0.15), LocalAIUsageStore(10))
        work = Workload("test", 2)
        try:
            task = asyncio.create_task(generate(guard, work))
            assert await asyncio.to_thread(entered.wait, 3)
            if cancel:
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            else:
                with pytest.raises(APIError) as caught:
                    await task
                assert caught.value.code == "AI_DEADLINE_EXCEEDED"
            with pytest.raises(APIError) as caught:
                await generate(guard, work, "other")
            assert caught.value.code == "AI_BUSY"
            assert not provider.calls
        finally:
            release.set()
            assert await asyncio.to_thread(finished.wait, 3)
    asyncio.run(exercise(False))
    asyncio.run(exercise(True))


def test_cancel_during_accounting_never_invokes_provider():
    async def exercise():
        entered, release, completed = Event(), Event(), Event()
        class SlowStore(LocalAIUsageStore):
            def reserve(self, *args):
                entered.set()
                assert release.wait(5)
                try:
                    return super().reserve(*args)
                finally:
                    completed.set()
        provider = Counting()
        guard = ProtectedAI(provider, config(), SlowStore(10))
        try:
            task = asyncio.create_task(generate(guard, Workload("test", 1)))
            assert await asyncio.to_thread(entered.wait, 3)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            release.set()
            assert await asyncio.to_thread(completed.wait, 3)
        # Wait for the AI worker to release its slot before checking calls.
        assert await asyncio.to_thread(guard._slots.acquire, True, 3)
        guard._slots.release()
        assert not provider.calls and not provider.embeds
    asyncio.run(exercise())


def test_embedding_and_generation_share_budget_and_record_usage():
    class Ledger(LocalAIUsageStore):
        def __init__(self):
            super().__init__(10)
            self.usage = []
        def record(self, ticket, usage):
            self.usage.append(usage)
    async def exercise():
        provider, store = Counting(), Ledger()
        guard = ProtectedAI(provider, config(ai_user_invocations=2), store)
        work = Workload("test", 1)
        assert await guard.run(work, principal(), guard.embed, "widget")
        assert await generate(guard, work) == "answer"
        with pytest.raises(APIError) as caught:
            await guard.run(work, principal(), guard.embed, "another")
        assert caught.value.code == "AI_BUDGET_EXCEEDED"
        assert len(provider.embeds) == len(provider.calls) == 1
        assert store.usage == [TokenUsage(), TokenUsage(3, 2)]
    asyncio.run(exercise())


def test_bedrock_adapter_passes_output_limit_and_reports_usage():
    class Runtime:
        def converse(self, **kwargs):
            assert kwargs["inferenceConfig"]["maxTokens"] == 23
            return {"output": {"message": {"content": [{"text": "answer"}]}},
                    "usage": {"inputTokens": 7, "outputTokens": 2}}
    async def exercise():
        cfg = config(allow_test_ai_client=True, ai_max_output_tokens=23)
        guard = ProtectedAI(BedrockProvider(cfg, client=Runtime()), cfg, LocalAIUsageStore(10))
        assert await generate(guard, Workload("test", 1)) == "answer"
    asyncio.run(exercise())


@pytest.mark.parametrize("usage,output,code", [
    (TokenUsage(101, 1), "ok", "AI_INPUT_LIMIT_EXCEEDED"),
    (TokenUsage(1, 1), "x" * 1000, "AI_OUTPUT_LIMIT_EXCEEDED"),
    (TokenUsage(1, 11), "ok", "AI_OUTPUT_LIMIT_EXCEEDED"),
    (TokenUsage(None, 1), "ok", "AI_PROVIDER_ERROR"),
    (TokenUsage(1, None), "ok", "AI_PROVIDER_ERROR"),
    (TokenUsage(-1, 1), "ok", "AI_PROVIDER_ERROR"),
    (TokenUsage(True, 1), "ok", "AI_PROVIDER_ERROR"),
    (TokenUsage("1", 1), "ok", "AI_PROVIDER_ERROR"),
    (TokenUsage(10_000_001, 1), "ok", "AI_PROVIDER_ERROR"),
    (TokenUsage(1, 0), "ok", "AI_PROVIDER_ERROR"),
    (None, "ok", "AI_PROVIDER_ERROR"),
])
def test_reported_usage_and_independent_output_limits(usage, output, code):
    class Provider(Counting):
        def generate_with_usage(self, *args):
            self.calls.append(args)
            return output, usage
    async def exercise():
        provider = Provider()
        guard = ProtectedAI(provider, config(ai_max_input_tokens=100, ai_max_output_tokens=10,
                                            ai_user_invocations=1), LocalAIUsageStore(10))
        work = Workload("test", 1)
        with pytest.raises(APIError) as caught:
            await generate(guard, work)
        assert caught.value.code == code
        with pytest.raises(APIError) as caught:
            await generate(guard, work)
        assert caught.value.code == "AI_BUDGET_EXCEEDED" and len(provider.calls) == 1
    asyncio.run(exercise())


@pytest.mark.parametrize("declaration", ["true", "false", 1, 0, [], {}, None, object()])
def test_nonboolean_shared_declarations_rejected(declaration):
    class Store:
        shared = declaration
    with pytest.raises(ValueError, match="boolean"):
        build_ai_usage_store(config(), Store())
    cfg = Settings(app_env="production", auth_enabled=True,
                   jwt_issuer="https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_TestPool",
                   jwt_audience="TestClient123")
    with pytest.raises(ValueError, match="boolean"):
        build_ai_usage_store(cfg, Store())


def test_local_store_cannot_claim_shared_in_nonlocal_mode():
    class Mislabelled(LocalAIUsageStore):
        shared = True
    cfg = Settings(app_env="production", auth_enabled=True,
                   jwt_issuer="https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_TestPool",
                   jwt_audience="TestClient123")
    with pytest.raises(ValueError, match="shared store"):
        build_ai_usage_store(cfg, Mislabelled(10))


def production_config(**kwargs):
    return Settings(app_env="production", auth_enabled=True,
                    jwt_issuer="https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_TestPool",
                    jwt_audience="TestClient123", **kwargs)


def test_wrapped_local_and_direct_nonlocal_construction_rejected():
    class Wrapped(SharedAIUsageStore):
        def __init__(self):
            self.local = LocalAIUsageStore(10)
        def reserve(self, *args):
            return self.local.reserve(*args)
        def record(self, *args):
            return self.local.record(*args)
    cfg = production_config()
    for store in (Wrapped(), Wrapped(), LocalAIUsageStore(10)):
        with pytest.raises(ValueError, match="shared store"):
            build_ai_usage_store(cfg, store)
        with pytest.raises(ValueError, match="shared store"):
            ProtectedAI(MockProvider(cfg), cfg, store)
    # A declaration and ABC implementation alone cannot register an adapter.
    with pytest.raises(ValueError):
        build_ai_usage_store(config(), Wrapped())


def test_reviewed_adapter_contract_shares_index_budget_in_test(monkeypatch):
    import app.ai.cost_guard as guard_module
    class ReviewedStub(SharedAIUsageStore):
        def __init__(self, backend):
            self.backend = backend
        def reserve(self, *args):
            return self.backend.reserve(*args)
        def record(self, *args):
            return self.backend.record(*args)
    # Simulate a reviewed adapter over a shared test backend. No real store is approved.
    monkeypatch.setattr(guard_module, "_APPROVED_SHARED_STORE_TYPES", frozenset({ReviewedStub}))
    cfg = production_config(ai_index_invocations=1)
    backend = LocalAIUsageStore(10)
    a = ProtectedAI(MockProvider(cfg), cfg, ReviewedStub(backend))
    b = ProtectedAI(MockProvider(cfg), cfg, ReviewedStub(backend))
    from app.core.quotas import QuotaIdentity
    from app.ai.cost_guard import _INDEX_IDENTITY
    assert a._store.reserve(_INDEX_IDENTITY, "index_embed", 1, 0, 1, 60)
    assert b._store.reserve(_INDEX_IDENTITY, "index_embed", 1, 0, 1, 60) is None
    assert b._store.reserve(QuotaIdentity(cfg.jwt_issuer, "reader"), "generate", 1, 1, 1, 60)
    class Subclass(ReviewedStub):
        pass
    with pytest.raises(ValueError):
        ProtectedAI(MockProvider(cfg), cfg, Subclass(backend))


@pytest.mark.parametrize("environment", ["local", "production", "lambda", "no_opt_in", "no_pytest"])
def test_injected_runtime_restricted(monkeypatch, environment):
    cfg = config(allow_test_ai_client=True)
    if environment == "local":
        cfg.app_env = "local"
    elif environment == "production":
        cfg.app_env = "production"
    elif environment == "lambda":
        monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "test")
    elif environment == "no_opt_in":
        cfg.allow_test_ai_client = False
    else:
        monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    class Runtime:
        def converse(self, **kwargs):
            pytest.fail("Injected runtime was called")
        def invoke_model(self, **kwargs):
            pytest.fail("Injected runtime was called")
    provider = BedrockProvider(cfg, client=Runtime())
    for operation in (lambda: provider.generate("s", "u"), lambda: provider.embed("u")):
        with pytest.raises(APIError) as caught:
            operation()
        assert caught.value.code == "AI_DISABLED"


def test_raw_provider_requires_bound_permit_even_in_test():
    cfg = config(allow_test_ai_client=True)
    class Runtime:
        def converse(self, **kwargs):
            pytest.fail("Unaccounted runtime call")
        def invoke_model(self, **kwargs):
            pytest.fail("Unaccounted runtime call")
    for provider in (BedrockProvider(cfg, client=Runtime()), MockProvider(cfg)):
        for call in (lambda: provider.generate("s", "u"), lambda: provider.embed("u")):
            with pytest.raises(APIError) as caught:
                call()
            assert caught.value.code == "AI_INVOCATION_REQUIRED"
    with pytest.raises(APIError) as caught:
        BedrockProvider(cfg, client=Runtime()).generate_with_usage("s", "u", 999999)
    assert caught.value.code == "AI_OUTPUT_LIMIT_EXCEEDED"


@pytest.mark.parametrize("capacity", [0, -1, 100001, float("inf"), float("nan"), True, "10"])
def test_local_store_capacity_is_strictly_bounded(capacity):
    with pytest.raises(ValueError):
        LocalAIUsageStore(capacity)


def test_session_cannot_invoke_another_guard():
    async def exercise():
        cfg = config()
        a = ProtectedAI(Counting(), cfg, LocalAIUsageStore(10))
        b = ProtectedAI(Counting(), cfg, LocalAIUsageStore(10))
        with pytest.raises(APIError) as caught:
            await a.run(Workload("test", 1), principal(), b.generate, "s", "u")
        assert caught.value.code == "AI_CONTEXT_REQUIRED"
    asyncio.run(exercise())


def test_http_ai_paths_use_accounting_and_provider_permits(tmp_path, monkeypatch):
    import io
    import json
    class Runtime:
        def __init__(self):
            self.calls = []
        def invoke_model(self, **kwargs):
            self.calls.append("embed")
            return {"body": io.BytesIO(json.dumps({"embedding": [1.0, 0.0], "inputTextTokenCount": 1}).encode())}
        def converse(self, **kwargs):
            self.calls.append("generate")
            return {"output": {"message": {"content": [{"text": "Evidence only."}]}},
                    "usage": {"inputTokens": 1, "outputTokens": 2}}
    class Ledger(LocalAIUsageStore):
        def __init__(self):
            super().__init__(100)
            self.operations = []
        def reserve(self, identity, operation, *args):
            self.operations.append(operation)
            return super().reserve(identity, operation, *args)
    runtime, ledger = Runtime(), Ledger()
    monkeypatch.setattr(boto3, "client", lambda *a, **k: pytest.fail("Live client created"))
    monkeypatch.setattr("app.main.build_provider", lambda cfg: BedrockProvider(cfg, client=runtime))
    app = create_app(settings(tmp_path, allow_test_ai_client=True), ai_usage_store=ledger)
    async def exercise():
        async with client_for(app, "analyst", "analyst") as analyst:
            response = await analyst.post("/api/v1/compliance/query", json={
                "question": "What marking is required on a demo widget?",
                "product_context": {"product_name": "Widget", "category": "Demo"}})
            assert response.status_code == 200 and response.json()["data"]["model"]["used_generation"]
            for kwargs in ({"json": {"text_a": "CLAUSE 1 A\nOld", "text_b": "CLAUSE 1 A\nNew",
                                      "explain_implications": True}},
                           {"files": {"file_a": ("a.txt", b"CLAUSE 1 A\nOld"),
                                      "file_b": ("b.txt", b"CLAUSE 1 A\nNew")},
                            "data": {"explain_implications": "true"}}):
                assert (await analyst.post("/api/v1/standards/compare", **kwargs)).status_code == 200
        assert ledger.operations.count("index_embed") > 0
        assert ledger.operations.count("embed") == 1
        assert ledger.operations.count("generate") == 3
        assert len(runtime.calls) == len(ledger.operations)
    asyncio.run(exercise())


def test_local_store_expiration_capacity_and_concurrency():
    now = [0.0]
    store = LocalAIUsageStore(2, clock=lambda: now[0])
    one, two, three = (QuotaIdentity("issuer", str(i)) for i in range(3))
    assert store.reserve(one, "embed", 1, 0, 3, 60)
    assert store.reserve(two, "embed", 1, 0, 3, 60)
    with pytest.raises(RuntimeError, match="capacity"):
        store.reserve(three, "embed", 1, 0, 3, 60)
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(t is not None for t in pool.map(lambda _: store.reserve(one, "embed", 1, 0, 3, 60), range(20))) == 2
    now[0] = 60
    assert store.reserve(three, "embed", 1, 0, 3, 60)
    assert store.reserve(one, "embed", 1, 0, 3, 60)
    now[0] = 59
    assert store.reserve(one, "embed", 1, 0, 3, 60)
    assert len(store._counts) == len(store._expiry) == 2


def test_disable_during_accounting_prevents_provider_admission():
    async def exercise():
        entered, release = Event(), Event()
        class Store(LocalAIUsageStore):
            def reserve(self, *args):
                entered.set()
                assert release.wait(5)
                return super().reserve(*args)
        provider = Counting()
        guard = ProtectedAI(provider, config(), Store(10))
        try:
            task = asyncio.create_task(generate(guard, Workload("test", 1)))
            assert await asyncio.to_thread(entered.wait, 3)
            guard.set_enabled(False)
            release.set()
            with pytest.raises(APIError) as caught:
                await task
            assert caught.value.code == "AI_DISABLED" and not provider.calls
        finally:
            release.set()
    asyncio.run(exercise())


def test_direct_providers_reject_disabled_ai():
    class Runtime:
        def converse(self, **kwargs):
            pytest.fail("Disabled provider invoked")
        def invoke_model(self, **kwargs):
            pytest.fail("Disabled provider invoked")
    cfg = config(ai_enabled=False)
    for provider in (BedrockProvider(cfg, client=Runtime()), MockProvider(cfg)):
        with pytest.raises(APIError) as caught:
            provider.generate("system", "user")
        assert caught.value.code == "AI_DISABLED"
        with pytest.raises(APIError) as caught:
            provider.embed("widget")
        assert caught.value.code == "AI_DISABLED"


@pytest.mark.parametrize("text", ["!" * 12, "😀" * 4, "漢" * 5, "\ud800"])
def test_dense_or_invalid_utf8_rejected_before_provider(text):
    async def exercise():
        provider = Counting()
        guard = ProtectedAI(provider, config(ai_max_input_tokens=10), LocalAIUsageStore(10))
        with pytest.raises(APIError) as caught:
            await guard.run(Workload("test", 1), principal(), guard.embed, text)
        assert caught.value.code in {"AI_INPUT_LIMIT_EXCEEDED", "AI_INPUT_INVALID"}
        assert not provider.embeds
    asyncio.run(exercise())


def test_index_budget_separate_and_failed_rebuilds_remain_bounded():
    async def exercise():
        provider = Counting()
        cfg = config(ai_user_invocations=1, ai_index_invocations=2)
        guard = ProtectedAI(provider, cfg, LocalAIUsageStore(10))
        docs = [CorpusDocument(document_id=str(i), name="Demo", edition="1", classification="synthetic_demo",
                               copyright_note="Synthetic", text="CLAUSE 1 Marking\nWidget batch code.") for i in range(3)]
        rag = RagIndex(guard, docs)
        work = Workload("test", 1)
        for _ in range(3):
            with pytest.raises(APIError) as caught:
                await guard.run(work, principal(), rag.ensure_index)
            assert caught.value.code == "AI_INDEX_BUDGET_EXCEEDED"
            assert rag._snapshot is None
        assert len(provider.embeds) == 2
        assert await generate(guard, work) == "answer"
        assert len(provider.calls) == 1
    asyncio.run(exercise())


def test_index_worker_is_nonqueuing_and_holds_slot_until_completion():
    async def exercise():
        entered, release = Event(), Event()
        class Provider(Counting):
            def embed(self, text):
                entered.set()
                assert release.wait(5)
                return super().embed(text)
        provider = Provider()
        guard = ProtectedAI(provider, config(ai_max_concurrent=2), LocalAIUsageStore(10))
        work = Workload("test", 2)
        try:
            task = asyncio.create_task(guard.run(work, principal(), guard.embed_index, "widget"))
            assert await asyncio.to_thread(entered.wait, 3)
            with pytest.raises(APIError) as caught:
                await guard.run(work, principal("other"), guard.embed_index, "other")
            assert caught.value.code == "AI_INDEX_BUSY"
            release.set()
            assert await task
            assert len(provider.embeds) == 1
        finally:
            release.set()
    asyncio.run(exercise())


def test_output_byte_limit_counts_utf8_bytes():
    class Provider(Counting):
        def generate_with_usage(self, *args):
            return "😀😀", TokenUsage(2, 1)
    async def exercise():
        guard = ProtectedAI(Provider(), config(ai_max_output_bytes=7), LocalAIUsageStore(10))
        with pytest.raises(APIError) as caught:
            await generate(guard, Workload("test", 1))
        assert caught.value.code == "AI_OUTPUT_LIMIT_EXCEEDED"
    asyncio.run(exercise())


def test_missing_embedding_usage_fails_closed():
    class Provider(Counting):
        def embed_with_usage(self, text):
            return [0.1], TokenUsage()
    async def exercise():
        guard = ProtectedAI(Provider(), config(), LocalAIUsageStore(10))
        with pytest.raises(APIError) as caught:
            await guard.run(Workload("test", 1), principal(), guard.embed, "widget")
        assert caught.value.code == "AI_PROVIDER_ERROR"
    asyncio.run(exercise())


def test_nonlocal_requires_shared_accounting():
    cfg = Settings(app_env="production", auth_enabled=True,
                   jwt_issuer="https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_TestPool",
                   jwt_audience="TestClient123")
    assert build_ai_usage_store(cfg) is None
    with pytest.raises(ValueError, match="shared store"):
        build_ai_usage_store(cfg, LocalAIUsageStore(10))
    async def exercise():
        provider = Counting()
        guard = ProtectedAI(MockProvider(cfg), cfg, None)
        with pytest.raises(APIError) as caught:
            await generate(guard, Workload("test", 1))
        assert caught.value.code == "AI_ACCOUNTING_UNAVAILABLE" and not provider.calls
    asyncio.run(exercise())


def test_authentication_and_disabled_ai_never_call_provider(tmp_path, monkeypatch):
    provider = Counting()
    monkeypatch.setattr("app.main.build_provider", lambda _: provider)
    monkeypatch.setattr(boto3, "client", lambda *a, **k: pytest.fail("Live client created"))
    app = create_app(settings(tmp_path, ai_enabled=False))
    async def exercise():
        async with client_for(app, None) as anonymous, client_for(app, "reader") as reader, \
                client_for(app, "analyst", "analyst") as analyst:
            body = {"question": "What marking is required?"}
            assert (await anonymous.post("/api/v1/compliance/query", json=body,
                                         headers={"X-User-Id": "analyst"})).status_code == 401
            assert (await reader.post("/api/v1/compliance/query", json=body)).status_code == 403
            response = await analyst.post("/api/v1/compliance/query", json=body)
            assert response.status_code == 503 and response.json()["error"]["code"] == "AI_DISABLED"
            assert (await analyst.post("/api/v1/standards/compare", json={"text_a": "a", "text_b": "b"})).status_code == 200
        assert not provider.calls and not provider.embeds
    asyncio.run(exercise())


def test_live_provider_cannot_create_client_locally(monkeypatch):
    monkeypatch.setattr(boto3, "client", lambda *a, **k: pytest.fail("Live client created"))
    provider = BedrockProvider(config(ai_provider="bedrock"))
    with pytest.raises(APIError) as caught:
        provider._runtime()
    assert caught.value.code == "AI_DISABLED"
    with pytest.raises(ValueError):
        config(allow_live_ai=True)


@pytest.mark.parametrize("name,low,high", [
    ("ai_user_invocations", 1, 10000), ("ai_budget_window_seconds", 1, 86400),
    ("ai_max_input_tokens", 1, 100000), ("ai_max_output_tokens", 1, 4096),
    ("ai_max_concurrent", 1, 16), ("ai_timeout_seconds", 0.05, 120),
    ("ai_local_max_entries", 1, 100000),
    ("ai_max_output_bytes", 1, 1048576), ("ai_index_invocations", 1, 10000),
    ("ai_index_window_seconds", 1, 86400),
])
def test_config_bounds(name, low, high):
    for value in (low, high):
        assert getattr(config(**{name: value}), name) == value
    for value in (low - 1, high + 1, float("nan"), float("inf")):
        with pytest.raises(ValidationError):
            config(**{name: value})
