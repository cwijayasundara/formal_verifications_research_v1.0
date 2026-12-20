use prooflab::pricing::{order_total, MAX_SUBTOTAL_CENTS};

// Note: coupon rounding, 10% calculation, and 4999/5000 shipping boundary
// example tests were pruned after Verus contracts + SPOTs superseded them for
// all valid inputs. End-to-end order composition and the input cap stay here.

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
