"""Contract-like TypeScript comments must be parsed or reported, never dropped."""

import unittest

from proverlib.checker import check_functions
from tests.test_ts_frontend import ts_parse_source

FN = "export function f(x: bigint): bigint {\n  return 1n;\n}\n"
GOOD = "//@ ensures: result >= 0n\n"


def codes(diagnostics):
    return [d.code for d in diagnostics]


class TsContractCommentTests(unittest.TestCase):
    def assert_reported(self, source, line=None):
        functions, diagnostics = ts_parse_source(source)
        self.assertIn("malformed_contract", codes(diagnostics), source)
        self.assertEqual(functions, [], f"function must not be checked: {source!r}")
        if line is not None:
            self.assertIn(line, [d.line for d in diagnostics], source)

    def test_near_miss_comments_are_reported(self):
        for comment in [
            "//@ ensure: result == 5n",
            "//@ require: x > 0n",
            "//@ Ensures: result == 5n",
            "//@ ensrues: result == 5n",
            "//@ ensures result == 5n",
            "//@ ensures:",
            "//@ensures",
            "// @ensures: result == 5n",
            "// @ ensrues: result == 5n",
            "// ensures: result == 5n",
            "/*@ ensures: result == 5n */",
            "/** @ensures: result == 5n */",
        ]:
            with self.subTest(comment=comment):
                self.assert_reported(GOOD + comment + "\n" + FN, line=2)

    def test_contract_inside_body_is_reported(self):
        self.assert_reported(GOOD + "export function f(x: bigint): bigint {\n  //@ ensures: result == 5n\n  return 1n;\n}\n", line=3)

    def test_contract_on_previous_functions_closing_line_is_reported(self):
        source = GOOD + "export function g(x: bigint): bigint { return 1n; } //@ ensures: result == 5n\n" + GOOD + FN
        _, diagnostics = ts_parse_source(source)
        self.assertIn(("malformed_contract", 2), [(d.code, d.line) for d in diagnostics])

    def test_contract_after_last_function_is_reported(self):
        _, diagnostics = ts_parse_source(GOOD + FN + "//@ ensures: result == 5n\n")
        self.assertIn(("malformed_contract", 5), [(d.code, d.line) for d in diagnostics])

    def test_commented_out_contract_is_not_active(self):
        # A `requires: false` inside a block comment must not become an assumption.
        source = "/*\n//@ requires: false\n*/\n//@ ensures: result == 5n\n" + FN
        functions, diagnostics = ts_parse_source(source)
        self.assertEqual(diagnostics, [])
        results, _ = check_functions(functions, diagnostics)
        self.assertEqual(results[0]["status"], "counterexample")

    def test_ordinary_comments_are_accepted(self):
        source = (
            "// @ts-check\n// Seeded defect: cutoff is exclusive.\n/** Returns a fee. @param x total */\n"
            "// This function requires care and ensures nothing.\n" + GOOD
            + "export function f(x: bigint): bigint {\n  // why: constant\n  return 1n;\n}\n// end\n"
        )
        functions, diagnostics = ts_parse_source(source)
        self.assertEqual(diagnostics, [])
        self.assertEqual(len(functions), 1)
        self.assertEqual(len(functions[0]["ensures"]), 1)


if __name__ == "__main__":
    unittest.main()
