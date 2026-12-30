//! Legacy pricing oracle used for differential testing.
//!
//! The single intended migration difference: the legacy implementation applies
//! the free-shipping cutoff to the pre-discount subtotal.
//!
//! The oracle has its own constants and arithmetic on purpose: an oracle that
//! calls the code it checks cannot see its defects.

const FREE_SHIPPING_THRESHOLD_CENTS: u64 = 5_000;
const SHIPPING_FEE_CENTS: u64 = 500;
const MAX_SUBTOTAL_CENTS: u64 = 100_000_000_000;

fn discounted_total(subtotal_cents: u64, percent: u64) -> u64 {
    assert!(
        subtotal_cents <= MAX_SUBTOTAL_CENTS,
        "subtotal exceeds supported maximum"
    );
    assert!(percent <= 100, "coupon percent must be <= 100");
    subtotal_cents * (100 - percent) / 100
}

pub fn legacy_order_total(subtotal_cents: u64, percent: u64) -> u64 {
    let discounted = discounted_total(subtotal_cents, percent);
    if subtotal_cents >= FREE_SHIPPING_THRESHOLD_CENTS {
        discounted
    } else {
        discounted + SHIPPING_FEE_CENTS
    }
}

pub fn is_allowlisted_difference(subtotal_cents: u64, percent: u64) -> bool {
    subtotal_cents >= FREE_SHIPPING_THRESHOLD_CENTS
        && discounted_total(subtotal_cents, percent) < FREE_SHIPPING_THRESHOLD_CENTS
}
