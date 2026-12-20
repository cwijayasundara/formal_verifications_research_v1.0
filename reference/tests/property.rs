use prooflab::boundary::{
    decode_rule, encode_rule, normalize_coupon_code, parse_coupon_percent, PriceRule,
};
use prooflab::pricing::{
    apply_coupon, order_total, shipping_fee, FREE_SHIPPING_THRESHOLD_CENTS, MAX_SUBTOTAL_CENTS,
    SHIPPING_FEE_CENTS,
};
use proptest::prelude::*;

proptest! {
    #![proptest_config(ProptestConfig {
        cases: 256,
        failure_persistence: None,
        ..ProptestConfig::default()
    })]

    #[test]
    fn rule_codec_round_trip(threshold in 0u64..1_000_000, fee in 0u64..10_000) {
        let rule = PriceRule { threshold_cents: threshold, fee_cents: fee };
        prop_assert_eq!(decode_rule(&encode_rule(rule)), Some(rule));
    }

    #[test]
    fn coupon_never_increases_price_and_floor_formula(
        subtotal in 0u64..=MAX_SUBTOTAL_CENTS,
        percent in 0u64..=100,
    ) {
        let discounted = apply_coupon(subtotal, percent);
        prop_assert!(discounted <= subtotal);
        let expected = (subtotal as u128 * (100 - percent) as u128 / 100) as u64;
        prop_assert_eq!(discounted, expected);
    }

    #[test]
    fn coupon_extremes(subtotal in 0u64..=MAX_SUBTOTAL_CENTS) {
        prop_assert_eq!(apply_coupon(subtotal, 0), subtotal);
        prop_assert_eq!(apply_coupon(subtotal, 100), 0);
    }

    #[test]
    fn shipping_biconditional(total in 0u64..=u64::MAX) {
        let fee = shipping_fee(total);
        prop_assert_eq!(fee == 0, total >= FREE_SHIPPING_THRESHOLD_CENTS);
        prop_assert!(fee == 0 || fee == SHIPPING_FEE_CENTS);
    }

    #[test]
    fn coupon_code_normalization_idempotent(raw in ".{0,64}") {
        let once = normalize_coupon_code(&raw);
        prop_assert_eq!(normalize_coupon_code(&once), once);
    }

    #[test]
    fn order_total_matches_reference(
        subtotal in 0u64..=MAX_SUBTOTAL_CENTS,
        percent in 0u64..=100,
    ) {
        let discounted = (subtotal as u128 * (100 - percent) as u128 / 100) as u64;
        let fee = if discounted >= FREE_SHIPPING_THRESHOLD_CENTS { 0 } else { SHIPPING_FEE_CENTS };
        prop_assert_eq!(order_total(subtotal, percent), discounted + fee);
    }

}

#[test]
fn invalid_percent_rejected() {
    assert_eq!(parse_coupon_percent("101"), None);
    assert_eq!(parse_coupon_percent("abc"), None);
}
