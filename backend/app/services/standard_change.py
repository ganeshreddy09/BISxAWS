"""Clause-level comparison of caller-supplied or synthetic documents."""

from __future__ import annotations

import re
from dataclasses import dataclass
from time import monotonic

from app.config import COPYRIGHT_NOTICE
from app.core.errors import APIError
from app.utils.text import collapse_ws, decode_text

PAGE_RE = re.compile(r"^PAGE\s+(\d+)\s*$", re.IGNORECASE)
CLAUSE_RE = re.compile(r"^CLAUSE\s+([0-9]+(?:\.[0-9]+)*)\s*(.*)$", re.IGNORECASE)


@dataclass
class Clause:
    clause_id: str
    title: str
    text: str
    page: int | None


def parse_clauses(text: str, max_clauses: int = 2000) -> tuple[list[Clause], list[str]]:
    warnings: list[str] = []
    clauses: list[Clause] = []
    seen: set[str] = set()
    page: int | None = None
    current: Clause | None = None
    saw_page = False
    body_lines: list[str] = []
    clause_count = 0

    def finish():
        if current is not None:
            current.text = " ".join(body_lines)
            _append_clause(clauses, seen, current, warnings)
        body_lines.clear()

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        page_match = PAGE_RE.match(stripped)
        if page_match:
            if len(page_match.group(1)) > 9:
                raise APIError(400, "INVALID_DOCUMENT", "Page marker is too long.")
            saw_page = True
            page = int(page_match.group(1))
            continue
        clause_match = CLAUSE_RE.match(stripped)
        if clause_match:
            clause_count += 1
            if clause_count > max_clauses:
                raise APIError(413, "DOCUMENT_TOO_LARGE", "Document exceeds the configured clause limit.")
            if len(clause_match.group(1).split(".")) > 10 or any(
                len(part) > 9 for part in clause_match.group(1).split(".")
            ):
                raise APIError(400, "INVALID_DOCUMENT", "Clause identifier is too long.")
            finish()
            title = clause_match.group(2).strip() or f"Clause {clause_match.group(1)}"
            current = Clause(clause_match.group(1), title, "", page)
            continue
        if current is not None:
            body_lines.append(stripped)
    finish()
    if not clauses:
        warnings.append("No clause headings were detected. Comparison confidence is low.")
    if not saw_page:
        warnings.append("No page markers were detected. Page references are unavailable.")
    for clause in clauses:
        if not clause.text:
            warnings.append(f"Clause {clause.clause_id} has no body text.")
    return clauses, warnings


def compare_texts(
    text_a: str,
    text_b: str,
    label_a: str,
    label_b: str,
    document_id_a: str | None = None,
    document_id_b: str | None = None,
    max_clauses: int = 2000,
) -> dict:
    clauses_a, warnings_a = parse_clauses(text_a, max_clauses)
    clauses_b, warnings_b = parse_clauses(text_b, max_clauses)
    warnings = [f"{label_a}: {item}" for item in warnings_a] + [f"{label_b}: {item}" for item in warnings_b]
    map_a = {clause.clause_id: clause for clause in clauses_a}
    map_b = {clause.clause_id: clause for clause in clauses_b}
    changes = []
    for clause_id in sorted(set(map_a) | set(map_b), key=_clause_sort):
        left = map_a.get(clause_id)
        right = map_b.get(clause_id)
        if left and not right:
            change_type = "removed"
        elif right and not left:
            change_type = "added"
        elif _same(left, right):
            change_type = "unchanged"
        else:
            change_type = "modified"
        changes.append(
            {
                "change_type": change_type,
                "clause_id": clause_id,
                "title_a": left.title if left else None,
                "title_b": right.title if right else None,
                "page_a": left.page if left else None,
                "page_b": right.page if right else None,
                "text_a": left.text if left else None,
                "text_b": right.text if right else None,
            }
        )
    summary = {
        "added": sum(item["change_type"] == "added" for item in changes),
        "removed": sum(item["change_type"] == "removed" for item in changes),
        "modified": sum(item["change_type"] == "modified" for item in changes),
        "unchanged": sum(item["change_type"] == "unchanged" for item in changes),
    }
    confidence = "high" if clauses_a and clauses_b and not warnings_a and not warnings_b else "low"
    limitations = [
        "The comparison is textual. It does not decide legal compliance or official BIS status.",
        "Page references exist only where a PAGE marker or PDF page extraction produced one.",
    ]
    if confidence == "low":
        limitations.append("Extraction warnings reduced confidence. Review the clause list before relying on it.")
    return {
        "document_a": _document_summary(label_a, document_id_a, clauses_a),
        "document_b": _document_summary(label_b, document_id_b, clauses_b),
        "summary": summary,
        "changes": changes,
        "extraction_warnings": warnings,
        "confidence": confidence,
        "confidence_limitations": limitations,
        "implications": None,
        "copyright_notice": COPYRIGHT_NOTICE,
    }


