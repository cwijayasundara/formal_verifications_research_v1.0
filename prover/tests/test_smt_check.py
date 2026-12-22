import unittest

from proverlib.checker import check_functions
from proverlib.ir import validate_module
from proverlib.py_frontend import parse_source
from proverlib.smt import encode_expr, inline_lets


def parse(source, path="t.py"):
    functions, diagnostics = parse_source(source, path)
    return functions, diagnostics


def check(source, path="t.py", **kwargs):
    functions, diagnostics = parse(source, path)
    return check_functions(functions, diagnostics, **kwargs)


class SmtTests(unittest.TestCase):
    def test_inline_lets_substitutes(self):
        expr = {
            "kind": "let",
            "name": "x",
            "value": {"kind": "int", "value": 2},
            "body": {
                "kind": "bin",
                "op": "+",
                "left": {"kind": "var", "name": "x"},
                "right": {"kind": "var", "name": "y"},
            },
        }
        flat = inline_lets(expr)
        self.assertEqual(flat["kind"], "bin")
        self.assertEqual(flat["left"], {"kind": "int", "value": 2})

    def test_encode_expressions(self):
        self.assertEqual(encode_expr({"kind": "int", "value": 5}), "5")
        self.assertEqual(encode_expr({"kind": "bool", "value": True}), "true")
        self.assertEqual(
            encode_expr(
                {
                    "kind": "bin",
                    "op": "//",
                    "left": {"kind": "var", "name": "x"},
                    "right": {"kind": "int", "value": 100},
                }
            ),
            "(div x 100)",
        )
        self.assertEqual(
            encode_expr(
                {
                    "kind": "bin",
                    "op": "!=",
                    "left": {"kind": "var", "name": "x"},
                    "right": {"kind": "int", "value": 0},
                }
            ),
            "(not (= x 0))",
        )

    def test_divisor_must_be_positive_literal(self):
        for src in [
            "@ensures('result == x')\ndef f(x: int) -> int:\n    return x // 0\n",
            "@ensures('result == x')\ndef f(x: int) -> int:\n    return x % -2\n",
            "@ensures('result == x')\ndef f(x: int) -> int:\n    return x // x\n",
        ]:
            functions, _ = parse(src)
            diags = validate_module(functions)
            self.assertIn("unsupported_divisor", [d.code for d in diags], src)

    def test_recursion_and_unknown_calls_rejected(self):
        functions, _ = parse(
            "@ensures('result == x')\ndef f(x: int) -> int:\n    return f(x)\n"
        )
        self.assertIn("unsupported_recursion", [d.code for d in validate_module(functions)])

        functions, _ = parse(
            "@ensures('result == x')\ndef f(x: int) -> int:\n    return g(x)\n"
        )
        self.assertIn("invalid_ir", [d.code for d in validate_module(functions)])


class CheckTests(unittest.TestCase):
    def test_pricing_functions_prove(self):
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]
        source = (root / "prover" / "examples" / "python" / "pricing.py").read_text()
        results, diagnostics = check(source, "prover/examples/python/pricing.py")
        self.assertEqual(diagnostics, [])
        self.assertEqual(len(results), 3)
        for result in results:
            self.assertEqual(result["status"], "proved", result)
            self.assertIsNone(result["counterexample"])

    def test_buggy_exclusive_cutoff_has_counterexample(self):
        source = """
@requires("total >= 0")
@ensures("result == (0 if total >= 5000 else 500)")
def shipping_fee(total: int) -> int:
    return 0 if total > 5000 else 500
"""
        results, diagnostics = check(source)
        self.assertEqual(diagnostics, [])
        self.assertEqual(results[0]["status"], "counterexample")
        self.assertIn("total", results[0]["counterexample"])
        self.assertEqual(results[0]["counterexample"]["total"], "5000")

    def test_buggy_factor_and_rounding_have_counterexamples(self):
        factor = """
@requires("subtotal >= 0 and percent >= 0 and percent <= 100")
@ensures("result == (subtotal * (100 - percent)) // 100")
def apply_coupon(subtotal: int, percent: int) -> int:
    return (subtotal * (101 - percent)) // 100
"""
        results, _ = check(factor)
        self.assertEqual(results[0]["status"], "counterexample")
        self.assertTrue(results[0]["counterexample"])

        rounding = """
@requires("subtotal >= 0 and percent >= 0 and percent <= 100")
@ensures("result == (subtotal * (100 - percent)) // 100")
def apply_coupon(subtotal: int, percent: int) -> int:
    return (subtotal * (100 - percent) + 99) // 100
"""
        results, _ = check(rounding)
        self.assertEqual(results[0]["status"], "counterexample")

    def test_weakened_spec_lets_buggy_body_prove(self):
        source = """
@requires("x >= 0")
@ensures("result >= 0")
def f(x: int) -> int:
    return x + 1
"""
        results, _ = check(source)
        self.assertEqual(results[0]["status"], "proved")

    def test_negative_counterexample_value_parseable(self):
        source = """
@requires("x >= -10")
@ensures("result >= 0")
def f(x: int) -> int:
    return x
"""
        results, _ = check(source)
        self.assertEqual(results[0]["status"], "counterexample")
        value = int(results[0]["counterexample"]["x"])
        self.assertTrue(-10 <= value <= -1, value)

    def test_unsat_requires_proves(self):
        source = """
@requires("x > 10 and x < 5")
@ensures("result == 999")
def f(x: int) -> int:
    return x
"""
        results, _ = check(source)
        self.assertEqual(results[0]["status"], "proved")


if __name__ == "__main__":
    unittest.main()
