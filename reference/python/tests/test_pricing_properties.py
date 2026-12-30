import contextlib
import io
import os
import unittest
from unittest import mock

from hypothesis import given, strategies as st

from prooflab.pricing import (
    FREE_SHIPPING_THRESHOLD_CENTS,
    MAX_SUBTOTAL_CENTS,
    SHIPPING_FEE_CENTS,
    apply_coupon,
    order_total,
    shipping_fee,
)
from prooflab.pricing_legacy import is_allowlisted_difference, legacy_order_total
from tests import seeds

subtotals = st.integers(min_value=0, max_value=MAX_SUBTOTAL_CENTS)
percents = st.integers(min_value=0, max_value=100)


def drawn_examples():
    """The subtotals a seeds.fixed property draws under the current environment."""
    drawn = []
    with contextlib.redirect_stdout(io.StringIO()):

        @seeds.fixed
        @given(subtotals)
        def record(subtotal):
            drawn.append(subtotal)

    record()
    return drawn


class PricingPropertyTests(unittest.TestCase):
    def test_seed_comes_from_the_environment(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("PROP_SEED", None)
            self.assertEqual(seeds.prop_seed(), 42)
            default_examples = drawn_examples()
            self.assertEqual(drawn_examples(), default_examples)
            os.environ["PROP_SEED"] = "9"
            self.assertEqual(seeds.prop_seed(), 9)
            self.assertNotEqual(drawn_examples(), default_examples)

    @seeds.fixed
    @given(subtotals, percents)
    def test_order_total_matches_contract(self, subtotal, percent):
        discounted = (subtotal * (100 - percent)) // 100
        expected = discounted + (0 if discounted >= FREE_SHIPPING_THRESHOLD_CENTS else SHIPPING_FEE_CENTS)
        self.assertEqual(order_total(subtotal, percent), expected)

    @seeds.fixed
    @given(subtotals)
    def test_shipping_cutoff_inclusive(self, subtotal):
        self.assertEqual(shipping_fee(FREE_SHIPPING_THRESHOLD_CENTS + subtotal), 0)
        if subtotal > 0:
            self.assertEqual(shipping_fee(FREE_SHIPPING_THRESHOLD_CENTS - 1), SHIPPING_FEE_CENTS)
        self.assertEqual(shipping_fee(FREE_SHIPPING_THRESHOLD_CENTS), 0)

    @seeds.fixed
    @given(subtotals, percents)
    def test_coupon_extremes_and_bounds(self, subtotal, percent):
        self.assertEqual(apply_coupon(subtotal, 0), subtotal)
        self.assertEqual(apply_coupon(subtotal, 100), 0)
        self.assertTrue(0 <= apply_coupon(subtotal, percent) <= subtotal)
        self.assertEqual(apply_coupon(subtotal, percent), (subtotal * (100 - percent)) // 100)

    @seeds.fixed
    @given(subtotals, percents)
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
