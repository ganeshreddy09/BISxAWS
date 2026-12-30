import json
from dataclasses import asdict

import pytest

import app.ai.rag as rag_module
from app.ai.provider import MockProvider
from app.ai.rag import RagIndex
from app.core.errors import APIError
from app.models.domain import CorpusDocument
from app.repositories.dynamodb_repo import DynamoRepository


def document(name="Original", text="CLAUSE 1 Marking\nWidget batch code.", identifier="d1"):
    return CorpusDocument(document_id=identifier, name=name, edition="1", classification="synthetic_demo",
                          copyright_note="Synthetic", text=text)


def test_capture_is_independent_of_source():
    source = document()
    rag = RagIndex(MockProvider(), [source])
    captured = rag._capture_document(source)
    source.name = "Changed"
    source.text = "Changed text"
    assert captured.name == "Original"
    assert "Widget" in captured.text
    assert json.loads(json.dumps(asdict(captured)))["name"] == "Original"


@pytest.mark.parametrize("field, value", [("name", "Changed"), ("text", "CLAUSE 2 Scope\nChanged text.")])
def test_mutation_during_indexing_uses_captured_document(monkeypatch, field, value):
    source = document()
    baseline = RagIndex(MockProvider(), [document()])
    baseline.ensure_index()
    original_chunker = rag_module._chunk_document

    def mutate_then_chunk(text):
        setattr(source, field, value)
        return original_chunker(text)

    monkeypatch.setattr(rag_module, "_chunk_document", mutate_then_chunk)
    rag = RagIndex(MockProvider(), [source])
    rag.ensure_index()
    assert rag._version == baseline._version
    assert rag._chunks == baseline._chunks
    rag.ensure_index()
    assert rag._version != baseline._version


def test_mutation_during_embedding_cannot_change_citations():
    source = document()

    class MutatingProvider(MockProvider):
        def embed(self, text):
            source.name = "Changed"
            source.text = "CLAUSE 2 Scope\nChanged text."
            return super().embed(text)

    rag = RagIndex(MutatingProvider(), [source])
    rag.ensure_index()
    assert rag._chunks[0].document_name == "Original (1)"
    assert rag._chunks[0].section == "1"
    assert "Widget" in rag._chunks[0].excerpt


def test_equivalent_collections_have_stable_versions():
    first = RagIndex(MockProvider(), [document(), document(identifier="d2")])
    second = RagIndex(MockProvider(), [document(identifier="d2"), document()])
    first.ensure_index()
    second.ensure_index()
    assert first._version == second._version


class Table:
    def __init__(self, *pages):
        self.pages = iter(pages)

    def query(self, **kwargs):
        return next(self.pages)


def certification_row(manufacturer="m1"):
    return {
        "PK": "CERTIFICATION", "SK": "c1", "manufacturer_id": "m1",
        "payload": {"certification_id": "c1", "manufacturer_id": manufacturer, "category": "cml",
                    "identifier": "CM/L-123456", "record_status": "unknown",
                    "provenance": {"classification": "synthetic_demo", "note": "Synthetic"}},
    }


def test_document_key_payload_mismatch_and_match():
    row = {"PK": "DOCUMENT", "SK": "d2", "payload": document().model_dump()}
    with pytest.raises(APIError) as caught:
        DynamoRepository(Table({"Items": [row]})).list_documents()
    assert caught.value.code == "INVALID_DATA_RESPONSE"
    row["SK"] = "d1"
    assert DynamoRepository(Table({"Items": [row]})).list_documents()[0].document_id == "d1"


def test_manufacturer_payload_identity_mismatch_and_match():
    with pytest.raises(APIError) as caught:
        DynamoRepository(Table({"Items": [certification_row("m2")]})).list_certifications(manufacturer_id="m1")
    assert caught.value.code == "INVALID_DATA_RESPONSE"
    rows = DynamoRepository(Table({"Items": [certification_row()]})).list_certifications(manufacturer_id="m1")
    assert rows[0].manufacturer_id == "m1"


@pytest.mark.parametrize("row", [
    {"PK": "DOCUMENT", "SK": "d1", "payload": {}},
    {"PK": "DOCUMENT", "SK": "d1"},
    {"PK": "CERTIFICATION", "SK": "c1", "payload": {"manufacturer_id": "m1"}},
    {"PK": "CERTIFICATION", "SK": "c1", "manufacturer_id": "m1", "payload": {}},
])
def test_missing_payload_identity_is_rejected(row):
    from app.models.domain import Certification
    from app.repositories.dynamodb_repo import _model

    with pytest.raises(APIError) as caught:
        _model(CorpusDocument if row["PK"] == "DOCUMENT" else Certification, row)
    assert caught.value.code == "INVALID_DATA_RESPONSE"


def test_later_page_identity_mismatch_never_returns_partial_records():
    first = certification_row()
    key = {k: first[k] for k in ("PK", "SK", "manufacturer_id")}
    repo = DynamoRepository(Table({"Items": [first], "LastEvaluatedKey": key},
                                  {"Items": [certification_row("m2")]}))
    with pytest.raises(APIError) as caught:
        repo.list_certifications(manufacturer_id="m1")
    assert caught.value.code == "INVALID_DATA_RESPONSE"
