"""Request limits, multipart authorization and bounded document extraction."""

from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.config import Settings
from app.main import create_app


@pytest.fixture
def limited_client(tmp_path):
    def make(**limits):
        limits.setdefault("allow_unisolated_pdf_local", True)
        settings = Settings(app_env="test", auth_enabled=False, allow_local_unauthenticated=True,
                            data_backend="memory", ai_provider="mock", local_data_dir=str(tmp_path), **limits)
        return TestClient(create_app(settings))
    return make


def csv_upload(client, data, filename="rows.csv"):
    return client.post("/api/v1/bulk-verify", files={"file": (filename, data, "text/csv")})


def compare_upload(client, data, filename="a.pdf"):
    return client.post("/api/v1/standards/compare", files={
        "file_a": (filename, data, "application/pdf" if filename.endswith(".pdf") else "text/plain"),
        "file_b": ("b.txt", b"PAGE 1\nCLAUSE 1 Scope\nText", "text/plain"),
    })


def pdf_bytes(pages=1, encrypted=False, text=True):
    writer = PdfWriter()
    for _ in range(pages):
        page = writer.add_blank_page(width=300, height=300)
        if text:
            font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                     NameObject("/Subtype"): NameObject("/Type1"),
                                     NameObject("/BaseFont"): NameObject("/Helvetica")})
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
            stream = DecodedStreamObject()
            stream.set_data(b"BT /F1 12 Tf 10 100 Td (CLAUSE 1 Scope) Tj 0 -14 Td (Text) Tj ET")
            page[NameObject("/Contents")] = writer._add_object(stream)
    if encrypted:
        writer.encrypt("test-password")
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize("data,code", [
    (b"", "INVALID_FILE"),
    (b"name,city\nA,B\n", "INVALID_HEADER"),
    (b"identifier,identifier\na,b\n", "INVALID_HEADER"),
    (b"identifier,unknown\na,b\n", "INVALID_HEADER"),
    (b"identifier\n\xff\n", "INVALID_FILE"),
    (b"identifier\nabc\x00def\n", "INVALID_FILE"),
    (b"identifier\nabc\x01def\n", "INVALID_FILE"),
    (b'identifier\n"unterminated\n', "INVALID_FILE"),
    (b"identifier,identifier_type\na\n", "INVALID_FILE"),
    (b"%PDF-1.7\nnot csv", "INVALID_FILE"),
])
def test_csv_rejections(client, data, code):
    response = csv_upload(client, data)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == code


def test_csv_size_row_and_field_boundaries(limited_client):
    client = limited_client(max_upload_bytes=40, max_bulk_rows=2, max_csv_field_chars=5)
    assert csv_upload(client, b"identifier\nABCDE\nABCDE\n").status_code == 200
    assert csv_upload(client, b"identifier\nA\nB\nC\n").json()["error"]["code"] == "TOO_MANY_ROWS"
    assert csv_upload(client, b"identifier\nABCDEF\n").json()["error"]["code"] == "CSV_FIELD_TOO_LONG"
    assert csv_upload(client, b"identifier\n" + b"A" * 30).status_code == 413
    size_client = limited_client(max_upload_bytes=40)
    assert csv_upload(size_client, b"identifier\n" + b"A" * 29).status_code == 200
    assert csv_upload(client, b"identifier\nA\n\n\n").json()["error"]["code"] == "TOO_MANY_ROWS"


def test_csv_empty_and_duplicate_rows_remain_predictable(client):
    response = csv_upload(client, b"identifier,manufacturer_name\n,\nCM/L-1000001,A\nCM/L-1000001,B\n")
    assert response.status_code == 200
    assert response.json()["data"]["summary"]["duplicate"] == 2
    assert len(response.json()["data"]["results"]) == 2


def test_pdf_validation_and_page_boundaries(limited_client):
    client = limited_client(max_pdf_pages=1)
    assert compare_upload(client, pdf_bytes()).status_code == 200
    assert compare_upload(client, pdf_bytes(pages=2)).status_code == 413
    assert compare_upload(client, pdf_bytes(encrypted=True)).json()["error"]["code"] == "INVALID_DOCUMENT"
    assert compare_upload(client, pdf_bytes(text=False)).json()["error"]["code"] == "INVALID_DOCUMENT"
    assert compare_upload(client, b"%PDF-1.7\nnot a valid pdf").status_code == 400
    assert compare_upload(client, b"not a pdf").status_code == 400


def test_pdf_and_text_size_limits(limited_client):
    data = pdf_bytes()
    assert compare_upload(limited_client(max_upload_bytes=len(data)), data).status_code == 200
    assert compare_upload(limited_client(max_upload_bytes=len(data) - 1), data).status_code == 413
    assert compare_upload(limited_client(max_pdf_page_chars=2), data).status_code == 413
    assert compare_upload(limited_client(max_extracted_text_chars=8), data).status_code == 413
    client = limited_client(max_extracted_text_chars=30)
    assert compare_upload(client, b"x" * 30, "a.txt").status_code == 200
    assert compare_upload(client, b"x" * 31, "a.txt").status_code == 413
    assert compare_upload(client, b"%PDF-1.7", "a.txt").status_code == 400


