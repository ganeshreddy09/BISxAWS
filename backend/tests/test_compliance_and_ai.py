"""Retrieval, citations, mock mode, and Bedrock client boundaries."""

from __future__ import annotations

import json
import asyncio

import boto3
import pytest

from app.ai.provider import BedrockProvider, build_provider
from app.ai.cost_guard import LocalAIUsageStore, ProtectedAI
from app.config import Settings
from app.core.auth import Principal
from app.core.errors import APIError
from app.core.workloads import Workload


def run_fake_provider(provider, settings, operation, *args):
    async def run():
        guard = ProtectedAI(provider, settings, LocalAIUsageStore(10))
        with Workload("test", 1).reserve() as work:
            return await guard.run(work, Principal("test-user", frozenset()), getattr(guard, operation), *args)
    return asyncio.run(run())


def fake_bedrock_settings():
    return Settings(app_env="test", auth_enabled=True, allow_test_ai_client=True, ai_provider="bedrock",
                    jwt_issuer="https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_TestPool",
                    jwt_audience="TestClient123", bedrock_chat_model_id="amazon.nova-micro-v1:0")


def test_sufficient_answer_cites_marking_clause(client):
    response = client.post(
        "/api/v1/compliance/query",
        json={
            "question": "What marking is required on a demo widget?",
            "product_context": {"product_name": "Demo Widget", "category": "synthetic widgets"},
            "use_ai_explanation": True,
        },
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["evidence_status"] == "sufficient"
    assert data["follow_up_questions"] == []
    assert data["model"]["provider"] == "mock"
    assert data["model"]["chat_model_id"] is None
    assert data["model"]["used_generation"] is True
    assert any(item["section"] == "3" and item["page"] == 2 for item in data["citations"])
    assert "SYN-STD-100" in data["answer"] or "batch code" in data["answer"]
    assert "Mock AI provider" in data["answer"]
    assert "official BIS" in data["answer_policy"]


def test_quoted_answer_without_generation(client):
    response = client.post(
        "/api/v1/compliance/query",
        json={
            "question": "What marking is required on a demo widget?",
            "product_context": {"product_name": "Demo Widget", "category": "synthetic widgets"},
            "use_ai_explanation": False,
        },
    )
    data = response.json()["data"]
    assert data["evidence_status"] == "sufficient"
    assert data["model"]["used_generation"] is False
    assert "Mock AI provider" not in data["answer"]
    assert "batch code" in data["answer"]


def test_follow_up_when_product_context_is_missing(client):
    response = client.post(
        "/api/v1/compliance/query",
        json={"question": "What marking is required on a demo widget?", "use_ai_explanation": False},
    )
    data = response.json()["data"]
    assert data["evidence_status"] == "needs_clarification"
    assert len(data["follow_up_questions"]) >= 2
    assert data["citations"]
    assert "Product information is insufficient" in data["answer"]


def test_insufficient_evidence_does_not_invent_clauses(client):
    response = client.post(
        "/api/v1/compliance/query",
        json={
            "question": "How should titanium turbine blades be inspected for creep?",
            "product_context": {
                "product_name": "Turbine blade",
                "category": "aerospace engines",
                "materials": ["titanium"],
            },
        },
    )
    data = response.json()["data"]
    assert data["evidence_status"] == "insufficient"
    assert data["citations"] == []
    assert data["follow_up_questions"] == []
    assert data["answer"].startswith("Insufficient evidence")
    assert "SYN-STD-100" not in data["answer"]
    assert "Clause 9" not in data["answer"]


def test_mock_compliance_does_not_call_boto3(client, monkeypatch):
    def forbid_client(*_args, **_kwargs):
        raise AssertionError("boto3.client was called in mock mode")

    monkeypatch.setattr(boto3, "client", forbid_client)
    response = client.post(
        "/api/v1/compliance/query",
        json={
            "question": "What marking is required on a demo widget?",
            "product_context": {"product_name": "Demo Widget", "category": "synthetic widgets"},
        },
    )
    assert response.status_code == 200
    assert response.json()["data"]["model"]["provider"] == "mock"


def test_short_question_is_rejected(client):
    response = client.post("/api/v1/compliance/query", json={"question": "no"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_bedrock_provider_uses_injected_client_only():
    class FakeBody:
        def read(self):
            return json.dumps({"embedding": [0.2, 0.4], "inputTextTokenCount": 2}).encode("utf-8")

    class FakeRuntime:
        def __init__(self):
            self.calls = []

        def invoke_model(self, **kwargs):
            self.calls.append(("invoke_model", kwargs))
            return {"body": FakeBody()}

        def converse(self, **kwargs):
            self.calls.append(("converse", kwargs))
            return {"output": {"message": {"role": "assistant", "content": [{"text": "Quoted only."}]}},
                    "usage": {"inputTokens": 4, "outputTokens": 2}}

    runtime = FakeRuntime()
    settings = fake_bedrock_settings()
    provider = BedrockProvider(settings, client=runtime)
    assert run_fake_provider(provider, settings, "embed", "demo widget") == [0.2, 0.4]
    assert run_fake_provider(provider, settings, "generate", "system", "passage") == "Quoted only."
    assert runtime.calls[0][1]["modelId"] == settings.bedrock_embed_model_id
    assert runtime.calls[1][1]["modelId"] == "amazon.nova-micro-v1:0"
    assert runtime.calls[1][1]["inferenceConfig"]["temperature"] == 0


def test_bedrock_failure_becomes_provider_error():
    class FailingRuntime:
        def converse(self, **_kwargs):
            raise RuntimeError("network down")

    settings = fake_bedrock_settings()
    provider = BedrockProvider(settings, client=FailingRuntime())
    with pytest.raises(APIError) as caught:
        run_fake_provider(provider, settings, "generate", "system", "passage")
    assert caught.value.status_code == 503
    assert caught.value.code == "AI_PROVIDER_ERROR"
    assert "secret" not in caught.value.message.lower()


def test_provider_factory_defaults_to_mock():
    assert build_provider(Settings(ai_provider="mock")).name == "mock"
    with pytest.raises(RuntimeError):
        build_provider(Settings(ai_provider="other"))
