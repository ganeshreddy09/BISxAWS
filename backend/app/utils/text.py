"""Text helpers for comparison, retrieval, and CSV safety."""

from __future__ import annotations

import re
from collections import Counter

STOPWORDS = {
    "the",
    "a",
    "an",
    "of",
    "on",
    "for",
    "to",
    "and",
    "is",
    "be",
    "this",
    "that",
    "with",
    "or",
    "by",
    "shall",
    "from",
    "in",
    "at",
    "are",
    "was",
    "were",
    "it",
    "its",
    "as",
    "not",
    "into",
    "their",
    "each",
    "where",
    "which",
}


def stem(token: str) -> str:
    if len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokens(text: str) -> list[str]:
    raw = re.findall(r"[a-z0-9]+", text.lower())
    return [stem(token) for token in raw if token not in STOPWORDS and len(token) > 1]


def sparse_embed(text: str) -> dict[str, float]:
    counts = Counter(tokens(text))
    if not counts:
        return {}
    norm = sum(value * value for value in counts.values()) ** 0.5
    return {key: value / norm for key, value in counts.items()}


def cosine_sparse(left: dict[str, float], right: dict[str, float]) -> float:
    if not left or not right:
        return 0.0
    if len(left) > len(right):
        left, right = right, left
    return float(sum(value * right.get(key, 0.0) for key, value in left.items()))


def cosine_dense(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = sum(a * a for a in left) ** 0.5
    right_norm = sum(b * b for b in right) ** 0.5
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return float(dot / (left_norm * right_norm))


def collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def csv_safe(value: str) -> str:
    """Normalize line endings and neutralize formula-like lines in a CSV cell."""
    lines = value.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join("'" + line if line.lstrip().startswith(("=", "+", "-", "@")) else line
                     for line in lines)


def decode_text(data: bytes) -> str:
    try:
        text = data.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError:
        raise ValueError("File is not valid UTF-8 text.") from None
    if any((ord(c) < 32 and c not in "\r\n\t") or 127 <= ord(c) <= 159 for c in text):
        raise ValueError("File contains binary or control characters.")
    return text
