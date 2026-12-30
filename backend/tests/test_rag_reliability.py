"""Evidence safety, refresh and bounded indexing regressions."""

import runpy
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.ai.provider import MockProvider
from app.ai.rag import RagIndex
from app.config import Settings
from app.core.errors import APIError
from app.models.domain import CorpusDocument
from app.repositories.dynamodb_repo import DynamoRepository
from app.services.compliance import answer_query


def document(identifier="d1", text="PAGE 1\nCLAUSE 1 Marking\nWidget batch code."):
    return CorpusDocument(document_id=identifier, name="Demo", edition="1",
                          classification="synthetic_demo", copyright_note="Synthetic", text=text)


class CountingProvider(MockProvider):
    def __init__(self):
        self.embeds = 0
        self.generations = 0
        self.fail_at = None

    def embed(self, text):
        self.embeds += 1
        if self.embeds == self.fail_at:
            raise RuntimeError("embedding failed")
        return super().embed(text)

    def generate(self, system, user):
        self.generations += 1
        return super().generate(system, user)


@pytest.mark.parametrize("threshold", [0, -0.1, 1.1, float("nan"), float("inf"), float("-inf")])
def test_invalid_threshold_rejected(threshold):
    with pytest.raises(ValidationError):
        Settings(retrieval_score_threshold=threshold)


@pytest.mark.parametrize("threshold", [0.25, 0, -1])
def test_empty_evidence_never_generates(threshold):
    provider = CountingProvider()
    # Bypass validation to exercise defense in depth.
    settings = Settings().model_copy(update={"retrieval_score_threshold": threshold})
    class Repo:
        dataset_meta = {}
    result = answer_query(Repo(), RagIndex(provider, lambda: []), provider, settings,
                          {"question": "What marking is required?", "use_ai_explanation": True})
    assert result["evidence_status"] == "insufficient"
    assert result["citations"] == []
    assert provider.generations == provider.embeds == 0


def test_qualifying_evidence_and_clarification():
    provider = CountingProvider()
    class Repo:
        dataset_meta = {}
    rag = RagIndex(provider, [document()])
    payload = {"question": "Widget batch code marking", "product_context": {
        "product_name": "Widget", "category": "Demo"}}
    result = answer_query(Repo(), rag, provider, Settings(), payload)
    assert result["evidence_status"] == "sufficient"
    assert result["citations"] and provider.generations == 1
    payload.pop("product_context")
    result = answer_query(Repo(), rag, provider, Settings(), payload)
    assert result["evidence_status"] == "needs_clarification"
    assert provider.generations == 1


def test_version_refresh_removal_and_failed_rebuild():
    docs = [document(), document("d2")]
    provider = CountingProvider()
    rag = RagIndex(provider, lambda: list(docs))
    rag.ensure_index()
    assert provider.embeds == 2
    version = rag._version
    docs.reverse()
    rag.ensure_index()
    assert rag._version == version and provider.embeds == 2
    docs[:] = [document("d2", "PAGE 1\nCLAUSE 1 Marking\nNew widget code.")]
    rag.ensure_index()
    assert rag._version != version
    assert {c.document_id for c in rag._chunks} == {"d2"}
    old_chunks, old_version = rag._chunks, rag._version
    docs[:] = [document("d3"), document("d4")]
    provider.fail_at = provider.embeds + 2
    with pytest.raises(APIError) as caught:
        rag.retrieve("widget", None, 4)
    assert caught.value.code == "RAG_INDEX_FAILED"
    assert rag._chunks is old_chunks and rag._version == old_version
    provider.fail_at = provider.embeds + 1
    with pytest.raises(APIError):
        rag.retrieve("widget", None, 4)
    docs.clear()
    assert rag.retrieve("widget", None, 4) == []
    assert rag.document_count == 0


