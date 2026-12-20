pub const FREE_SHIPPING_THRESHOLD_CENTS: u64 = 5_000;
pub const SHIPPING_FEE_CENTS: u64 = 500;
pub const MAX_SUBTOTAL_CENTS: u64 = 100_000_000_000;

/// Apply a coupon percentage with floor rounding.
pub fn apply_coupon(subtotal_cents: u64, percent: u64) -> u64 {
    assert!(percent <= 100, "coupon percent must be <= 100");
    ((subtotal_cents as u128 * (100 - percent) as u128) / 100) as u64
}

/// Shipping is free at or above the threshold on the discounted total.
pub fn shipping_fee(total_after_discount_cents: u64) -> u64 {
    if total_after_discount_cents >= FREE_SHIPPING_THRESHOLD_CENTS {
        0
    } else {
        SHIPPING_FEE_CENTS
    }
}

/// Coupon first, then shipping cutoff on the discounted total.
pub fn order_total(subtotal_cents: u64, percent: u64) -> u64 {
    assert!(
        subtotal_cents <= MAX_SUBTOTAL_CENTS,
        "subtotal exceeds supported maximum"
    );
    let discounted = apply_coupon(subtotal_cents, percent);
    discounted + shipping_fee(discounted)
}
