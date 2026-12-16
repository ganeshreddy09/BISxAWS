"""Runtime configuration. Secrets are never declared or logged."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "BIS Nexus API"
    app_version: str = "0.1.0"
    app_env: str = "local"
    data_backend: str = "memory"
    ai_provider: str = "mock"
    aws_region: str = "ap-south-1"
    bedrock_region: str = "ap-south-1"
    bedrock_chat_model_id: str = "amazon.nova-micro-v1:0"
    bedrock_embed_model_id: str = "amazon.titan-embed-text-v2:0"
    dynamodb_table_name: str = "bis-nexus-mvp"
    dynamodb_endpoint_url: str | None = None
    s3_bucket_name: str = "bis-nexus-mvp-documents"
    s3_endpoint_url: str | None = None
    local_data_dir: str = ""
    cors_origins: str = "http://localhost:5173,http://localhost:3000"
    max_upload_bytes: int = 1_048_576
    max_bulk_rows: int = 1000
    log_level: str = "INFO"
    retrieval_score_threshold: float = 0.25
    retrieval_top_k: int = 4

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    def resolved_data_dir(self) -> Path:
        if self.local_data_dir:
            return Path(self.local_data_dir)
        return Path(__file__).resolve().parents[1] / "var"


@lru_cache
def get_settings() -> Settings:
    return Settings()


DATASET_WARNING = (
    "Records served by this local MVP are synthetic demonstration data unless a "
    "record's provenance says otherwise. They are not official BIS records."
)

COPYRIGHT_NOTICE = (
    "BIS standards are copyrighted. This service compares and retrieves only documents "
    "the caller supplies or the synthetic illustrative text shipped with this demo. "
    "It does not download standards, bypass access controls, or reproduce official "
    "BIS clause text from model memory."
)

UNMATCHED_DISCLAIMER = (
    "An unmatched, unknown, ambiguous, or duplicate result is not evidence of fraud, "
    "non-compliance, or absence from an official BIS register."
)

INSUFFICIENT_EVIDENCE_MESSAGE = (
    "Insufficient evidence: no retrieved passage scored above the configured threshold. "
    "No standard clause and no official BIS requirement has been inferred."
)
