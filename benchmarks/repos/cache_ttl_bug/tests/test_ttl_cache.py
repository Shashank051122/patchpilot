from ttl_cache import TTLCache


def test_returns_value_before_expiry() -> None:
    cache = TTLCache()
    cache.set("token", "abc", ttl_seconds=10.0, now=100.0)
    assert cache.get("token", now=105.0) == "abc"


def test_expires_at_exact_boundary() -> None:
    cache = TTLCache()
    cache.set("token", "abc", ttl_seconds=10.0, now=100.0)
    assert cache.get("token", now=110.0) is None
