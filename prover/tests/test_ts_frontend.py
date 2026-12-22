import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from proverlib import py_frontend, ts_bridge
from proverlib.checker import check_functions
from proverlib.ir import canonical_json

ROOT = Path(__file__).resolve().parents[2]
TS_PRICING = ROOT / "prover" / "examples" / "ts" / "pricing.ts"
PY_PRICING = ROOT / "prover" / "examples" / "python" / "pricing.py"

TS_CALL_NAME_MAP = {
    "applyCoupon": "apply_coupon",
    "shippingFee": "shipping_fee",
    "orderTotal": "order_total",
}


def rename_calls(expr):
    if isinstance(expr, dict):
        out = {}
        for k, v in expr.items():
            if k == "name" and expr.get("kind") == "call":
                out[k] = TS_CALL_NAME_MAP.get(v, v)
            else:
                out[k] = rename_calls(v)
        return out
    if isinstance(expr, list):
        return [rename_calls(v) for v in expr]
    return expr


def ts_parse_source(source, display="x.ts"):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "x.ts"
        path.write_text(source)
        return ts_bridge.parse_file(str(path), display)


class TsFrontendTests(unittest.TestCase):
    def test_parses_ts_pricing_example(self):
        functions, diagnostics = ts_bridge.parse_file(str(TS_PRICING), "prover/examples/ts/pricing.ts")
        self.assertEqual(diagnostics, [])
        self.assertEqual(
            [f["name"] for f in functions],
            ["applyCoupon", "shippingFee", "orderTotal"],
        )
        by_name = {f["name"]: f for f in functions}
        self.assertEqual(by_name["applyCoupon"]["return_type"], "Int")
        self.assertEqual(
            [p["name"] for p in by_name["applyCoupon"]["params"]], ["subtotal", "percent"]
        )
        self.assertEqual(len(by_name["applyCoupon"]["requires"]), 1)
        self.assertEqual(len(by_name["applyCoupon"]["ensures"]), 1)
        self.assertEqual(by_name["orderTotal"]["body"]["kind"], "let")

    def test_cross_language_ir_parity(self):
        py_fns, py_diags = py_frontend.parse_file(str(PY_PRICING), "prover/examples/python/pricing.py")
        ts_fns, ts_diags = ts_bridge.parse_file(str(TS_PRICING), "prover/examples/ts/pricing.ts")
        self.assertEqual(py_diags, [])
        self.assertEqual(ts_diags, [])
        py_by_name = {f["name"]: f for f in py_fns}
        for ts_fn in ts_fns:
            py_name = TS_CALL_NAME_MAP[ts_fn["name"]]
            py_fn = py_by_name[py_name]
            self.assertEqual(ts_fn["params"], py_fn["params"], py_name)
            self.assertEqual(ts_fn["return_type"], py_fn["return_type"], py_name)
            self.assertEqual(
                canonical_json(rename_calls(ts_fn["requires"])),
                canonical_json(py_fn["requires"]),
                py_name,
            )
            self.assertEqual(
                canonical_json(rename_calls(ts_fn["ensures"])),
                canonical_json(py_fn["ensures"]),
                py_name,
            )
            self.assertEqual(
                canonical_json(rename_calls(ts_fn["body"])),
                canonical_json(py_fn["body"]),
                py_name,
            )

    def test_ts_pricing_proves(self):
        functions, diagnostics = ts_bridge.parse_file(str(TS_PRICING), "prover/examples/ts/pricing.ts")
        results, diags = check_functions(functions, diagnostics)
        self.assertEqual(diags, [])
        self.assertEqual(len(results), 3)
        for result in results:
            self.assertEqual(result["status"], "proved", result)

    def test_ts_buggy_cutoff_counterexample(self):
        source = """
//@ requires: total >= 0n
//@ ensures: result == (total >= 5000n ? 0n : 500n)
export function shippingFee(total: bigint): bigint {
  return total > 5000n ? 0n : 500n;
}
"""
        functions, diagnostics = ts_parse_source(source)
        self.assertEqual(diagnostics, [])
        results, diags = check_functions(functions, diagnostics)
        self.assertEqual(diags, [])
        self.assertEqual(results[0]["status"], "counterexample")
        self.assertIn("total", results[0]["counterexample"])

    def test_ts_rejections(self):
        cases = [
            ("//@ ensures: result == x\nexport function f(x: number): number { return x; }\n", "unsupported_type"),
            ("//@ ensures: result == x\nexport function f(x: bigint): bigint { let x = 1n; return x; }\n", "unsupported_statement"),
            ("//@ ensures: result == x\nexport function f(x: bigint): bigint { for (;;) { return x; } }\n", "unsupported_statement"),
            ("//@ ensures: result == x\nexport function f(x: bigint): bigint { return x + 'a'; }\n", "unsupported_expression"),
            ("//@ ensures: result == x\nexport function f(x: bigint): bigint { return `${x}`; }\n", "unsupported_expression"),
            ("//@ ensures: result == x\nexport function f(x: bigint): bigint { return x; }\nimport fs from 'node:fs';\n", "unsupported_import"),
            ("export function f(x: bigint): bigint { return x; }\n", "missing_contract"),
            ("//@ requires: x >=\n//@ ensures: result == x\nexport function f(x: bigint): bigint { return x; }\n", "malformed_contract"),
            ("//@ ensures: result == x\nexport function f(x: bigint): bigint { return x.y; }\n", "unsupported_expression"),
            ("//@ ensures: result == x\nexport function f(x: any): any { return x; }\n", "unsupported_type"),
            ("//@ ensures: result == 9007199254740993n\nexport function f(): bigint { return 9007199254740993n; }\n", "unsupported_expression"),
        ]
        for src, code in cases:
            _, diagnostics = ts_parse_source(src)
            self.assertIn(code, [d.code for d in diagnostics], f"source={src!r} got={[(d.code, d.message) for d in diagnostics]}")

    def test_ts_line_numbers(self):
        source = "\n\n//@ ensures: result == x\nexport function f(x: bigint): bigint {\n  for (;;) { return x; }\n}\n"
        _, diagnostics = ts_parse_source(source)
        self.assertTrue(any(d.line == 5 for d in diagnostics), [(d.code, d.line) for d in diagnostics])


if __name__ == "__main__":
    unittest.main()
