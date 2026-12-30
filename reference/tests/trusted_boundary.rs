use prooflab::boundary::{
    decode_rule, encode_rule, parse_coupon_percent, parse_subtotal_cents, PriceRule,
};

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

#[test]
fn parse_subtotal_cents_accepts_only_the_supported_range() {
    assert_eq!(parse_subtotal_cents("0"), Some(0));
    assert_eq!(parse_subtotal_cents("100000000000"), Some(100_000_000_000));
    assert_eq!(parse_subtotal_cents(" 5000\n"), Some(5000));
    assert_eq!(parse_subtotal_cents("\t\r\n 5 \t\r\n"), Some(5));
    assert_eq!(parse_subtotal_cents("+5"), Some(5));
    let zeros_then_five = format!("{}5", "0".repeat(5000));
    assert_eq!(parse_subtotal_cents(&zeros_then_five), Some(5));
    let nines = "9".repeat(5000);
    for bad in [
        "100000000001",
        "-1",
        "",
        " ",
        "1.5",
        "1_000",
        "abc",
        "18446744073709551616",
        // Not trimmed: each language's built-in trim treats some of these differently.
        "\u{85}5",
        "\u{1c}5",
        "\u{feff}5",
        nines.as_str(),
    ] {
        assert_eq!(parse_subtotal_cents(bad), None, "input {bad:?}");
    }
}
