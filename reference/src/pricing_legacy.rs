//! Legacy pricing oracle used for differential testing.
//!
//! The single intended migration difference: the legacy implementation applies
//! the free-shipping cutoff to the pre-discount subtotal.

use crate::pricing::{
    apply_coupon, shipping_fee, FREE_SHIPPING_THRESHOLD_CENTS,
};

pub fn legacy_order_total(subtotal_cents: u64, percent: u64) -> u64 {
    let discounted = apply_coupon(subtotal_cents, percent);
    discounted + shipping_fee(subtotal_cents)
}

pub fn is_allowlisted_difference(subtotal_cents: u64, percent: u64) -> bool {
    subtotal_cents >= FREE_SHIPPING_THRESHOLD_CENTS
        && apply_coupon(subtotal_cents, percent) < FREE_SHIPPING_THRESHOLD_CENTS
}
