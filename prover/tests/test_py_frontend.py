import unittest

from proverlib.py_frontend import parse_source


def codes(diagnostics):
    return [d.code for d in diagnostics]


class PyFrontendTests(unittest.TestCase):
    def test_parses_pricing_example(self):
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]
        source = (root / "prover" / "examples" / "python" / "pricing.py").read_text()
        functions, diagnostics = parse_source(source, "prover/examples/python/pricing.py")
        self.assertEqual(diagnostics, [])
        self.assertEqual([f["name"] for f in functions], ["apply_coupon", "shipping_fee", "order_total"])
        by_name = {f["name"]: f for f in functions}
        self.assertEqual(by_name["apply_coupon"]["return_type"], "Int")
        self.assertEqual(
            [p["name"] for p in by_name["apply_coupon"]["params"]], ["subtotal", "percent"]
        )
        self.assertEqual(len(by_name["apply_coupon"]["requires"]), 1)
        self.assertEqual(len(by_name["apply_coupon"]["ensures"]), 1)
        self.assertEqual(by_name["order_total"]["body"]["kind"], "let")

    def test_missing_ensures_and_malformed_contract(self):
        source = """
@requires("x >= 0")
def no_post(x: int) -> int:
    return x
"""
        _, diags = parse_source(source, "t.py")
        self.assertIn("missing_contract", codes(diags))

        source = """
@requires("x >=")
@ensures("result == x")
def bad(x: int) -> int:
    return x
"""
        _, diags = parse_source(source, "t.py")
        self.assertIn("malformed_contract", codes(diags))

        source = """
@requires(123)
@ensures("result == x")
def bad(x: int) -> int:
    return x
"""
        _, diags = parse_source(source, "t.py")
        self.assertIn("malformed_contract", codes(diags))

    def test_unsupported_types_and_decorators(self):
        for src, code in [
            ("@ensures('result == x')\ndef f(x) -> int:\n    return x\n", "unsupported_type"),
            ("@ensures('result == x')\ndef f(x: float) -> int:\n    return x\n", "unsupported_type"),
            (
                "@ensures('result == x')\ndef f(x: int) -> str:\n    return x\n",
                "unsupported_type",
            ),
            (
                "@other\ndef f(x: int) -> int:\n    return x\n",
                "unsupported_decorator",
            ),
            (
                "@requires('x >= 0', 'x <= 10')\n@ensures('result == x')\ndef f(x: int) -> int:\n    return x\n",
                "malformed_contract",
            ),
        ]:
            _, diags = parse_source(src, "t.py")
            self.assertIn(code, codes(diags), f"source={src!r} codes={codes(diags)}")

    def test_rejects_unsupported_statements(self):
        cases = [
            ("import os\n", "unsupported_import"),
            ("@ensures('result >= 0')\ndef f(x: int) -> int:\n    for i in range(3):\n        x = x + i\n    return x\n", "unsupported_statement"),
            ("@ensures('result >= 0')\ndef f(x: int) -> int:\n    while x > 0:\n        x = x - 1\n    return x\n", "unsupported_statement"),
            ("@ensures('result >= 0')\ndef f(x: int) -> int:\n    try:\n        return x\n    except Exception:\n        return 0\n", "unsupported_statement"),
            ("@ensures('result == x')\ndef f(x: int) -> int:\n    x += 1\n    return x\n", "unsupported_statement"),
            ("@ensures('result == x')\ndef f(x: int) -> int:\n    x = 1\n    x = 2\n    return x\n", "unsupported_statement"),
        ]
        for src, code in cases:
            _, diags = parse_source(src, "t.py")
            self.assertIn(code, codes(diags), f"source={src!r} codes={codes(diags)}")

    def test_rejects_unsupported_expressions(self):
        cases = [
            "@ensures('result == x')\ndef f(x: int) -> int:\n    return x.y\n",
            "@ensures('result == x')\ndef f(x: int) -> int:\n    return [x][0]\n",
            "@ensures('result == x')\ndef f(x: int) -> int:\n    return 'a'\n",
            "@ensures('result == x')\ndef f(x: int) -> float:\n    return 1.5\n",
            "@ensures('result == x')\ndef f(x: int) -> int:\n    return (lambda: x)()\n",
            "@ensures('result == x')\ndef f(x: int) -> int:\n    return [i for i in x]\n",
        ]
        for src in cases:
            _, diags = parse_source(src, "t.py")
            self.assertTrue(diags, f"expected diagnostics for {src!r}")

    def test_line_numbers_are_one_based(self):
        source = "\n\n@ensures('result == x')\ndef f(x: int) -> int:\n    for i in x:\n        pass\n    return x\n"
        _, diags = parse_source(source, "t.py")
        self.assertTrue(any(d.line == 5 for d in diags), [(d.code, d.line) for d in diags])

    def test_builtins_and_comparison_chains(self):
        source = """
@requires("0 <= x < 10")
@ensures("result == floorDiv(x, 2) + floorMod(x, 2)")
def f(x: int) -> int:
    return floorDiv(x, 2) + floorMod(x, 2)
"""
        functions, diags = parse_source(source, "t.py")
        self.assertEqual(diags, [])
        self.assertEqual(len(functions), 1)
        self.assertEqual(functions[0]["body"]["kind"], "bin")

    def test_no_functions_module(self):
        functions, diags = parse_source("x = 1\n", "t.py")
        self.assertEqual(functions, [])
        self.assertTrue(diags)


if __name__ == "__main__":
    unittest.main()
