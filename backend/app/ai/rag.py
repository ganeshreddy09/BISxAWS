"""In-memory retrieval over ingested document chunks."""

from __future__ import annotations

from dataclasses import dataclass

from app.ai.provider import similarity
from app.services.standard_change import parse_clauses


@dataclass
class Chunk:
    document_id: str
    document_name: str
    edition: str
    section: str
    page: int | None
    excerpt: str
    vector: object


class RagIndex:
    def __init__(self, provider, documents: list):
        self.provider = provider
        self._documents = documents
        self._chunks: list[Chunk] | None = None

    def ensure_index(self) -> None:
        if self._chunks is not None:
            return
        chunks: list[Chunk] = []
        for document in self._documents:
            for section, page, excerpt in _chunk_document(document.text):
                content = f"Clause {section} {excerpt}"
                chunks.append(
                    Chunk(
                        document_id=document.document_id,
                        document_name=f"{document.name} ({document.edition})",
                        edition=document.edition,
                        section=section,
                        page=page,
                        excerpt=excerpt[:500],
                        vector=self.provider.embed(content),
                    )
                )
        self._chunks = chunks

    def retrieve(self, query: str, document_ids: list[str] | None, top_k: int) -> list[dict]:
        self.ensure_index()
        query_vector = self.provider.embed(query)
        scored = []
        for chunk in self._chunks or []:
            if document_ids and chunk.document_id not in document_ids:
                continue
            score = similarity(query_vector, chunk.vector)
            if score <= 0:
                continue
            scored.append((score, chunk))
        scored.sort(key=lambda item: item[0], reverse=True)
        results = []
        for score, chunk in scored[:top_k]:
            results.append(
                {
                    "document_id": chunk.document_id,
                    "document_name": chunk.document_name,
                    "section": chunk.section,
                    "page": chunk.page,
                    "excerpt": chunk.excerpt,
                    "score": round(score, 4),
                }
            )
        return results


def _chunk_document(text: str) -> list[tuple[str, int | None, str]]:
    clauses, _warnings = parse_clauses(text)
    if clauses:
        return [(clause.clause_id, clause.page, f"{clause.title}. {clause.text}".strip()) for clause in clauses]
    window = 800
    chunks = []
    compact = " ".join(line.strip() for line in text.splitlines() if line.strip())
    for start in range(0, len(compact), window):
        excerpt = compact[start : start + window]
        if excerpt:
            chunks.append((f"chunk-{start}", None, excerpt))
    return chunks
