"""Manufacturer name normalization for search and ambiguity checks."""

from __future__ import annotations

import re

LEGAL_SUFFIXES = {
    "pvt",
    "ltd",
    "limited",
    "private",
    "llp",
    "inc",
    "company",
    "co",
    "plc",
}


def normalize_name(name: str) -> str:
    tokens = re.findall(r"[a-z0-9]+", name.lower())
    kept = [token for token in tokens if token not in LEGAL_SUFFIXES]
    return " ".join(kept)