def test_loader_failure_never_serves_cached_index():
    state = [document()]
    def load():
        if state is None:
            raise RuntimeError("offline")
        return state
    rag = RagIndex(CountingProvider(), load)
    rag.ensure_index()
    state = None
    with pytest.raises(APIError) as caught:
        rag.retrieve("widget", None, 4)
    assert caught.value.code == "CORPUS_UNAVAILABLE"


@pytest.mark.parametrize("docs, limits, code", [
    ([document(), document("d2")], (1, 10), "RAG_DOCUMENT_LIMIT_EXCEEDED"),
    ([document(text="x" * 2401)], (1, 3), "RAG_CHUNK_LIMIT_EXCEEDED"),
])
def test_limits_checked_before_any_embedding(docs, limits, code):
    provider = CountingProvider()
    rag = RagIndex(provider, docs, *limits)
    with pytest.raises(APIError) as caught:
        rag.ensure_index()
    assert caught.value.code == code
    assert provider.embeds == 0 and rag._chunks is None


def test_exact_limits_and_empty_documents():
    provider = CountingProvider()
    rag = RagIndex(provider, [document(text="x" * 1600), document("empty", "")], 2, 2)
    rag.ensure_index()
    assert rag.document_count == 2 and provider.embeds == 2
    assert RagIndex(provider, [document(text="")], 1, 1).retrieve("x", None, 4) == []
    assert provider.embeds == 2


@pytest.mark.parametrize("kwargs", [{"rag_max_documents": 0}, {"rag_max_chunks": -1}])
def test_invalid_limits_rejected(kwargs):
    with pytest.raises(ValidationError):
        Settings(**kwargs)


class Pages:
    def __init__(self, *pages):
        self.pages = iter(pages)
    def query(self, **kwargs):
        page = next(self.pages)
        if isinstance(page, Exception):
            raise page
        return page


@pytest.mark.parametrize("page", [None, {}, {"Items": None}, {"Items": {}},
                                  {"Items": [None]}, {"Items": [], "LastEvaluatedKey": None},
                                  {"Items": [], "LastEvaluatedKey": "bad"}])
def test_malformed_query_response(page):
    with pytest.raises(APIError) as caught:
        DynamoRepository(Pages(page))._query_type("DOCUMENT")
    assert caught.value.code == "INVALID_DATA_RESPONSE"


@pytest.mark.parametrize("second, code", [(RuntimeError("offline"), "DATA_QUERY_FAILED"),
                                          ({}, "INVALID_DATA_RESPONSE")])
def test_later_page_failure_never_publishes_partial_index(second, code):
    row = {"PK": "DOCUMENT", "SK": "1", "payload": document().model_dump()}
    repo = DynamoRepository(Pages({"Items": [row], "LastEvaluatedKey": {"PK": "DOCUMENT", "SK": "1"}}, second))
    provider = CountingProvider()
    rag = RagIndex(provider, repo.list_documents)
    with pytest.raises(APIError) as caught:
        rag.ensure_index()
    assert caught.value.code == code
    assert rag._chunks is None and provider.embeds == 0


def test_exact_page_and_item_bound_completion():
    first = {"PK": "DOCUMENT", "SK": "1"}
    second = {"PK": "DOCUMENT", "SK": "2"}
    repo = DynamoRepository(Pages({"Items": [first], "LastEvaluatedKey": first},
                                  {"Items": [second]}), max_query_pages=2, max_query_items=2)
    assert repo._query_type("DOCUMENT") == [first, second]


def test_release_validator_rejects_drift(tmp_path):
    script = Path(__file__).resolve().parents[1] / "scripts" / "validate_release.py"
    validate = runpy.run_path(str(script))["validate_dataset_sync"]
    root = tmp_path / "datasets" / "bis_demo.json"
    packaged = tmp_path / "backend" / "app" / "data" / "bis_demo.json"
    root.parent.mkdir()
    packaged.parent.mkdir(parents=True)
    root.write_bytes(b"original")
    packaged.write_bytes(b"original")
    validate(tmp_path)
    packaged.write_bytes(b"changed")
    with pytest.raises(ValueError):
        validate(tmp_path)
