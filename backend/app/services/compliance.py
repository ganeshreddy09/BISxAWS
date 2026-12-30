"""Compliance questions answered only from retrieved passages."""

from __future__ import annotations

import re

from app.ai.provider import SYSTEM_PROMPT
from app.config import COPYRIGHT_NOTICE, INSUFFICIENT_EVIDENCE_MESSAGE

REQUIREMENT_RE = re.compile(
    r"\b(compliant|compliance|required|requirement|shall|certification|standard|marking|material)\b",
    re.IGNORECASE,
)

FOLLOW_UPS = [
    "What is the product name?",
    "What product category is in scope?",
    "Which materials or components does the product contain?",
]


def answer_query(repo, rag, provider, settings, payload: dict) -> dict:
    question = payload["question"].strip()
    product = payload.get("product_context") or {}
    product_name = (product.get("product_name") or "").strip()
    category = (product.get("category") or "").strip()
    materials = product.get("materials") or []
    standard_ref = (product.get("standard_ref") or "").strip()
    missing_product = not product_name or not category
    follow_ups = FOLLOW_UPS if missing_product and REQUIREMENT_RE.search(question) else []

    query_parts = [question, product_name, category, standard_ref, " ".join(materials)]
    retrieval = rag.retrieve_snapshot(
        " ".join(part for part in query_parts if part),
        payload.get("document_ids"),
        settings.retrieval_top_k,
    )
    passages = retrieval.passages
    strong = [item for item in passages if item["score"] >= settings.retrieval_score_threshold]
    if not strong:
        status = "insufficient"
    elif follow_ups:
        status = "needs_clarification"
    else:
        status = "sufficient"

    used_generation = False
    if status == "insufficient":
        answer = INSUFFICIENT_EVIDENCE_MESSAGE
        citations = []
    else:
        citations = strong
        evidence_prompt = _evidence_prompt(question, citations)
        if payload.get("use_ai_explanation", True) and status == "sufficient":
            answer = provider.generate(SYSTEM_PROMPT, evidence_prompt)
            used_generation = True
        else:
            answer = _quoted_answer(citations)
        if status == "needs_clarification":
            answer = (
                "Product information is insufficient to discuss compliance for a specific product. "
                + " ".join(follow_ups)
                + "\n"
                + answer
            )

    result = {
        "evidence_status": status,
        "answer": answer,
        "follow_up_questions": follow_ups,
        "citations": citations,
        "answer_policy": (
            "Citations are the only supporting evidence. Do not treat generated prose as an official "
            "BIS requirement when it goes beyond those citations."
        ),
        "model": {
            "provider": provider.name,
            "chat_model_id": settings.bedrock_chat_model_id if provider.uses_bedrock else None,
            "embed_model_id": settings.bedrock_embed_model_id if provider.uses_bedrock else None,
            "used_generation": used_generation,
        },
        "copyright_notice": COPYRIGHT_NOTICE,
        "corpus": {
            "dataset_id": repo.dataset_meta.get("dataset_id"),
            "classification": repo.dataset_meta.get("classification"),
            "document_count": retrieval.snapshot.document_count,
            "index_version": retrieval.snapshot.version,
        },
    }
    rag.finalize(retrieval.snapshot)
    return result


def _quoted_answer(citations: list[dict]) -> str:
    lines = [
        "This answer quotes retrieved passages only. It is not an official BIS determination and it does not add requirements that were not retrieved."
    ]
    for item in citations:
        page = item["page"] if item["page"] is not None else "unknown"
        lines.append(
            f"Source: {item['document_name']}, section {item['section']}, page {page}. Excerpt: {item['excerpt']}"
        )
    return "\n".join(lines)


def _evidence_prompt(question: str, citations: list[dict]) -> str:
    lines = [
        f"Question: {question}",
        "Use only these retrieved passages. If they are not enough, say the evidence is insufficient.",
    ]
    for item in citations:
        lines.append(
            f"Passage document={item['document_name']} section={item['section']} page={item['page']}: {item['excerpt']}"
        )
    return "\n".join(lines)
