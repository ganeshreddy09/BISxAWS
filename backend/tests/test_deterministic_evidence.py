import pytest

from app.ai.provider import MockProvider
from app.ai.rag import MAX_PAGE_DIGITS, RagIndex, _chunk_document
from app.core.errors import APIError
from app.models.domain import CorpusDocument
from app.repositories.dynamodb_repo import DynamoRepository


def document(identifier, text="PAGE 1\nCLAUSE 1 Marking\nWidget batch code."):
    return CorpusDocument(document_id=identifier, name="Demo", edition="1",
                          classification="synthetic_demo", copyright_note="Synthetic", text=text)


def test_reordered_equal_scores_have_identical_snapshots_and_citations():
    a, b = document("a"), document("b")
    first = RagIndex(MockProvider(), [a, b]).retrieve_snapshot("widget batch code", None, 2)
    second = RagIndex(MockProvider(), [b, a]).retrieve_snapshot("widget batch code", None, 2)
    assert first.snapshot.version == second.snapshot.version
    assert first.snapshot.chunks == second.snapshot.chunks
    assert first.passages == second.passages
    assert [p["document_id"] for p in first.passages] == ["a", "b"]
    assert first.passages[0]["score"] == first.passages[1]["score"]
    assert RagIndex(MockProvider(), [a, b]).retrieve("widget batch code", None, 1) == first.passages[:1]
    changed = RagIndex(MockProvider(), [a, document("b", "CLAUSE 1 Scope\nDifferent content.")])
    changed.ensure_index()
    assert changed._version != first.snapshot.version


def test_duplicate_document_ids_are_rejected():
    with pytest.raises(APIError) as caught:
        RagIndex(MockProvider(), [document("a"), document("a", "Different text")]).ensure_index()
    assert caught.value.code == "RAG_DUPLICATE_DOCUMENT"


def test_conflicting_duplicate_clause_rejected_before_embedding():
    class NoEmbedding(MockProvider):
        def embed(self, text):
            pytest.fail("Conflicting clauses must fail before embedding")

    text = "PAGE 1\nCLAUSE 1 Scope\nFirst text.\nPAGE 2\nCLAUSE 1 Scope\nDifferent text."
    with pytest.raises(APIError) as caught:
        RagIndex(NoEmbedding(), [document("a", text)]).ensure_index()
    assert caught.value.code == "RAG_DUPLICATE_CLAUSE"


def test_identical_clauses_collapse_only_on_same_page():
    text = ("PAGE 1\nCLAUSE 1 Scope\nWidget code.\nCLAUSE 1 Scope\nWidget code.\n"
            "PAGE 2\nCLAUSE 1 Scope\nWidget code.\nCLAUSE 2 Scope\nWidget code.")
    chunks = list(_chunk_document(text))
    assert [(section, page) for section, page, _ in chunks] == [("1", 1), ("1", 2), ("2", 2)]
    assert all("Widget code." in excerpt for _, _, excerpt in chunks)


@pytest.mark.parametrize("digits", ["1", "0" * (MAX_PAGE_DIGITS - 1) + "1", "9" * MAX_PAGE_DIGITS])
def test_page_marker_within_bound(digits):
    chunks = list(_chunk_document(f"PAGE {digits}\nCLAUSE 1 Scope\nWidget."))
    assert chunks[0][1] == int(digits)


@pytest.mark.parametrize("length", [MAX_PAGE_DIGITS + 1, 5000])
def test_page_marker_over_bound_rejected(length):
    with pytest.raises(APIError) as caught:
        list(_chunk_document(f"PAGE {'9' * length}\nCLAUSE 1 Scope\nWidget."))
    assert caught.value.code == "RAG_INVALID_PAGE_MARKER"


class Table:
    def __init__(self, *responses):
        self.responses = iter(responses)

    def get_item(self, **kwargs):
        return next(self.responses)

    def query(self, **kwargs):
        return next(self.responses)


@pytest.mark.parametrize("pk, sk", [("OTHER", "a"), ("DOCUMENT", "b"), (None, "a")])
def test_direct_lookup_rejects_unexpected_keys(pk, sk):
    row = {"PK": pk, "SK": sk, "payload": document("a").model_dump()}
    with pytest.raises(APIError) as caught:
        DynamoRepository(Table({"Item": row})).get_document("a")
    assert caught.value.code == "INVALID_DATA_RESPONSE"


def test_manufacturer_lookup_rejects_wrong_key():
    with pytest.raises(APIError) as caught:
        DynamoRepository(Table({"Item": {"PK": "MANUFACTURER", "SK": "other"}})).get_manufacturer("m1")
    assert caught.value.code == "INVALID_DATA_RESPONSE"


def test_missing_required_payload_fields_are_structured_errors():
    row = {"PK": "DOCUMENT", "SK": "a", "payload": {"document_id": "a"}}
    with pytest.raises(APIError) as caught:
        DynamoRepository(Table({"Item": row})).get_document("a")
    assert caught.value.code == "INVALID_DATA_RESPONSE"


def test_malformed_payload_on_later_page_never_returns_partial_documents():
    first = {"PK": "DOCUMENT", "SK": "a", "payload": document("a").model_dump()}
    second = {"PK": "DOCUMENT", "SK": "b", "payload": {"document_id": "b"}}
    repo = DynamoRepository(Table({"Items": [first], "LastEvaluatedKey": {"PK": "DOCUMENT", "SK": "a"}},
                                  {"Items": [second]}))
    with pytest.raises(APIError) as caught:
        repo.list_documents()
    assert caught.value.code == "INVALID_DATA_RESPONSE"
