"""Mock and Bedrock providers.

Mock mode is the default and does not import a Bedrock client. Bedrock mode calls
the Converse API for explanations and InvokeModel for Titan embeddings. Callers
must opt in with AI_PROVIDER=bedrock. This module never reads secret keys.
"""

from __future__ import annotations

import json
import logging
import os

from app.config import Settings
from app.ai.cost_guard import TokenUsage
from app.ai.invocation import consume_permit
from app.core.errors import APIError
from app.utils.text import cosine_dense, sparse_embed

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You explain only the passages included in the user message. "
    "If those passages do not answer the question, say that the evidence is insufficient. "
    "Do not invent BIS clause numbers, standard text, certification status, or official requirements. "
    "Do not treat synthetic demo text as an official Indian Standard."
)


class MockProvider:
    """Offline mock. Unconfigured instances are also used as unit test doubles."""
    name = "mock"
    uses_bedrock = False

    def __init__(self, settings=None):
        self.settings = settings

    def _check_enabled(self, permit, operation, args, max_output):
        settings = getattr(self, "settings", None)
        if settings is not None and not settings.ai_enabled:
            raise APIError(503, "AI_DISABLED", "AI processing is disabled.")
        if settings is not None:
            consume_permit(permit, settings, operation, args, max_output)

    def embed(self, text: str, *, _permit=None):
        self._check_enabled(_permit, "embed", (text,), 0)
        return sparse_embed(text)

    def generate(self, system: str, user: str, *, _permit=None) -> str:
        self._check_enabled(_permit, "generate", (system, user), self.settings.ai_max_output_tokens
                            if getattr(self, "settings", None) is not None else 0)
        return (
            "Mock AI provider (no Bedrock call). "
            "The text below is the evidence prompt, returned without added requirements.\n"
            + user
        )


class BedrockProvider:
    name = "bedrock"
    uses_bedrock = True

    def __init__(self, settings: Settings, client=None):
        self.settings = settings
        self._client = client
        self._injected = client is not None

    def test_client_allowed(self):
        return (self._injected and self.settings.allow_test_ai_client and self.settings.app_env == "test"
                and "AWS_LAMBDA_FUNCTION_NAME" not in os.environ and "PYTEST_CURRENT_TEST" in os.environ
                and not type(self._client).__module__.startswith(("botocore.", "boto3.")))

    def embed(self, text: str, *, _permit=None) -> list[float]:
        return self.embed_with_usage(text, _permit=_permit)[0]

    def embed_with_usage(self, text: str, *, _permit=None):
        if len(text) > 8000:
            raise APIError(422, "AI_INPUT_LIMIT_EXCEEDED", "AI input exceeds the configured limit.")
        body = json.dumps({"inputText": text, "dimensions": 256, "normalize": True})
        try:
            response = self._runtime(_permit, "embed", (text,), 0).invoke_model(
                modelId=self.settings.bedrock_embed_model_id,
                body=body,
                accept="application/json",
                contentType="application/json",
            )
            payload = json.loads(response["body"].read())
        except APIError:
            raise
        except Exception as exc:
            logger.warning("Bedrock embedding failed type=%s", type(exc).__name__)
            raise APIError(
                503,
                "AI_PROVIDER_ERROR",
                "The configured AI provider could not embed text. Local mock mode does not call Amazon Bedrock.",
            ) from exc
        embedding = payload.get("embedding")
        if not isinstance(embedding, list):
            raise APIError(503, "AI_PROVIDER_ERROR", "The embedding model returned an unexpected payload.")
        return [float(value) for value in embedding], TokenUsage(input_tokens=payload.get("inputTextTokenCount"))

    def generate(self, system: str, user: str, *, _permit=None) -> str:
        return self.generate_with_usage(system, user, self.settings.ai_max_output_tokens, _permit=_permit)[0]

    def generate_with_usage(self, system: str, user: str, max_tokens: int, *, _permit=None):
        try:
            response = self._runtime(_permit, "generate", (system, user), max_tokens).converse(
                modelId=self.settings.bedrock_chat_model_id,
                system=[{"text": system or SYSTEM_PROMPT}],
                messages=[{"role": "user", "content": [{"text": user}]}],
                inferenceConfig={"maxTokens": max_tokens, "temperature": 0},
            )
        except APIError:
            raise
        except Exception as exc:
            logger.warning("Bedrock converse failed type=%s", type(exc).__name__)
            raise APIError(
                503,
                "AI_PROVIDER_ERROR",
                "The configured AI provider could not complete the request. Local mock mode does not call Amazon Bedrock.",
            ) from exc
        content = response.get("output", {}).get("message", {}).get("content", [])
        texts = [block.get("text", "") for block in content if isinstance(block, dict)]
        answer = "\n".join(part for part in texts if part).strip()
        if not answer:
            raise APIError(503, "AI_PROVIDER_ERROR", "The chat model returned an empty response.")
        usage = response.get("usage") or {}
        return answer, TokenUsage(usage.get("inputTokens"), usage.get("outputTokens"))

    def _runtime(self, permit=None, operation=None, args=(), max_output=0):
        if not self.settings.ai_enabled:
            raise APIError(503, "AI_DISABLED", "AI processing is disabled.")
        if self._injected and not self.test_client_allowed():
            raise APIError(503, "AI_DISABLED", "Injected AI clients are restricted to tests.")
        if not self._injected and (not self.settings.allow_live_ai or self.settings.app_env in {"local", "test"}
                or "AWS_LAMBDA_FUNCTION_NAME" not in os.environ or "PYTEST_CURRENT_TEST" in os.environ):
            raise APIError(503, "AI_DISABLED", "Live AI is disabled.")
        if operation == "generate" and not 1 <= max_output <= self.settings.ai_max_output_tokens:
            raise APIError(503, "AI_OUTPUT_LIMIT_EXCEEDED", "AI output exceeds the configured limit.")
        consume_permit(permit, self.settings, operation, args, max_output)
        if self._injected:
            return self._client
        if self._client is not None:
            return self._client
        import boto3
        from botocore.config import Config

        self._client = boto3.client("bedrock-runtime", region_name=self.settings.bedrock_region,
                                    config=Config(connect_timeout=min(3, self.settings.ai_timeout_seconds),
                                                  read_timeout=self.settings.ai_timeout_seconds,
                                                  retries={"mode": "standard", "total_max_attempts": 1}))
        return self._client


def build_provider(settings: Settings):
    if settings.ai_provider == "mock":
        return MockProvider(settings)
    if settings.ai_provider == "bedrock":
        return BedrockProvider(settings)
    raise RuntimeError(f"Unsupported AI_PROVIDER '{settings.ai_provider}'.")


def similarity(left, right) -> float:
    if isinstance(left, dict) and isinstance(right, dict):
        from app.utils.text import cosine_sparse

        return cosine_sparse(left, right)
    if isinstance(left, list) and isinstance(right, list):
        return cosine_dense(left, right)
    return 0.0
