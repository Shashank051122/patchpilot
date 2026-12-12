from __future__ import annotations

import math


def paginate(items: list, page: int, per_page: int) -> dict:
    """Return a slice of items with pagination metadata."""
    if per_page <= 0:
        raise ValueError("per_page must be positive")
    if page < 1:
        raise ValueError("page must be >= 1")

    total = len(items)
    # BUG: Returns 0 total_pages for empty lists and uses wrong start offset (page * per_page).
    total_pages = math.ceil(total / per_page)
    start = page * per_page
    end = start + per_page
    return {
        "items": items[start:end],
        "page": page,
        "per_page": per_page,
        "total": total,
        "total_pages": total_pages,
    }
