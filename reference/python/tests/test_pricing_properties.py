import unittest

from hypothesis import given, settings, strategies as st

from prooflab.pricing import (
    FREE_SHIPPING_THRESHOLD_CENTS,
    MAX_SUBTOTAL_CENTS,
    SHIPPING_FEE_CENTS,
    apply_coupon,
    order_total,
    shipping_fee,
)
from prooflab.pricing_legacy import is_allowlisted_difference, legacy_order_total

subtotals = st.integers(min_value=0, max_value=MAX_SUBTOTAL_CENTS)
percents = st.integers(min_value=0, max_value=100)


class PricingPropertyTests(unittest.TestCase):
    @given(subtotals, percents)
    @settings(derandomize=True, max_examples=200)
    def test_order_total_matches_contract(self, subtotal, percent):
        discounted = (subtotal * (100 - percent)) // 100
        expected = discounted + (0 if discounted >= FREE_SHIPPING_THRESHOLD_CENTS else SHIPPING_FEE_CENTS)
        self.assertEqual(order_total(subtotal, percent), expected)

    @given(subtotals)
    @settings(derandomize=True, max_examples=200)
    def test_shipping_cutoff_inclusive(self, subtotal):
        self.assertEqual(shipping_fee(FREE_SHIPPING_THRESHOLD_CENTS + subtotal), 0)
        if subtotal > 0:
            self.assertEqual(shipping_fee(FREE_SHIPPING_THRESHOLD_CENTS - 1), SHIPPING_FEE_CENTS)
        self.assertEqual(shipping_fee(FREE_SHIPPING_THRESHOLD_CENTS), 0)

    @given(subtotals, percents)
    @settings(derandomize=True, max_examples=200)
    def test_coupon_extremes_and_bounds(self, subtotal, percent):
        self.assertEqual(apply_coupon(subtotal, 0), subtotal)
        self.assertEqual(apply_coupon(subtotal, 100), 0)
        self.assertTrue(0 <= apply_coupon(subtotal, percent) <= subtotal)
        self.assertEqual(apply_coupon(subtotal, percent), (subtotal * (100 - percent)) // 100)

    @given(subtotals, percents)
    @settings(derandomize=True, max_examples=200)
    def test_differential_legacy_only_differs_when_allowlisted(self, subtotal, percent):
        differs = legacy_order_total(subtotal, percent) != order_total(subtotal, percent)
        self.assertEqual(differs, is_allowlisted_difference(subtotal, percent))

    def test_empty_order_and_negative_total(self):
        self.assertEqual(apply_coupon(0, 10), 0)
        self.assertEqual(order_total(0, 10), SHIPPING_FEE_CENTS)
        with self.assertRaises(ValueError):
            shipping_fee(-1)

    def test_invalid_inputs_raise_value_error(self):
        for args in [(-1, 10), (MAX_SUBTOTAL_CENTS + 1, 10), (100, -1), (100, 101)]:
            with self.assertRaises(ValueError):
                order_total(*args)
            with self.assertRaises(ValueError):
                apply_coupon(*args)
