#!/usr/bin/env python3
"""Tests for refute-spot.py: the refuted twin is injected into the verus! block and the verdict is exact."""
import importlib.util
import pathlib
import unittest

HERE = pathlib.Path(__file__).resolve().parent


def load():
    spec = importlib.util.spec_from_file_location("refute_spot", HERE / "refute-spot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Inject(unittest.TestCase):
    def test_injects_before_the_closing_brace_of_the_verus_block(self):
        mod = load()
        text = "verus! {\n\npub fn a() {}\n\n}\n"
        out = mod.inject(text, mod.REFUTED_FN)
        self.assertIn("pub fn refuted_coupon_101_at_10_percent_is_91()", out)
        self.assertTrue(out.rstrip().endswith("}"))
        self.assertLess(out.index("pub fn a() {}"), out.index("pub fn refuted_coupon"))
        self.assertLess(out.index("pub fn refuted_coupon"), out.rindex("}"))

    def test_refuses_a_file_without_a_verus_block(self):
        mod = load()
        with self.assertRaises(ValueError):
            mod.inject("// no block\n", mod.REFUTED_FN)

    def test_refuses_to_inject_twice(self):
        mod = load()
        once = mod.inject("verus! {\n}\n", mod.REFUTED_FN)
        with self.assertRaises(ValueError):
            mod.inject(once, mod.REFUTED_FN)


class Verdict(unittest.TestCase):
    def test_verifier_accepting_the_wrong_answer_is_a_failure(self):
        mod = load()
        msg = mod.verdict(0, "", "refuted_coupon_101_at_10_percent_is_91")
        self.assertEqual(msg, mod.FAILURE_MESSAGE)

    def test_verifier_rejection_is_success_only_when_it_names_the_function(self):
        mod = load()
        real = ("error: assertion failed\n  --> src/../verification/spots/pricing_spots.rs:49:12\n"
                "   |     assert(_discounted == 91);\n   |            ^^^^^^^^^^^^^^^^^ assertion failed")
        self.assertEqual(mod.verdict(1, real, "refuted_coupon_101_at_10_percent_is_91"), mod.SUCCESS)
        # an assertion failure elsewhere, or a compile error in the SPOT file, is not this refutation
        self.assertEqual(mod.verdict(1, "error: assertion failed\n  --> src/pricing.rs:10:5", "x"), mod.FAILURE_MESSAGE)
        # a different failure (for example a typo) is not a refutation
        self.assertEqual(mod.verdict(1, "error: unresolved name", "refuted_coupon_101_at_10_percent_is_91"), mod.FAILURE_MESSAGE)


if __name__ == "__main__":
    unittest.main()
