use prooflab::boundary::{decode_rule, encode_rule, parse_coupon_percent, PriceRule};

#[test]
fn decode_rule_parses_valid_and_rejects_malformed() {
    let rule = PriceRule {
        threshold_cents: 5000,
        fee_cents: 500,
    };
    assert_eq!(decode_rule(&encode_rule(rule)), Some(rule));
    assert_eq!(decode_rule("5000:500"), Some(rule));
    assert_eq!(decode_rule("5000:500:1"), None);
    assert_eq!(decode_rule("5000"), None);
    assert_eq!(decode_rule("abc:500"), None);
    assert_eq!(decode_rule(""), None);
}

#[test]
fn parse_coupon_percent_accepts_values_in_range() {
    assert_eq!(parse_coupon_percent("10"), Some(10));
    assert_eq!(parse_coupon_percent(" 10% "), Some(10));
    assert_eq!(parse_coupon_percent("0"), Some(0));
    assert_eq!(parse_coupon_percent("100"), Some(100));
}

#[test]
fn parse_coupon_percent_rejects_out_of_range_and_garbage() {
    assert_eq!(parse_coupon_percent("101"), None);
    assert_eq!(parse_coupon_percent("-1"), None);
    assert_eq!(parse_coupon_percent("abc"), None);
    assert_eq!(parse_coupon_percent(""), None);
}
