// The example tests as they stood before four were pruned (commit 3f4c0c4).
// eval-layers.py copies this file into its scratch crate to measure what pruning cost.
// It is not part of the crate's own test suite.

use prooflab::pricing::{
    apply_coupon, order_total, shipping_fee, FREE_SHIPPING_THRESHOLD_CENTS, MAX_SUBTOTAL_CENTS,
    SHIPPING_FEE_CENTS,
};

#[test]
fn coupon_ten_percent_of_1000_is_900() {
    assert_eq!(apply_coupon(1000, 10), 900);
}

#[test]
fn coupon_rounds_down() {
    assert_eq!(apply_coupon(101, 10), 90);
}

#[test]
fn shipping_free_at_exactly_5000() {
    assert_eq!(shipping_fee(FREE_SHIPPING_THRESHOLD_CENTS), 0);
}

#[test]
fn shipping_costs_500_below_5000() {
    assert_eq!(
        shipping_fee(FREE_SHIPPING_THRESHOLD_CENTS - 1),
        SHIPPING_FEE_CENTS
    );
}

#[test]
fn order_total_applies_coupon_before_shipping() {
    // 5000 - 10% = 4500; below cutoff, so +500 shipping = 5000.
    assert_eq!(order_total(5000, 10), 5000);
}

#[test]
fn order_total_free_shipping_after_discount() {
    // 6000 - 10% = 5400; >= 5000, so no shipping.
    assert_eq!(order_total(6000, 10), 5400);
}

#[test]
fn max_subtotal_constant_is_bounded() {
    assert_eq!(MAX_SUBTOTAL_CENTS, 100_000_000_000);
}