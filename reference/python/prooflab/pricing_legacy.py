"""Legacy pricing oracle used for differential testing (mirrors Rust pricing_legacy.rs).

It has its own constants and arithmetic on purpose: an oracle that calls the code it
checks cannot see its defects.
"""

_FREE_SHIPPING_THRESHOLD_CENTS = 5_000
_SHIPPING_FEE_CENTS = 500
_MAX_SUBTOTAL_CENTS = 100_000_000_000


def _discounted_total(subtotal_cents: int, percent: int) -> int:
    if not (0 <= subtotal_cents <= _MAX_SUBTOTAL_CENTS):
        raise ValueError("subtotal exceeds supported range")
    if not (0 <= percent <= 100):
        raise ValueError("coupon percent must be in 0..=100")
    return (subtotal_cents * (100 - percent)) // 100


def legacy_order_total(subtotal_cents: int, percent: int) -> int:
    discounted = _discounted_total(subtotal_cents, percent)
    fee = 0 if subtotal_cents >= _FREE_SHIPPING_THRESHOLD_CENTS else _SHIPPING_FEE_CENTS
    return discounted + fee


def is_allowlisted_difference(subtotal_cents: int, percent: int) -> bool:
    return (
        subtotal_cents >= _FREE_SHIPPING_THRESHOLD_CENTS
        and _discounted_total(subtotal_cents, percent) < _FREE_SHIPPING_THRESHOLD_CENTS
    )
