"""In-memory pagination."""

from __future__ import annotations

import math


def paginate(items: list, page: int, page_size: int) -> tuple[list, dict]:
    total = len(items)
    pages = math.ceil(total / page_size) if page_size else 0
    start = (page - 1) * page_size
    return items[start : start + page_size], {
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": pages,
    }
