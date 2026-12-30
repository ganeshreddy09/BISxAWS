from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from pydantic import ValidationError

import app.ai.rag as rag_module
from app.ai.provider import MockProvider
from app.ai.rag import RagIndex
from app.config import Settings
from app.core.errors import APIError
from app.models.domain import CorpusDocument
from app.repositories.dynamodb_repo import DynamoRepository
from app.services.compliance import answer_query


def doc(name="Demo", text="CLAUSE 1 Marking\nWidget batch code."):
    return CorpusDocument(document_id="d1", name=name, edition="1", classification="synthetic_demo",
                          copyright_note="Synthetic", text=text)


class BlockingProvider(MockProvider):
    def __init__(self):
        self.entered = Event()
        self.release = Event()
        self.document_embeds = 0
        self.block_generation = False

    def embed(self, text):
        if text.startswith("Clause "):
            self.document_embeds += 1
            if not self.block_generation and self.document_embeds == 1:
                self.entered.set()
                assert self.release.wait(5)
        return super().embed(text)

    def generate(self, system, user):
        if self.block_generation:
            self.entered.set()
            assert self.release.wait(5)
        return super().generate(system, user)


def test_simultaneous_initialization_embeds_documents_once():
    provider = BlockingProvider()
    rag = RagIndex(provider, lambda: [doc()])
    second_started = Event()

    def second():
        second_started.set()
        return rag.retrieve_snapshot("widget", None, 4)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(rag.retrieve_snapshot, "widget", None, 4)
        assert provider.entered.wait(5)
        other = pool.submit(second)
        assert second_started.wait(5)
        provider.release.set()
        assert first.result(timeout=5).snapshot is other.result(timeout=5).snapshot
    assert provider.document_embeds == 1


@pytest.mark.parametrize("fail_refresh", [False, True])
def test_response_rejected_when_snapshot_superseded_during_generation(fail_refresh):
    provider = BlockingProvider()
    provider.block_generation = True
    documents = [doc()]
    fail = False

    def load():
        if fail:
            raise RuntimeError("offline")
        return list(documents)

    class Repo:
        dataset_meta = {}

    rag = RagIndex(provider, load)
    payload = {"question": "Widget batch code", "product_context": {"product_name": "Widget", "category": "Demo"}}
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(answer_query, Repo(), rag, provider, Settings(), payload)
        assert provider.entered.wait(5)
        documents.clear()
        fail = fail_refresh
        if fail:
            with pytest.raises(APIError):
                rag.ensure_index()
        else:
            rag.ensure_index()
        provider.release.set()
        with pytest.raises(APIError) as caught:
            future.result(timeout=5)
    assert caught.value.code == "RAG_SNAPSHOT_SUPERSEDED"


def test_metadata_change_publishes_new_snapshot():
    rag = RagIndex(MockProvider(), lambda: list(documents))
    documents = [doc()]
    first = rag.retrieve_snapshot("widget", None, 4)
    documents[:] = [doc("Renamed")]
    second = rag.retrieve_snapshot("widget", None, 4)
    assert first.snapshot.version != second.snapshot.version
    assert second.passages[0]["document_name"] == "Renamed (1)"
    with pytest.raises(APIError):
        rag.finalize(first.snapshot)


def test_text_limit_precedes_parsing_and_embedding(monkeypatch):
    def forbidden(_):
        pytest.fail("Parsing should not begin")
    monkeypatch.setattr(rag_module, "_chunk_document", forbidden)
    provider = BlockingProvider()
    rag = RagIndex(provider, [doc(text="x" * 11)], max_document_chars=10)
    with pytest.raises(APIError) as caught:
        rag.ensure_index()
    assert caught.value.code == "RAG_TEXT_LIMIT_EXCEEDED"
    assert provider.document_embeds == 0


def test_text_limit_configuration():
    with pytest.raises(ValidationError):
        Settings(rag_max_document_chars=0)


class Table:
    def __init__(self, response):
        self.response = response

    def query(self, **kwargs):
        return self.response


@pytest.mark.parametrize("response", [
    {"Items": [], "LastEvaluatedKey": {"SK": "1"}},
    {"Items": [], "LastEvaluatedKey": {"PK": "DOCUMENT", "SK": ""}},
    {"Items": [], "LastEvaluatedKey": {"PK": "OTHER", "SK": "1"}},
    {"Items": [{"PK": "DOCUMENT"}]},
    {"Items": [{"PK": "OTHER", "SK": "1"}]},
])
def test_invalid_document_identity_or_key(response):
    with pytest.raises(APIError) as caught:
        DynamoRepository(Table(response)).list_documents()
    assert caught.value.code == "INVALID_DATA_RESPONSE"


@pytest.mark.parametrize("item", [
    {"SK": "1", "manufacturer_id": "m1"},
    {"PK": "CERTIFICATION", "SK": "1", "manufacturer_id": "m2"},
    {"PK": "UNKNOWN", "SK": "1", "manufacturer_id": "m1"},
])
def test_invalid_manufacturer_identity_is_not_filtered_out(item):
    with pytest.raises(APIError) as caught:
        DynamoRepository(Table({"Items": [item]}))._query_manufacturer("m1", "CERTIFICATION")
    assert caught.value.code == "INVALID_DATA_RESPONSE"
