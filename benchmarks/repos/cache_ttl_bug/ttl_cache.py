from __future__ import annotations


class TTLCache:
    """Simple in-memory cache with deterministic clock support."""

    def __init__(self) -> None:
        self._store: dict[str, tuple[object, float]] = {}

    def set(self, key: str, value: object, ttl_seconds: float, now: float) -> None:
        self._store[key] = (value, now + ttl_seconds)

    def get(self, key: str, now: float) -> object | None:
        entry = self._store.get(key)
        if entry is None:
            return None
        value, expires_at = entry
        # BUG: Uses `<` instead of `>=`, so keys expire only strictly after expires_at
        # AND forgets to evict expired entries.
        if now < expires_at:
            return None
        return value
