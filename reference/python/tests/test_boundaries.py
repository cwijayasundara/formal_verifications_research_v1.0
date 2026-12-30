"""Every case generated from the approved plan's input limits (boundaries.json),
checked against a formula written out here rather than taken from the library.
"""

import json
import pathlib
import unittest

from prooflab.pricing import apply_coupon, order_total, shipping_fee

CASES = pathlib.Path(__file__).resolve().parents[2] / "verification" / "plan" / "pricing" / "boundaries.json"


def payable(subtotal_cents, percent):
    return subtotal_cents * (100 - percent) // 100


def fee(total_after_discount_cents):
    return 0 if total_after_discount_cents >= 5000 else 500


def total(subtotal_cents, percent):
    discounted = payable(subtotal_cents, percent)
    return discounted + fee(discounted)


# symbol -> (library function, formula); an unknown symbol is a KeyError
KNOWN = {
    "apply_coupon": (apply_coupon, payable),
    "shipping_fee": (shipping_fee, fee),
    "order_total": (order_total, total),
}


def requirements():
    return json.loads(CASES.read_text())["requirements"]


def cases(kind):
    """(symbol, case) for every "accept" or "refuse" case in the file."""
    return [(r["symbol"], case) for r in requirements() for case in r[kind]]


class BoundaryCaseTests(unittest.TestCase):
    def test_accepted_cases_match_the_formula(self):
        accepted = cases("accept")
        self.assertTrue(accepted, "boundaries.json holds no accepted cases")
        for r in requirements():
            self.assertTrue(r["accept"], f"{r['id']} has no accepted cases")
        for symbol, case in accepted:
            function, formula = KNOWN[symbol]
            with self.subTest(symbol=symbol, **case):
                self.assertEqual(function(**case), formula(**case))

    def test_refused_cases_raise_value_error(self):
        refused = cases("refuse")
        self.assertTrue(refused, "boundaries.json holds no refused cases")
        for symbol, case in refused:
            function, _ = KNOWN[symbol]
            with self.subTest(symbol=symbol, **case), self.assertRaises(ValueError):
                function(**case)

    def test_values_worked_by_hand(self):
        self.assertEqual(apply_coupon(101, 10), 90)
        self.assertEqual(shipping_fee(4999), 500)
        self.assertEqual(shipping_fee(5000), 0)
        self.assertEqual(order_total(5000, 0), 5000)
        self.assertEqual(order_total(5000, 1), 5450)
        self.assertEqual(apply_coupon(99999999999, 1), 98999999999)