def extract_upload(filename: str, data: bytes, settings) -> tuple[str, list[str]]:
    if len(data) > settings.max_upload_bytes:
        raise APIError(413, "FILE_TOO_LARGE", "Document exceeds the configured file size limit.")
    suffix = _suffix(filename)
    if suffix in {".txt", ".md"}:
        if data.startswith((b"%PDF-", b"PK\x03\x04", b"\x89PNG", b"\xff\xd8\xff")):
            raise APIError(400, "INVALID_DOCUMENT", "The document is not a text file.")
        try:
            text = decode_text(data)
        except ValueError as exc:
            raise APIError(400, "INVALID_DOCUMENT", "The text file is not valid UTF-8.") from exc
        if not text.strip():
            raise APIError(400, "INVALID_DOCUMENT", "The document is empty.")
        if len(text) > settings.max_extracted_text_chars:
            raise APIError(413, "DOCUMENT_TOO_LARGE", "Document text exceeds the configured limit.")
        return text, []
    if suffix == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise APIError(400, "INVALID_DOCUMENT", "The PDF signature is invalid.")
        if not settings.allow_unisolated_pdf_local:
            raise APIError(415, "PDF_DISABLED", "PDF processing is disabled until isolated processing is available.")
        return _extract_pdf(data, settings)
    raise APIError(415, "UNSUPPORTED_MEDIA_TYPE", "Upload a .txt, .md, or text-based .pdf document.")


def _extract_pdf(data: bytes, settings) -> tuple[str, list[str]]:
    if not data.startswith(b"%PDF-"):
        raise APIError(400, "INVALID_DOCUMENT", "The PDF signature is invalid.")
    deadline = monotonic() + settings.max_pdf_processing_seconds

    def check_deadline():
        if monotonic() > deadline:
            raise APIError(422, "DOCUMENT_PROCESSING_LIMIT", "PDF processing exceeded the configured time budget.")

    try:
        from pypdf import PdfReader
        from io import BytesIO

        reader = PdfReader(BytesIO(data), strict=True)
        check_deadline()
        if reader.is_encrypted:
            raise APIError(400, "INVALID_DOCUMENT", "Encrypted PDFs are not supported.")
        if len(reader.pages) > settings.max_pdf_pages:
            raise APIError(413, "DOCUMENT_TOO_LARGE", "PDF exceeds the configured page limit.")
        check_deadline()
        parts: list[str] = []
        warnings: list[str] = []
        total = 0
        has_text = False
        for index, page in enumerate(reader.pages, start=1):
            check_deadline()
            extracted = page.extract_text() or ""
            check_deadline()
            if len(extracted) > settings.max_pdf_page_chars:
                raise APIError(413, "DOCUMENT_TOO_LARGE", "PDF page text exceeds the configured limit.")
            if extracted.strip():
                has_text = True
            else:
                warnings.append(f"PDF page {index} did not yield extractable text.")
            part = f"PAGE {index}\n{extracted.strip()}"
            total += len(part) + (1 if parts else 0)
            if total > settings.max_extracted_text_chars:
                raise APIError(413, "DOCUMENT_TOO_LARGE", "PDF text exceeds the configured limit.")
            parts.append(part)
        if not has_text:
            raise APIError(400, "INVALID_DOCUMENT", "No text could be extracted from the PDF.")
        text = "\n".join(parts)
    except APIError:
        raise
    except Exception:
        raise APIError(400, "INVALID_DOCUMENT", "The PDF could not be read. Supply a text-based PDF or a .txt file.") from None
    warnings.append("PDF text extraction can drop layout. Clause detection depends on the extracted lines.")
    return text, warnings


def _append_clause(clauses: list[Clause], seen: set[str], clause: Clause, warnings: list[str]) -> None:
    if clause.clause_id in seen:
        warnings.append(f"Duplicate clause id {clause.clause_id} was ignored after the first occurrence.")
        return
    seen.add(clause.clause_id)
    clauses.append(clause)


def _same(left: Clause, right: Clause) -> bool:
    return collapse_ws(left.title) == collapse_ws(right.title) and collapse_ws(left.text) == collapse_ws(right.text)


def _clause_sort(clause_id: str) -> tuple:
    return tuple(int(part) for part in clause_id.split("."))


def _document_summary(label: str, document_id: str | None, clauses: list[Clause]) -> dict:
    pages = sorted({clause.page for clause in clauses if clause.page is not None})
    return {
        "label": label,
        "document_id": document_id,
        "clause_count": len(clauses),
        "pages_referenced": pages,
    }


def _suffix(filename: str) -> str:
    name = (filename or "").lower().strip()
    dot = name.rfind(".")
    return name[dot:] if dot >= 0 else ""
