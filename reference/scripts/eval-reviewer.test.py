#!/usr/bin/env python3
import importlib.util
import pathlib
import unittest

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("eval_reviewer", HERE / "eval-reviewer.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class EvalReviewerTests(unittest.TestCase):
    def test_cases_are_distinct_and_leak_nothing(self):
        cases = mod.build_cases()
        self.assertEqual(len(cases), 14)
        self.assertEqual(len({c["code"] for c in cases}), 14)
        for c in cases:
            for leak in ("ensures", "requires", "verus", "nonlinear_arith", "vstd"):
                self.assertNotIn(leak, c["code"])
            self.assertEqual(c["code"].count("{"), c["code"].count("}"))

    def test_intent_excludes_evidence_table(self):
        for m in ("pricing", "auth"):
            self.assertIn("Decision Cards", mod.intent_for(m))
            self.assertNotIn("Spec Landscape", mod.intent_for(m))


if __name__ == "__main__":
    unittest.main()
