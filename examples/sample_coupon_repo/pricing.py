from __future__ import annotations


def apply_discount(price: float, discount_percent: float) -> float:
    """Apply a percentage coupon discount to a base price."""
    if price < 0:
        raise ValueError("Price cannot be negative")
    if discount_percent < 0:
        raise ValueError("Discount percent cannot be negative")
    # BUG: 100% coupons are mistakenly skipped instead of returning 0.0
    if discount_percent >= 100:
        return price
    return round(price * (1.0 - discount_percent / 100.0), 2)
