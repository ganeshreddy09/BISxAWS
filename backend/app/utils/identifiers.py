"""MVP identifier matching helpers.

Agent A's data dictionary requires identifiers to remain strings so punctuation
and leading zeroes are preserved, and names CM/L, CRS R-number, and management
system records as certification entities. The patterns below are local matching
heuristics; the research does not establish them as an official BIS syntax
specification or a complete validation rule set.
"""

from __future__ import annotations

import re

CML_RE = re.compile(r"^CM/L-(\d{5,10})$")
CRS_RE = re.compile(r"^R-(\d{6,12})$")
MSC_RE = re.compile(r"^(MSC|QMS|EMS)-([A-Z0-9]{4,16})$")

TYPE_ALIASES = {
    "cml": "cml",
    "cm/l": "cml",
    "crs": "crs",
    "r": "crs",
    "msc": "management_system",
    "management_system": "management_system",
    "management-system": "management_system",
    "qms": "management_system",
    "ems": "management_system",
}


def normalize_identifier(raw: str) -> str:
    value = re.sub(r"\s+", "", raw.strip().upper())
    cml = re.fullmatch(r"CML-(\d{5,10})", value)
    if cml:
        return f"CM/L-{cml.group(1)}"
    return value


def detect_identifier_type(normalized: str) -> str | None:
    if CML_RE.fullmatch(normalized):
        return "cml"
    if CRS_RE.fullmatch(normalized):
        return "crs"
    if MSC_RE.fullmatch(normalized):
        return "management_system"
    return None


def canonical_type_hint(raw: str | None) -> str | None:
    if raw is None or not raw.strip():
        return None
    key = raw.strip().lower().replace(" ", "_")
    return TYPE_ALIASES.get(key)
