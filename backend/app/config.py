"""Runtime configuration. Secrets are never declared or logged."""

from __future__ import annotations

from functools import lru_cache
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "BIS Nexus API"
    app_version: str = "0.1.0"
    app_env: str = "production"
    auth_enabled: bool = True
    allow_local_unauthenticated: bool = False
    jwt_issuer: str | None = None
    jwt_audience: str | None = None
    auth_read_scope: str = "bis/read"
    auth_analyst_scope: str = "bis/analyst"
    auth_analyst_group: str = "BIS-Analyst"
    data_backend: str = "memory"
    ai_provider: str = "mock"
    ai_enabled: bool = True
    allow_live_ai: bool = False
    allow_test_ai_client: bool = False
    ai_user_invocations: int = Field(default=100, ge=1, le=10000)
    ai_budget_window_seconds: int = Field(default=3600, ge=1, le=86400)
    ai_max_input_tokens: int = Field(default=16000, ge=1, le=100000)
    ai_max_output_tokens: int = Field(default=800, ge=1, le=4096)
    ai_max_output_bytes: int = Field(default=32768, ge=1, le=1048576)
    ai_index_invocations: int = Field(default=1000, ge=1, le=10000)
    ai_index_window_seconds: int = Field(default=86400, ge=1, le=86400)
    ai_max_concurrent: int = Field(default=2, ge=1, le=16)
    ai_timeout_seconds: float = Field(default=30, ge=0.05, le=120, allow_inf_nan=False)
    ai_local_max_entries: int = Field(default=10000, ge=1, le=100000)
    aws_region: str = "ap-south-1"
    bedrock_region: str = "ap-south-1"
    bedrock_chat_model_id: str = "amazon.nova-micro-v1:0"
    bedrock_embed_model_id: str = "amazon.titan-embed-text-v2:0"
    dynamodb_table_name: str = "bis-nexus-mvp"
    dynamodb_endpoint_url: str | None = None
    dynamodb_query_max_pages: int = Field(default=100, ge=1, le=1000)
    dynamodb_query_max_items: int = Field(default=10000, ge=1, le=100000)
    dynamodb_connect_timeout_seconds: float = Field(default=3, ge=0.1, le=30, allow_inf_nan=False)
    dynamodb_read_timeout_seconds: float = Field(default=10, ge=0.1, le=60, allow_inf_nan=False)
    dynamodb_total_max_attempts: int = Field(default=3, ge=1, le=5)
    s3_bucket_name: str = "bis-nexus-mvp-documents"
    s3_endpoint_url: str | None = None
    local_data_dir: str = ""
    cors_origins: str = "http://localhost:5173,http://localhost:3000"
    max_upload_bytes: int = Field(default=1_048_576, ge=1, le=16_777_216)
    max_request_bytes: int = Field(default=4_194_304, ge=1, le=33_554_432)
    max_bulk_rows: int = Field(default=1000, ge=1, le=10000)
    max_bulk_lookups: int = Field(default=100, ge=1, le=1000)
    max_bulk_result_rows: int = Field(default=1000, ge=1, le=10000)
    max_bulk_certification_ids: int = Field(default=10000, ge=1, le=100000)
    max_bulk_manufacturer_ids: int = Field(default=10000, ge=1, le=100000)
    max_bulk_response_bytes: int = Field(default=4_194_304, ge=1024, le=16_777_216)
    max_bulk_query_pages: int = Field(default=25, ge=1, le=100)
    max_bulk_query_items: int = Field(default=10000, ge=1, le=100000)
    compliance_max_concurrent: int = Field(default=2, ge=1, le=16)
    request_body_read_timeout_seconds: float = Field(default=15, gt=0, le=120, allow_inf_nan=False)
    bulk_max_concurrent: int = Field(default=2, ge=1, le=16)
    document_max_concurrent: int = Field(default=2, ge=1, le=16)
    quota_window_seconds: int = Field(default=60, ge=1, le=3600)
    quota_general_requests: int = Field(default=600, ge=1, le=100000)
    quota_bulk_requests: int = Field(default=60, ge=1, le=100000)
    quota_compliance_requests: int = Field(default=120, ge=1, le=100000)
    quota_document_requests: int = Field(default=60, ge=1, le=100000)
    quota_local_max_entries: int = Field(default=10000, ge=2, le=100000)
    quota_store_timeout_seconds: float = Field(default=2, ge=0.05, le=10, allow_inf_nan=False)
    quota_store_max_in_flight: int = Field(default=32, ge=1, le=256)
    allow_unisolated_pdf_local: bool = False
    max_csv_field_chars: int = Field(default=512, ge=1, le=8192)
    max_product_name_chars: int = Field(default=200, ge=1, le=2000)
    max_category_chars: int = Field(default=120, ge=1, le=2000)
    max_material_chars: int = Field(default=120, ge=1, le=2000)
    max_materials: int = Field(default=50, ge=1, le=200)
    max_standard_ref_chars: int = Field(default=120, ge=1, le=2000)
    max_document_id_chars: int = Field(default=200, ge=1, le=2000)
    max_document_ids: int = Field(default=100, ge=1, le=200)
    max_label_chars: int = Field(default=200, ge=1, le=2000)
    max_query_chars: int = Field(default=2000, ge=3, le=10000)
    max_extracted_text_chars: int = Field(default=200000, ge=1, le=1000000)
    max_pdf_pages: int = Field(default=100, ge=1, le=1000)
    max_pdf_page_chars: int = Field(default=50000, ge=1, le=1000000)
    max_pdf_processing_seconds: float = Field(default=5.0, gt=0, le=25, allow_inf_nan=False)
    max_document_clauses: int = Field(default=2000, ge=1, le=10000)
    log_level: str = "INFO"
    retrieval_score_threshold: float = Field(default=0.25, gt=0, le=1, allow_inf_nan=False)
    retrieval_top_k: int = Field(default=4, ge=1, le=100)
    rag_max_documents: int = Field(default=100, ge=1, le=1000)
    rag_max_chunks: int = Field(default=1000, ge=1, le=10000)
    rag_max_document_chars: int = Field(default=200000, ge=1, le=1000000)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @model_validator(mode="after")
    def validate_auth_configuration(self):
        if self.allow_test_ai_client and (self.app_env != "test" or "AWS_LAMBDA_FUNCTION_NAME" in os.environ):
            raise ValueError("AI client injection is restricted to tests outside Lambda.")
        if self.allow_live_ai and (self.app_env in {"local", "test"} or "PYTEST_CURRENT_TEST" in os.environ):
            raise ValueError("Live AI is unavailable in local and test environments.")
        if self.allow_unisolated_pdf_local and (
            self.app_env not in {"local", "test"} or "AWS_LAMBDA_FUNCTION_NAME" in os.environ
        ):
            raise ValueError("Unisolated PDF processing is restricted to local or test execution outside Lambda.")
        # Disabling authentication requires an explicit local opt-in, including
        # for ASGI servers that do not run in Lambda.
        if not self.auth_enabled and (
            self.app_env not in {"local", "test"}
            or not self.allow_local_unauthenticated
            or "AWS_LAMBDA_FUNCTION_NAME" in os.environ
        ):
            raise ValueError("Disabled authentication requires an explicit local or test opt-in outside Lambda.")
        scopes = (self.auth_read_scope, self.auth_analyst_scope)
        if any(not re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", scope) for scope in scopes) or scopes[0] == scopes[1]:
            raise ValueError("Authorization scopes must be distinct resource-server scopes.")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", self.auth_analyst_group):
            raise ValueError("The analyst group must be a valid Cognito group name.")
        if self.auth_enabled:
            issuer = self.jwt_issuer or ""
            parsed = urlsplit(issuer)
            if (parsed.scheme != "https" or parsed.query or parsed.fragment or
                    not re.fullmatch(r"cognito-idp\.[a-z0-9-]+\.amazonaws\.com(?:\.cn)?", parsed.netloc) or
                    not re.fullmatch(r"/[a-z0-9-]+_[A-Za-z0-9]+", parsed.path)):
                raise ValueError("Authentication requires a valid Cognito user pool issuer.")
            if not self.jwt_audience or not re.fullmatch(r"[A-Za-z0-9]+", self.jwt_audience):
                raise ValueError("Authentication requires a Cognito app client audience.")
        return self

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
