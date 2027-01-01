"""Request schemas and configurable application-level validation."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, ValidationInfo, field_validator, model_validator

from app.core.errors import APIError

ShortText = Annotated[str, Field(max_length=2000)]
DocumentId = Annotated[str, Field(min_length=1, max_length=2000)]
DocumentText = Annotated[str, Field(max_length=1_000_000)]


class SafeRequest(BaseModel):
    @field_validator("*", mode="after")
    @classmethod
    def reject_controls(cls, value, info: ValidationInfo):
        values = value if isinstance(value, list) else [value]
        for item in values:
            permitted = "\n\r\t" if info.field_name in {"text_a", "text_b", "question"} else ""
            if isinstance(item, str) and any((ord(c) < 32 and c not in permitted) or 127 <= ord(c) <= 159 for c in item):
                raise ValueError("Control characters are not allowed.")
        return value


class ProductContext(SafeRequest):
    product_name: ShortText | None = None
    category: ShortText | None = None
    materials: list[ShortText] = Field(default_factory=list, max_length=200)
    standard_ref: ShortText | None = None

    @field_validator("materials", mode="before")
    @classmethod
    def bound_materials(cls, value, info: ValidationInfo):
        limit = info.context.max_materials if info.context is not None else 200
        if isinstance(value, (list, tuple)) and len(value) > limit:
            raise ValueError("Too many materials.")
        return value


class ComplianceQueryRequest(SafeRequest):
    question: str = Field(min_length=3, max_length=10000)
    product_context: ProductContext | None = None
    document_ids: list[DocumentId] | None = Field(default=None, max_length=200)
    use_ai_explanation: bool = True

    @field_validator("document_ids", mode="before")
    @classmethod
    def bound_document_ids(cls, value, info: ValidationInfo):
        limit = info.context.max_document_ids if info.context is not None else 200
        if isinstance(value, (list, tuple)) and len(value) > limit:
            raise ValueError("Too many document IDs.")
        return value

    @field_validator("question")
    @classmethod
    def question_not_blank(cls, value):
        if len(value.strip()) < 3:
            raise ValueError("Question must contain at least three non-padding characters.")
        return value


class StandardCompareRequest(SafeRequest):
    document_id_a: DocumentId | None = None
    document_id_b: DocumentId | None = None
    text_a: DocumentText | None = None
    text_b: DocumentText | None = None
    label_a: ShortText = "Document A"
    label_b: ShortText = "Document B"
    explain_implications: bool = False

    @model_validator(mode="after")
    def unambiguous_sources(self):
        if (self.document_id_a and self.text_a) or (self.document_id_b and self.text_b):
            raise ValueError("Provide either a document ID or text for each side.")
        if any(value is not None and not value.strip() for value in (self.document_id_a, self.document_id_b)):
            raise ValueError("Document IDs cannot be blank.")
        return self


def validate_request_limits(payload: BaseModel, settings) -> None:
    """Apply deployment limits below the schemas' absolute safety ceilings."""
    limits = {
        "question": settings.max_query_chars,
        "product_name": settings.max_product_name_chars,
        "category": settings.max_category_chars,
        "materials": settings.max_materials,
        "standard_ref": settings.max_standard_ref_chars,
        "document_ids": settings.max_document_ids,
        "document_id_a": settings.max_document_id_chars,
        "document_id_b": settings.max_document_id_chars,
        "label_a": settings.max_label_chars,
        "label_b": settings.max_label_chars,
        "text_a": settings.max_extracted_text_chars,
        "text_b": settings.max_extracted_text_chars,
    }

    def check(name, value):
        if value is None:
            return
        if isinstance(value, BaseModel):
            for key, child in value:
                check(key, child)
            return
        limit = limits.get(name)
        if limit is not None and len(value) > limit:
            invalid(name)
        if name in {"materials", "document_ids"}:
            item_limit = settings.max_material_chars if name == "materials" else settings.max_document_id_chars
            if any(len(item) > item_limit or not item.strip() for item in value):
                invalid(name)

    def invalid(name):
        raise APIError(422, "VALIDATION_ERROR", "Request validation failed.",
                       [{"loc": [name], "msg": "Value exceeds the configured limit or is empty.", "type": "value_error"}])

    for key, value in payload:
        check(key, value)


def validate_filter(value: str | None, name: str, limit: int) -> None:
    if value is not None and (len(value) > limit or any(ord(c) < 32 for c in value)):
        raise APIError(422, "VALIDATION_ERROR", "Request validation failed.",
                       [{"loc": [name], "msg": "Invalid or oversized value.", "type": "value_error"}])
