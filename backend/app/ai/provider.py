"""Mock and Bedrock providers.

Mock mode is the default and does not import a Bedrock client. Bedrock mode calls
the Converse API for explanations and InvokeModel for Titan embeddings. Callers
must opt in with AI_PROVIDER=bedrock. This module never reads secret keys.
"""

from __future__ import annotations

import json
import logging

from app.config import Settings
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
    name = "mock"
    uses_bedrock = False

    def embed(self, text: str):
        return sparse_embed(text)

    def generate(self, system: str, user: str) -> str:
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

    def embed(self, text: str) -> list[float]:
        body = json.dumps({"inputText": text[:8000], "dimensions": 256, "normalize": True})
        try:
            response = self._runtime().invoke_model(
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
        return [float(value) for value in embedding]

    def generate(self, system: str, user: str) -> str:
        try:
            response = self._runtime().converse(
                modelId=self.settings.bedrock_chat_model_id,
                system=[{"text": system or SYSTEM_PROMPT}],
                messages=[{"role": "user", "content": [{"text": user}]}],
                inferenceConfig={"maxTokens": 800, "temperature": 0},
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
        return answer

    def _runtime(self):
        if self._client is not None:
            return self._client
        import boto3

        self._client = boto3.client("bedrock-runtime", region_name=self.settings.bedrock_region)
        return self._client


def build_provider(settings: Settings):
    if settings.ai_provider == "mock":
        return MockProvider()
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
