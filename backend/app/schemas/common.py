"""Shared response envelopes."""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageMeta(BaseModel):
    page: int
    page_size: int
    total: int
    pages: int


class Envelope(BaseModel, Generic[T]):
    data: T
    warnings: list[str] = Field(default_factory=list)
    meta: PageMeta | None = None


def envelope(data, warnings: list[str] | None = None, meta: dict | None = None) -> dict:
    body: dict = {"data": data, "warnings": warnings or []}
    if meta is not None:
        body["meta"] = meta
    return body
