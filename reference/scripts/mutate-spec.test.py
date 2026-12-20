#!/usr/bin/env python3
import importlib.util
import pathlib
import unittest

HERE = pathlib.Path(__file__).resolve().parent


def load_module():
    spec = importlib.util.spec_from_file_location("mutate_spec", HERE / "mutate-spec.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class MutateSpecTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_apply_mutation_replaces_exactly_one_occurrence(self):
        text = "a >= b\n"
        result = self.mod.apply_mutation(text, ">=", ">")
        self.assertEqual(result, "a > b\n")

    def test_apply_mutation_rejects_missing_or_ambiguous_match(self):
        with self.assertRaises(ValueError):
            self.mod.apply_mutation("abc", "x", "y")
        with self.assertRaises(ValueError):
            self.mod.apply_mutation("x x", "x", "y")

    def test_classify_verus_proof_error(self):
        out = "error: postcondition not satisfied\n --> src/pricing.rs:14:9\n"
        self.assertEqual(self.mod.classify_verus_output(out), ("killed", "proof"))

    def test_classify_verus_spot_error(self):
        out = "error: assertion failed\n --> src/../verification/spots/pricing_spots.rs:20:5\n"
        self.assertEqual(self.mod.classify_verus_output(out), ("killed", "spot"))

    def test_classify_verus_success_is_survived(self):
        out = "verification results:: 14 verified, 0 errors\n"
        self.assertEqual(self.mod.classify_verus_output(out), ("survived", "none"))


if __name__ == "__main__":
    unittest.main()
