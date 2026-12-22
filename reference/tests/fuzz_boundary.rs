use prooflab::boundary::{
    decode_rule, encode_rule, normalize_coupon_code, parse_coupon_percent, PriceRule,
};
use prooflab::fuzz::run_boundary_fuzz;

#[test]
fn bounded_boundary_fuzz_is_clean() {
    let r = run_boundary_fuzz(1, 10_000);
    assert_eq!(r.iterations, 10_000);
    assert!(r.failures.is_empty(), "failures: {:?}", r.failures);
}

#[test]
fn boundary_fuzzer_is_deterministic() {
    let a = run_boundary_fuzz(7, 500);
    let b = run_boundary_fuzz(7, 500);
    assert_eq!(a.seed, b.seed);
    assert_eq!(a.iterations, b.iterations);
    assert_eq!(a.failures, b.failures);
}

#[test]
fn decode_rule_known_cases() {
    assert_eq!(
        decode_rule("5000:500"),
        Some(PriceRule {
            threshold_cents: 5000,
            fee_cents: 500
        })
    );
    for bad in [
        "", "1", "1:2:3", ":2", "1:", "a:2", "1_0:2", "-1:2", " 1:2", "1:2 ",
    ] {
        assert_eq!(decode_rule(bad), None, "input {bad:?}");
    }
    assert_eq!(
        decode_rule(&encode_rule(PriceRule {
            threshold_cents: 0,
            fee_cents: u64::MAX
        }))
        .unwrap(),
        PriceRule {
            threshold_cents: 0,
            fee_cents: u64::MAX
        }
    );
}

#[test]
fn parse_coupon_percent_known_cases() {
    assert_eq!(parse_coupon_percent("0"), Some(0));
    assert_eq!(parse_coupon_percent("100%"), Some(100));
    assert_eq!(parse_coupon_percent(" 25 % "), Some(25));
    for bad in ["", "101", "abc", "-1", "1.5", "%", "1%%", "1_0"] {
        assert_eq!(parse_coupon_percent(bad), None, "input {bad:?}");
    }
}

#[test]
fn normalize_known_cases() {
    assert_eq!(normalize_coupon_code("  saVe10% "), "SAVE10%");
    assert_eq!(normalize_coupon_code("é"), "é");
}
