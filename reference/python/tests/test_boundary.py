import unittest

from prooflab.boundary import (
    PriceRule,
    decode_rule,
    encode_rule,
    normalize_coupon_code,
    parse_coupon_percent,
    parse_subtotal_cents,
    parse_u64,
)


class BoundaryTests(unittest.TestCase):
    def test_decode_rule_parses_valid_and_rejects_malformed(self):
        self.assertEqual(decode_rule("5000:500"), PriceRule(5000, 500))
        self.assertEqual(
            decode_rule("18446744073709551615:0"), PriceRule(18446744073709551615, 0)
        )
        for bad in [
            "",
            "1",
            "1:2:3",
            ":2",
            "1:",
            "a:2",
            "1_0:2",
            "-1:2",
            " 1:2",
            "1:2 ",
            "18446744073709551616:0",
        ]:
            self.assertIsNone(decode_rule(bad), f"input {bad!r}")

    def test_parse_coupon_percent_accepts_values_in_range(self):
        self.assertEqual(parse_coupon_percent("0"), 0)
        self.assertEqual(parse_coupon_percent("100%"), 100)
        self.assertEqual(parse_coupon_percent(" 25 % "), 25)
        for bad in ["", "101", "abc", "-1", "1.5", "%", "1%%", "1_0"]:
            self.assertIsNone(parse_coupon_percent(bad), f"input {bad!r}")

    def test_a_trailing_newline_is_refused_like_in_rust(self):
        self.assertIsNone(parse_u64("5\n"))
        self.assertIsNone(decode_rule("1:2\n"))

    def test_parse_subtotal_cents_accepts_only_the_supported_range(self):
        self.assertEqual(parse_subtotal_cents("0"), 0)
        self.assertEqual(parse_subtotal_cents("100000000000"), 100_000_000_000)
        self.assertEqual(parse_subtotal_cents(" 5000\n"), 5000)
        self.assertEqual(parse_subtotal_cents("\t\r\n 5 \t\r\n"), 5)
        self.assertEqual(parse_subtotal_cents("+5"), 5)
        self.assertEqual(parse_subtotal_cents("0" * 5000 + "5"), 5)
        for bad in [
            "100000000001",
            "-1",
            "",
            " ",
            "1.5",
            "1_000",
            "abc",
            "18446744073709551616",
            # Not trimmed: each language's built-in trim treats some of these differently.
            "\x855",
            "\x1c5",
            "\N{ZERO WIDTH NO-BREAK SPACE}5",
            "9" * 5000,
        ]:
            self.assertIsNone(parse_subtotal_cents(bad), f"input {bad!r}")

    def test_parse_u64_never_raises_on_long_text(self):
        self.assertIsNone(parse_u64("9" * 5000))
        self.assertEqual(parse_u64("0" * 5000 + "5"), 5)
        self.assertEqual(parse_u64("+" + "0" * 5000), 0)

    def test_encode_decode_round_trip(self):
        for rule in [PriceRule(0, 0), PriceRule(5000, 500), PriceRule(0, 2**64 - 1)]:
            self.assertEqual(decode_rule(encode_rule(rule)), rule)

    def test_normalize_coupon_code_is_idempotent(self):
        self.assertEqual(normalize_coupon_code("  saVe10% "), "SAVE10%")
        self.assertEqual(normalize_coupon_code("azAZ`{"), "AZAZ`{")  # both ends of a-z, and their neighbours
        self.assertEqual(normalize_coupon_code("é"), "é")
        self.assertEqual(normalize_coupon_code(normalize_coupon_code(" saVe10% ")), "SAVE10%")
