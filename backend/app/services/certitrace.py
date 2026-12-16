"""Manufacturer search and certification retrieval."""

from __future__ import annotations

from app.models.domain import Certification, Manufacturer
from app.utils.names import normalize_name
from app.utils.pagination import paginate


def public_manufacturer(manufacturer: Manufacturer, certification_count: int) -> dict:
    return {
        "manufacturer_id": manufacturer.manufacturer_id,
        "legal_name": manufacturer.legal_name,
        "normalized_name": normalize_name(manufacturer.legal_name),
        "city": manufacturer.city,
        "state": manufacturer.state,
        "country": manufacturer.country,
        "aliases": manufacturer.aliases,
        "certification_count": certification_count,
    }


def public_certification(record: Certification) -> dict:
    payload = record.model_dump()
    payload["lifecycle_status_supported"] = record.lifecycle_status_supported
    return payload


def _score_name(query: str, manufacturer: Manufacturer) -> tuple[float, str] | None:
    normalized_query = normalize_name(query)
    if not normalized_query:
        return None
    normalized_legal = normalize_name(manufacturer.legal_name)
    alias_norms = [normalize_name(alias) for alias in manufacturer.aliases]
    if normalized_query == normalized_legal:
        return 0.96, (
            "Normalized legal name matches the query after legal suffixes and punctuation are removed."
        )
    if normalized_query in alias_norms:
        return 0.9, "Normalized alias matches the query."
    query_tokens = set(normalized_query.split())
    name_tokens = set(normalized_legal.split())
    if query_tokens and query_tokens <= name_tokens:
        return 0.8, "Every query token appears in the normalized legal name."
    overlap = query_tokens & name_tokens
    if query_tokens and len(overlap) / len(query_tokens) >= 0.5:
        return 0.64, "At least half of the query tokens appear in the normalized legal name."
    return None


def search_manufacturers(repo, query: str | None, state: str | None, page: int, page_size: int) -> tuple[list[dict], dict]:
    manufacturers = repo.list_manufacturers()
    if state:
        manufacturers = [item for item in manufacturers if item.state.lower() == state.strip().lower()]
    counts = {
        item.manufacturer_id: len(repo.list_certifications(manufacturer_id=item.manufacturer_id))
        for item in manufacturers
    }
    matches: list[dict] = []
    if query and query.strip():
        for manufacturer in manufacturers:
            scored = _score_name(query, manufacturer)
            if scored is None:
                continue
            confidence, explanation = scored
            matches.append(
                {
                    "manufacturer": public_manufacturer(manufacturer, counts[manufacturer.manufacturer_id]),
                    "confidence": confidence,
                    "ambiguous": False,
                    "match_explanation": explanation,
                }
            )
    else:
        for manufacturer in manufacturers:
            matches.append(
                {
                    "manufacturer": public_manufacturer(manufacturer, counts[manufacturer.manufacturer_id]),
                    "confidence": None,
                    "ambiguous": False,
                    "match_explanation": "No name query was applied.",
                }
            )
    _mark_name_collisions(matches)
    matches.sort(
        key=lambda item: (
            -(item["confidence"] or 0),
            item["manufacturer"]["legal_name"].lower(),
            item["manufacturer"]["city"].lower(),
        )
    )
    page_items, meta = paginate(matches, page, page_size)
    return page_items, meta


def _mark_name_collisions(matches: list[dict]) -> None:
    grouped: dict[str, list[dict]] = {}
    for match in matches:
        grouped.setdefault(match["manufacturer"]["normalized_name"], []).append(match)
    for normalized, group in grouped.items():
        if len(group) < 2:
            continue
        ids = [item["manufacturer"]["manufacturer_id"] for item in group]
        for item in group:
            item["ambiguous"] = True
            if item["confidence"] is not None:
                item["confidence"] = min(item["confidence"], 0.58)
            item["match_explanation"] = (
                f"The normalized name '{normalized}' matches {len(group)} manufacturers "
                f"({', '.join(ids)}). Use city, state, or a certification identifier to distinguish them."
            )


def get_manufacturer_detail(repo, manufacturer_id: str) -> dict | None:
    manufacturer = repo.get_manufacturer(manufacturer_id)
    if manufacturer is None:
        return None
    certifications = [public_certification(item) for item in repo.list_certifications(manufacturer_id=manufacturer_id)]
    events = [item.model_dump() for item in repo.list_trust_events(manufacturer_id=manufacturer_id)]
    normalized = normalize_name(manufacturer.legal_name)
    collisions = [
        other.manufacturer_id
        for other in repo.list_manufacturers()
        if other.manufacturer_id != manufacturer.manufacturer_id and normalize_name(other.legal_name) == normalized
    ]
    return {
        "manufacturer": public_manufacturer(manufacturer, len(certifications)),
        "certifications": certifications,
        "trust_events": events,
        "name_collision": {
            "ambiguous": bool(collisions),
            "matching_manufacturer_ids": collisions,
            "explanation": (
                "Another manufacturer shares this normalized legal name."
                if collisions
                else "No other manufacturer shares this normalized legal name."
            ),
        },
    }


def list_certifications(repo, **filters) -> tuple[list[dict], dict]:
    page = filters.pop("page")
    page_size = filters.pop("page_size")
    rows = [public_certification(item) for item in repo.list_certifications(**filters)]
    return paginate(rows, page, page_size)
