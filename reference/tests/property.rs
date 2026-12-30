use prooflab::boundary::{
    decode_rule, encode_rule, normalize_coupon_code, parse_coupon_percent, PriceRule,
};
use prooflab::pricing::{
    apply_coupon, order_total, shipping_fee, FREE_SHIPPING_THRESHOLD_CENTS, MAX_SUBTOTAL_CENTS,
    SHIPPING_FEE_CENTS,
};
use proptest::prelude::*;
use proptest::strategy::ValueTree;
use proptest::test_runner::{RngSeed, TestRunner};
use std::io::Write;
use std::sync::Once;

/// The proptest setup for the variables that `lookup` returns: `PROP_SEED`
/// (default 42) and `PROP_CASES` (default 256).
fn config(lookup: impl Fn(&str) -> Option<String>) -> ProptestConfig {
    let number = |name: &str, default: u64| match lookup(name) {
        Some(value) => value
            .parse()
            .unwrap_or_else(|_| panic!("{name} must be a whole number, got {value:?}")),
        None => default,
    };
    ProptestConfig {
        cases: u32::try_from(number("PROP_CASES", 256)).expect("PROP_CASES must fit in u32"),
        rng_seed: RngSeed::Fixed(number("PROP_SEED", 42)),
        failure_persistence: None,
        ..ProptestConfig::default()
    }
}

fn env_config() -> ProptestConfig {
    static ANNOUNCE: Once = Once::new();
    let config = config(|name| std::env::var(name).ok());
    // Written to the handle directly, so the test harness does not capture it.
    ANNOUNCE.call_once(|| {
        let line = format!(
            "PROP_SEED={} PROP_CASES={}\n",
            config.rng_seed, config.cases
        );
        let _ = std::io::stderr().write_all(line.as_bytes());
    });
    config
}

proptest! {
    #![proptest_config(env_config())]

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
fn seed_and_cases_come_from_the_environment() {
    let unset = config(|_| None);
    assert_eq!((unset.rng_seed, unset.cases), (RngSeed::Fixed(42), 256));

    let set = config(|name| match name {
        "PROP_SEED" => Some("9".to_string()),
        "PROP_CASES" => Some("20000".to_string()),
        _ => None,
    });
    assert_eq!((set.rng_seed, set.cases), (RngSeed::Fixed(9), 20000));

    let draw = |config: ProptestConfig| {
        let mut runner = TestRunner::new(config);
        (0..8)
            .map(|_| {
                (0u64..=MAX_SUBTOTAL_CENTS)
                    .new_tree(&mut runner)
                    .unwrap()
                    .current()
            })
            .collect::<Vec<_>>()
    };
    assert_eq!(draw(unset.clone()), draw(unset.clone()));
    assert_ne!(draw(unset), draw(set));
}

#[test]
fn invalid_percent_rejected() {
    assert_eq!(parse_coupon_percent("101"), None);
    assert_eq!(parse_coupon_percent("abc"), None);
}
