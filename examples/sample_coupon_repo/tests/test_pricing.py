import pytest

from pricing import apply_discount


def test_regular_discount() -> None:
    assert apply_discount(100.0, 20.0) == 80.0


def test_zero_percent_coupon() -> None:
    assert apply_discount(49.99, 0.0) == 49.99


def test_100_percent_coupon() -> None:
    assert apply_discount(75.0, 100.0) == 0.0


def test_over_100_percent_coupon_raises() -> None:
    with pytest.raises(ValueError):
        apply_discount(50.0, 120.0)
