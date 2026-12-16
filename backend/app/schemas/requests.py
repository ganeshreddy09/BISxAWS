"""Request bodies that appear in the OpenAPI contract."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ProductContext(BaseModel):
    product_name: str | None = None
    category: str | None = None
    materials: list[str] = Field(default_factory=list)
    standard_ref: str | None = None


class ComplianceQueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    product_context: ProductContext | None = None
    document_ids: list[str] | None = None
    use_ai_explanation: bool = True


class StandardCompareRequest(BaseModel):
    document_id_a: str | None = None
    document_id_b: str | None = None
    text_a: str | None = Field(default=None, max_length=200_000)
    text_b: str | None = Field(default=None, max_length=200_000)
    label_a: str = "Document A"
    label_b: str = "Document B"
    explain_implications: bool = False
