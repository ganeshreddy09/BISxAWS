"""Aggregate counts for the local dashboard. Counts come from the loaded repository."""

from __future__ import annotations

from collections import Counter


def build_dashboard(repo) -> dict:
    manufacturers = repo.list_manufacturers()
    certifications = repo.list_certifications()
    events = repo.list_trust_events()
    documents = repo.list_documents()
    standards = repo.list_standards()
    by_category = Counter(item.category for item in certifications)
    by_status = Counter(item.record_status for item in certifications)
    return {
        "dataset": repo.dataset_meta,
        "counts": {
            "standards": len(standards),
            "manufacturers": len(manufacturers),
            "certifications": len(certifications),
            "certifications_by_category": {
                "cml": by_category.get("cml", 0),
                "crs": by_category.get("crs", 0),
                "management_system": by_category.get("management_system", 0),
            },
            "certifications_by_record_status": {
                "current": by_status.get("current", 0),
                "historical": by_status.get("historical", 0),
                "unknown": by_status.get("unknown", 0),
                "unverified": by_status.get("unverified", 0),
            },
            "trust_events": len(events),
            "documents": len(documents),
        },
        "documents": [
            {
                "document_id": item.document_id,
                "name": item.name,
                "edition": item.edition,
                "classification": item.classification,
            }
            for item in documents
        ],
        "modules": [
            {"id": "certitrace", "status": "available"},
            {"id": "bulk_verify", "status": "available"},
            {"id": "standard_change", "status": "available"},
            {"id": "compliance_navigator", "status": "available"},
            {"id": "trust_ledger", "status": "available"},
        ],
        "limitations": [
            repo.dataset_meta.get("limitation"),
            "Unmatched bulk-verification rows are not evidence of fraud or non-compliance.",
            "Compliance answers may quote only ingested passages. Weak retrieval returns insufficient evidence.",
            "The demo corpus is synthetic illustrative text, not official BIS standard text.",
            "Trust Ledger has no invented enforcement actions, inspection scores, or audit histories.",
        ],
    }
