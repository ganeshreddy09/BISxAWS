"""Load the labelled synthetic seed. Refuse datasets that look official or unlabelled."""

from __future__ import annotations

import json
from pathlib import Path

from app.models.domain import Certification, CorpusDocument, Manufacturer, Standard, TrustEvent

SEED_PATH = Path(__file__).resolve().parents[1] / "data" / "synthetic_seed.json"
BLOCKED_SOURCE_HOSTS = ("bis.gov.in", "manakonline.in")
# Included in CodeUri. Keep this copy in sync with datasets/bis_demo.json.
BIS_DEMO_PATH = Path(__file__).resolve().parents[1] / "data" / "bis_demo.json"


def load_seed(path: Path | None = None) -> dict:
    seed_path = path or SEED_PATH
    data = json.loads(seed_path.read_text(encoding="utf-8"))
    dataset = data.get("dataset") or {}
    if dataset.get("classification") != "synthetic_demo":
        raise RuntimeError("Refusing to load a dataset that is not marked synthetic_demo.")
    if dataset.get("official_bis_records") is not False:
        raise RuntimeError("Refusing to load a dataset that claims to contain official BIS records.")
    _reject_blocked_urls(data)
    for item in data["manufacturers"]:
        Manufacturer.model_validate(item)
    for item in data["certifications"]:
        Certification.model_validate(item)
    for item in data["trust_events"]:
        TrustEvent.model_validate(item)
    for item in data["documents"]:
        CorpusDocument.model_validate(item)
    return data


def load_bis_demo(path: Path | None = None) -> dict:
    """Load Agent A's curated data and validate every standard before serving it."""
    demo_path = path or BIS_DEMO_PATH
    data = json.loads(demo_path.read_text(encoding="utf-8"))
    if not isinstance(data.get("dataset_note"), str) or not data["dataset_note"].strip():
        raise RuntimeError("BIS demo dataset must include its limitation note.")
    for group in ("standards", "certifications", "public_notices"):
        if not isinstance(data.get(group), list):
            raise RuntimeError(f"BIS demo dataset field '{group}' must be an array.")
    for item in data["standards"]:
        Standard.model_validate(item)
    # Agent A intentionally supplies no certification or notice assertions yet.
    if data["certifications"] or data["public_notices"]:
        raise RuntimeError("BIS demo loader currently accepts only the researched standards dataset.")
    return data


def _reject_blocked_urls(value) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key in {"source_url", "retrieved_at"} and isinstance(item, str):
                lowered = item.lower()
                if any(host in lowered for host in BLOCKED_SOURCE_HOSTS):
                    raise RuntimeError("Synthetic seed must not point at official BIS hosts.")
            _reject_blocked_urls(item)
    elif isinstance(value, list):
        for item in value:
            _reject_blocked_urls(item)
