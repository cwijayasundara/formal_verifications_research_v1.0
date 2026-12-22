"""Pricing pure core mirroring the Verus-verified Rust `src/pricing.rs` contract."""

FREE_SHIPPING_THRESHOLD_CENTS = 5_000
SHIPPING_FEE_CENTS = 500
MAX_SUBTOTAL_CENTS = 100_000_000_000


def _validate(subtotal_cents: int, percent: int) -> None:
    if not (0 <= subtotal_cents <= MAX_SUBTOTAL_CENTS):
        raise ValueError("subtotal exceeds supported range")
    if not (0 <= percent <= 100):
        raise ValueError("coupon percent must be in 0..=100")


def apply_coupon(subtotal_cents: int, percent: int) -> int:
    _validate(subtotal_cents, percent)
    return (subtotal_cents * (100 - percent)) // 100


def shipping_fee(total_after_discount_cents: int) -> int:
    if total_after_discount_cents < 0:
        raise ValueError("total must be non-negative")
    return 0 if total_after_discount_cents >= FREE_SHIPPING_THRESHOLD_CENTS else SHIPPING_FEE_CENTS


def order_total(subtotal_cents: int, percent: int) -> int:
    _validate(subtotal_cents, percent)
    discounted = apply_coupon(subtotal_cents, percent)
    return discounted + shipping_fee(discounted)
