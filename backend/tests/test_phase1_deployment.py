"""Local regression checks for packaging and bounded document retrieval."""

import runpy
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.ai.provider import MockProvider
from app.ai.rag import RagIndex
from app.core.errors import APIError
from app.models.domain import CorpusDocument
from app.repositories.dynamodb_repo import DynamoRepository
from app.repositories.memory import MemoryRepository
from app.repositories.seed_loader import BIS_DEMO_PATH, load_bis_demo

BACKEND = Path(__file__).resolve().parents[1]


def test_template_does_not_assign_reserved_region():
    template = (BACKEND / "template.yaml").read_text(encoding="utf-8")
    import re

    assert not re.search(r"^\s*AWS_REGION\s*:", template, re.MULTILINE)


def test_packaged_dataset_matches_source_and_loads_without_repository_root(tmp_path):
    assert BIS_DEMO_PATH.read_bytes() == (BACKEND.parent / "datasets" / "bis_demo.json").read_bytes()
    package = tmp_path / "task" / "app"
    (package / "repositories").mkdir(parents=True)
    (package / "data").mkdir()
    loader = package / "repositories" / "seed_loader.py"
    shutil.copyfile(BACKEND / "app" / "repositories" / "seed_loader.py", loader)
    shutil.copyfile(BIS_DEMO_PATH, package / "data" / "bis_demo.json")
    packaged = runpy.run_path(str(loader))
    assert packaged["load_bis_demo"]() == load_bis_demo()


class FakeTable:
    def __init__(self, pages):
        self.pages = iter(pages)
        self.calls = []

    def query(self, **kwargs):
        self.calls.append(kwargs)
        return next(self.pages)


@pytest.mark.parametrize("pages, expected", [
    ([{"Items": [{"PK": "DOCUMENT", "SK": "1"}]}], [{"PK": "DOCUMENT", "SK": "1"}]),
    ([{"Items": []}], []),
    ([{"Items": [{"PK": "DOCUMENT", "SK": "1"}], "LastEvaluatedKey": {"PK": "DOCUMENT", "SK": "1"}},
      {"Items": [{"PK": "DOCUMENT", "SK": "2"}]}],
     [{"PK": "DOCUMENT", "SK": "1"}, {"PK": "DOCUMENT", "SK": "2"}]),
])
def test_type_query_pagination(pages, expected):
    table = FakeTable(pages)
    repo = DynamoRepository(table)
    assert repo._query_type("DOCUMENT") == expected
    assert len(table.calls) == len(pages)
    if len(pages) > 1:
        assert table.calls[1]["ExclusiveStartKey"] == {"PK": "DOCUMENT", "SK": "1"}
    assert "ExclusiveStartKey" not in table.calls[0]


def test_manufacturer_query_filters_across_pages():
    table = FakeTable([
        {"Items": [{"PK": "TRUST_EVENT", "SK": "1", "manufacturer_id": "m1"}],
         "LastEvaluatedKey": {"PK": "TRUST_EVENT", "SK": "1", "manufacturer_id": "m1"}},
        {"Items": [{"PK": "CERTIFICATION", "SK": "2", "manufacturer_id": "m1",
                    "payload": {"manufacturer_id": "m1"}}]},
    ])
    repo = DynamoRepository(table)
    assert repo._query_manufacturer("m1", "CERTIFICATION") == [
        {"PK": "CERTIFICATION", "SK": "2", "manufacturer_id": "m1", "payload": {"manufacturer_id": "m1"}}
    ]
    assert all(call["IndexName"] == "manufacturer-index" for call in table.calls)
    assert table.calls[1]["ExclusiveStartKey"] == {"PK": "TRUST_EVENT", "SK": "1", "manufacturer_id": "m1"}


@pytest.mark.parametrize("pages, items", [(1, 10), (10, 1)])
def test_query_limit_never_returns_partial_results(pages, items):
    table = FakeTable([{"Items": [{"PK": "DOCUMENT", "SK": "1"}], "LastEvaluatedKey": {"PK": "DOCUMENT", "SK": "1"}}])
    repo = DynamoRepository(table, max_query_pages=pages, max_query_items=items)
    with pytest.raises(APIError) as caught:
        repo.list_documents()
    assert caught.value.code == "DATA_QUERY_LIMIT_EXCEEDED"
    assert len(table.calls) == 1
    assert table.calls[0]["Limit"] == items


def test_memory_rag_and_dynamo_documents(settings, monkeypatch):
    import app.main as main

    memory = MemoryRepository()
    memory_rag = RagIndex(MockProvider(), memory.list_documents())
    memory_rag.ensure_index()
    assert memory_rag.document_count == len(memory.list_documents()) > 0

    document = CorpusDocument(
        document_id="doc1", name="Demo", edition="1", classification="synthetic_demo",
        copyright_note="Synthetic", text="PAGE 1\nCLAUSE 1 Marking\nWidget marking requires a batch code.",
    )
    table = FakeTable([{"Items": [{"PK": "DOCUMENT", "SK": "doc1", "payload": document.model_dump()}]}])
    repo = DynamoRepository(table)
    monkeypatch.setattr(main, "build_repository", lambda _: repo)
    app = main.create_app(settings.model_copy(update={"data_backend": "dynamodb"}))
    assert table.calls == []
    response = TestClient(app).post("/api/v1/compliance/query", json={
        "question": "What marking requires a batch code?",
        "product_context": {"product_name": "Widget", "category": "Demo"},
        "use_ai_explanation": False,
    })
    assert response.status_code == 200
    assert response.json()["data"]["citations"][0]["document_id"] == "doc1"
    assert response.json()["data"]["corpus"]["document_count"] == 1
    assert len(table.calls) == 1


def test_empty_and_unavailable_corpus_are_explicit():
    rag = RagIndex(MockProvider(), lambda: [])
    assert rag.retrieve("question", None, 4) == []
    assert rag.document_count == 0

    def unavailable():
        raise RuntimeError("unavailable")

    with pytest.raises(APIError) as caught:
        RagIndex(MockProvider(), unavailable).retrieve("question", None, 4)
    assert caught.value.status_code == 503
    assert caught.value.code == "CORPUS_UNAVAILABLE"
