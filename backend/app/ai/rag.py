"""Process-local retrieval over versioned, immutable corpus snapshots."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator, Mapping
from dataclasses import asdict, dataclass, fields
from types import MappingProxyType
from threading import RLock

from app.ai.provider import similarity
from app.core.errors import APIError
from app.models.domain import CorpusDocument
from app.services.standard_change import CLAUSE_RE, PAGE_RE

MAX_PAGE_DIGITS = 9


@dataclass(frozen=True)
class _CapturedDocument:
    document_id: str
    name: str
    edition: str
    classification: str
    copyright_note: str
    media_type: str
    text: str


@dataclass(frozen=True)
class Chunk:
    document_id: str
    document_name: str
    edition: str
    section: str
    page: int | None
    excerpt: str
    vector: object


@dataclass(frozen=True)
class IndexSnapshot:
    version: str
    document_count: int
    chunks: tuple[Chunk, ...]


@dataclass(frozen=True)
class Retrieval:
    snapshot: IndexSnapshot
    passages: list[dict]


class RagIndex:
    def __init__(
        self, provider, documents: list | Callable[[], list], max_documents: int = 100,
        max_chunks: int = 1000, max_document_chars: int = 200_000,
    ):
        if min(max_documents, max_chunks, max_document_chars) < 1:
            raise ValueError("RAG limits must be positive.")
        self.provider = provider
        self._documents = documents
        self._max_documents = max_documents
        self._max_chunks = max_chunks
        self._max_document_chars = max_document_chars
        self._snapshot: IndexSnapshot | None = None
        self._valid = False
        self._lock = RLock()

    @property
    def _chunks(self):
        return self._snapshot.chunks if self._snapshot else None

    @property
    def _version(self):
        return self._snapshot.version if self._snapshot else None

    @property
    def document_count(self):
        return self._snapshot.document_count if self._snapshot else 0

    def ensure_index(self) -> None:
        with self._lock:
            try:
                self._refresh_index()
            except Exception:
                self._valid = False
                raise

    def _refresh_index(self) -> None:
        try:
            documents = self._documents() if callable(self._documents) else self._documents
        except APIError:
            raise
        except Exception as exc:
            raise APIError(503, "CORPUS_UNAVAILABLE", "The document corpus could not be loaded.") from exc
        if len(documents) > self._max_documents:
            raise APIError(503, "RAG_DOCUMENT_LIMIT_EXCEEDED", "The corpus exceeds the configured document limit.")
        captured = tuple(sorted((self._capture_document(document) for document in documents),
                                key=lambda document: document.document_id))
        if len(captured) > self._max_documents:
            raise APIError(503, "RAG_DOCUMENT_LIMIT_EXCEEDED", "The corpus exceeds the configured document limit.")
        if len({document.document_id for document in captured}) != len(captured):
            raise APIError(503, "RAG_DUPLICATE_DOCUMENT", "Document identifiers must be unique within the corpus.")
        serialized = sorted(json.dumps(asdict(doc), sort_keys=True) for doc in captured)
        version = hashlib.sha256(json.dumps(serialized, ensure_ascii=False).encode("utf-8")).hexdigest()
        if self._valid and self._snapshot and self._snapshot.version == version:
            return

        pending = []
        for document in captured:
            for section, page, excerpt in _chunk_document(document.text):
                if len(pending) >= self._max_chunks:
                    raise APIError(503, "RAG_CHUNK_LIMIT_EXCEEDED", "The corpus exceeds the configured chunk limit.")
                pending.append((document, section, page, excerpt))

        chunks = []
        try:
            for document, section, page, excerpt in pending:
                # Protected providers account indexing separately from user calls.
                embed_index = getattr(self.provider, "embed_index", self.provider.embed)
                vector = embed_index(f"Clause {section} {excerpt}")
                frozen_vector = MappingProxyType(dict(vector)) if isinstance(vector, dict) else tuple(vector)
                chunks.append(Chunk(document.document_id, f"{document.name} ({document.edition})",
                                    document.edition, section, page, excerpt[:500], frozen_vector))
        except APIError:
            raise
        except Exception as exc:
            raise APIError(503, "RAG_INDEX_FAILED", "The document index could not be rebuilt.") from exc
        self._snapshot = IndexSnapshot(version, len(captured), tuple(chunks))
        self._valid = True

    def _capture_document(self, source) -> _CapturedDocument:
        # Read each field once. Only validated immutable strings enter the snapshot.
        try:
            values = {field.name: getattr(source, field.name) for field in fields(_CapturedDocument)}
            document = CorpusDocument.model_validate(values, strict=True)
        except (AttributeError, ValueError, TypeError) as exc:
            raise APIError(503, "INVALID_CORPUS_DOCUMENT", "A document has invalid fields.") from exc
        if len(document.text) > self._max_document_chars:
            raise APIError(503, "RAG_TEXT_LIMIT_EXCEEDED", "A document exceeds the configured text limit.")
        if any(len(getattr(document, field.name)) > 4096
               for field in fields(_CapturedDocument) if field.name != "text"):
            raise APIError(503, "RAG_METADATA_LIMIT_EXCEEDED", "Document metadata exceeds the safety limit.")
        return _CapturedDocument(**{field.name: getattr(document, field.name) for field in fields(_CapturedDocument)})

    def finalize(self, snapshot: IndexSnapshot) -> None:
        """Reject responses superseded or invalidated in this process."""
        with self._lock:
            if not self._valid or snapshot is not self._snapshot:
                raise APIError(503, "RAG_SNAPSHOT_SUPERSEDED", "The corpus changed during this request. Please retry.")

    def retrieve_snapshot(self, query: str, document_ids: list[str] | None, top_k: int) -> Retrieval:
        with self._lock:
            self.ensure_index()
            snapshot = self._snapshot
        assert snapshot is not None
        results = []
        if snapshot.chunks:
            query_vector = self.provider.embed(query)
            scored = []
            for chunk in snapshot.chunks:
                if document_ids and chunk.document_id not in document_ids:
                    continue
                vector = dict(chunk.vector) if isinstance(chunk.vector, Mapping) else list(chunk.vector)
                score = similarity(query_vector, vector)
                if score > 0:
                    scored.append((score, chunk))
            scored.sort(key=lambda item: (-item[0], item[1].document_id, item[1].section,
                                          -1 if item[1].page is None else item[1].page,
                                          item[1].excerpt))
            for score, chunk in scored[:top_k]:
                results.append({"document_id": chunk.document_id, "document_name": chunk.document_name,
                                "section": chunk.section, "page": chunk.page, "excerpt": chunk.excerpt,
                                "score": round(score, 4)})
        self.finalize(snapshot)
        return Retrieval(snapshot, results)

    def retrieve(self, query: str, document_ids: list[str] | None, top_k: int) -> list[dict]:
        return self.retrieve_snapshot(query, document_ids, top_k).passages


def _chunk_document(text: str) -> Iterator[tuple[str, int | None, str]]:
    """Reject conflicting clause IDs. Collapse identical repeats on the same page.

    Identical clauses on different pages retain their distinct page citations.
    """
    page = None
    current = None
    title = ""
    clause_page = None
    body = []
    seen = {}

    def finish_clause():
        if current is None:
            return None
        content = (title, tuple(body))
        if current in seen:
            previous, pages = seen[current]
            if previous != content:
                raise APIError(503, "RAG_DUPLICATE_CLAUSE", "A document contains conflicting text for a clause identifier.")
            if clause_page in pages:
                return None
            pages.add(clause_page)
        else:
            seen[current] = (content, {clause_page})
        return current, clause_page, f"{title}. {' '.join(body)}".strip()

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        page_match = PAGE_RE.match(stripped)
        if page_match:
            digits = page_match.group(1)
            if len(digits) > MAX_PAGE_DIGITS:
                raise APIError(503, "RAG_INVALID_PAGE_MARKER", "A page marker exceeds the maximum number of digits.")
            page = int(digits)
            continue
        match = CLAUSE_RE.match(stripped)
        if match:
            completed = finish_clause()
            if completed is not None:
                yield completed
            current = match.group(1)
            title = match.group(2).strip() or f"Clause {current}"
            clause_page = page
            body = []
        elif current is not None:
            body.append(stripped)
    completed = finish_clause()
    if completed is not None:
        yield completed
    if current is None:
        compact = " ".join(line.strip() for line in text.splitlines() if line.strip())
        for start in range(0, len(compact), 800):
            yield f"chunk-{start}", None, compact[start:start + 800]