def test_pdf_extracted_text_exact_boundaries():
    data = pdf_bytes()
    extracted = PdfReader(BytesIO(data)).pages[0].extract_text()
    total = len("PAGE 1\n" + extracted.strip())
    from app.core.errors import APIError
    from app.services.standard_change import extract_upload
    settings = Settings(app_env="test", allow_unisolated_pdf_local=True,
                        max_pdf_page_chars=len(extracted), max_extracted_text_chars=total)
    assert len(extract_upload("a.pdf", data, settings)[0]) == total
    with pytest.raises(APIError) as failure:
        extract_upload("a.pdf", data, Settings(app_env="test", allow_unisolated_pdf_local=True,
                                               max_pdf_page_chars=len(extracted) - 1))
    assert failure.value.code == "DOCUMENT_TOO_LARGE"


def test_pdf_cooperative_time_budget(monkeypatch):
    from app.core.errors import APIError
    from app.services import standard_change

    ticks = iter([0, 0, 0, 0, 6])
    monkeypatch.setattr(standard_change, "monotonic", lambda: next(ticks))
    with pytest.raises(APIError) as failure:
        standard_change.extract_upload("a.pdf", pdf_bytes(), Settings(
            app_env="test", allow_unisolated_pdf_local=True, max_pdf_processing_seconds=5))
    assert failure.value.code == "DOCUMENT_PROCESSING_LIMIT"


def test_missing_files_and_unsafe_filename(client):
    assert client.post("/api/v1/standards/compare", files={"file_a": ("a.txt", b"x")}).status_code == 400
    assert csv_upload(client, b"identifier\nA", "../rows.csv").status_code == 400
    assert compare_upload(client, b"", "a.txt").status_code == 400


def test_configurable_json_limits_and_malformed_json(limited_client):
    client = limited_client(max_product_name_chars=3, max_category_chars=3, max_material_chars=3,
                            max_materials=2, max_standard_ref_chars=3, max_document_ids=2,
                            max_document_id_chars=3, max_label_chars=10, max_query_chars=10)
    url = "/api/v1/compliance/query"
    valid = {"question": "1234567890", "product_context": {"product_name": "abc", "category": "abc",
             "materials": ["abc", "abc"], "standard_ref": "abc"}, "document_ids": ["abc", "def"]}
    assert client.post(url, json=valid).status_code == 200
    for key, value in (("product_name", "abcd"), ("category", "abcd"), ("materials", ["abcd"]),
                       ("materials", ["a", "b", "c"]), ("standard_ref", "abcd")):
        payload = {**valid, "product_context": {**valid["product_context"], key: value}}
        assert client.post(url, json=payload).status_code == 422
    assert client.post(url, json={**valid, "question": "x" * 11}).status_code == 422
    assert client.post(url, json={**valid, "document_ids": ["abcd"]}).status_code == 422
    assert client.post(url, json={**valid, "document_ids": ["a", "b", "c"]}).status_code == 422
    malformed = client.post(url, content=b"{", headers={"content-type": "application/json"})
    assert malformed.status_code == 400 and malformed.json()["error"]["code"] == "INVALID_JSON"
    compare = "/api/v1/standards/compare"
    assert client.post(compare, json={"text_a": "x", "text_b": "y", "label_a": "x" * 11}).status_code == 422
    assert client.post(compare, content=b"{", headers={"content-type": "application/json"}).status_code == 400
    assert client.get("/api/v1/certifications", params={"manufacturer_id": "abcd"}).status_code == 422


def test_request_body_limit_including_stream_without_content_length(limited_client):
    client = limited_client(max_request_bytes=32)
    url = "/api/v1/standards/compare"
    for content in (b"x" * 33, iter([b"x" * 16, b"x" * 17])):
        response = client.post(url, content=content, headers={"content-type": "application/json"})
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "REQUEST_TOO_LARGE"
    body = [b'--x\r\nContent-Disposition: form-data; name="file"; filename="x.csv"\r\n\r\n',
            b"identifier\nA\n\r\n--x--\r\n"]
    response = limited_client(max_request_bytes=70).post(
        "/api/v1/bulk-verify", content=iter(body), headers={"content-type": "multipart/form-data; boundary=x"})
    assert response.status_code == 413
    body = b'{"text_a":"a","text_b":"b"}'
    exact = limited_client(max_request_bytes=len(body))
    assert exact.post(url, content=body, headers={"content-type": "application/json"}).status_code == 200
    response = exact.post(url, content=body + b" ", headers={"content-type": "application/json",
                                                             "origin": "http://localhost:5173"})
    assert response.status_code == 413
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


@pytest.mark.parametrize("name", ["max_upload_bytes", "max_request_bytes", "max_pdf_pages", "max_bulk_rows",
                                  "max_pdf_page_chars", "max_extracted_text_chars"])
def test_invalid_limit_configuration(name):
    with pytest.raises(ValidationError):
        Settings(**{name: 0})
