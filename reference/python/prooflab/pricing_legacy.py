"""Legacy pricing oracle used for differential testing (mirrors Rust pricing_legacy.rs)."""

from prooflab.pricing import (
    FREE_SHIPPING_THRESHOLD_CENTS,
    apply_coupon,
    shipping_fee,
)


def legacy_order_total(subtotal_cents: int, percent: int) -> int:
    discounted = apply_coupon(subtotal_cents, percent)
    return discounted + shipping_fee(subtotal_cents)


def is_allowlisted_difference(subtotal_cents: int, percent: int) -> bool:
    return (
        subtotal_cents >= FREE_SHIPPING_THRESHOLD_CENTS
        and apply_coupon(subtotal_cents, percent) < FREE_SHIPPING_THRESHOLD_CENTS
    )
