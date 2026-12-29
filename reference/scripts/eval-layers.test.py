#!/usr/bin/env python3
import importlib.util
import pathlib
import unittest

HERE = pathlib.Path(__file__).resolve().parent


def load_module():
    spec = importlib.util.spec_from_file_location("eval_layers", HERE / "eval-layers.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class EvalLayersTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_apply_replacement_requires_exactly_one_match(self):
        self.assertEqual(self.mod.apply_replacement("a >= b", ">=", ">"), "a > b")
        with self.assertRaises(ValueError):
            self.mod.apply_replacement("abc", "x", "y")
        with self.assertRaises(ValueError):
            self.mod.apply_replacement("x x", "x", "y")

    def test_defect_schema_has_twelve_entries(self):
        defects = self.mod.load_defects()
        self.assertEqual(len(defects), 12)
        ids = [d["id"] for d in defects]
        self.assertEqual(len(set(ids)), 12)
        for defect in defects:
            for key in ("id", "module", "file", "find", "replace", "description", "origin"):
                self.assertIn(key, defect)
            self.assertIn(defect["module"], ("pricing", "auth"))

    def test_summarize_counts_v1_formal_and_v2(self):
        results = [
            {"id": "d1", "v1_detected": True, "examples_detected": False, "formal_detected": False, "v2_detected": True},
            {"id": "d2", "v1_detected": False, "examples_detected": True, "formal_detected": True, "v2_detected": True},
            {"id": "d3", "v1_detected": False, "examples_detected": False, "formal_detected": False, "v2_detected": False},
        ]
        summary = self.mod.summarize(results)
        self.assertEqual(summary, {"total": 3, "v1": 1, "v1_with_examples": 2, "formal": 1, "v2": 2, "v2_missed": 1})


if __name__ == "__main__":
    unittest.main()
