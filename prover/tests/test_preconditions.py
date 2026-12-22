"""Callers must establish each callee's `requires` at every executed call site."""

import tempfile
import unittest
from unittest import mock

from proverlib import checker
from proverlib.checker import check_functions
from proverlib.py_frontend import parse_source
from proverlib.z3_runner import SolverResult
from tests.test_ts_frontend import ts_parse_source

CALLEE = """
@requires("x >= 10")
@ensures("result == x - 10")
def callee(x: int) -> int:
    return x - 10

"""


def check(source, **kwargs):
    functions, diagnostics = parse_source(CALLEE + source, "t.py")
    results, diags = check_functions(functions, diagnostics, **kwargs)
    assert diags == [], diags
    return {r["name"]: r for r in results}


class PreconditionTests(unittest.TestCase):
    def assert_violation(self, result):
        self.assertEqual(result["status"], "counterexample", result)
        self.assertEqual([d["code"] for d in result["diagnostics"]], ["precondition_violation"], result)
        self.assertIn("callee", result["diagnostics"][0]["message"])
        self.assertLess(int(result["counterexample"]["x"]), 10)

    def caller(self, body, requires="x >= 0", ensures="result == result", **kwargs):
        lines = "".join(f"    {line}\n" for line in body)
        source = f'\n@requires("{requires}")\n@ensures("{ensures}")\ndef caller(x: int) -> int:\n{lines}'
        return check(source, **kwargs)["caller"]

    def test_violation_is_reported_even_when_postcondition_holds(self):
        self.assert_violation(self.caller(["return callee(x)"]))

    def test_violation_is_reported_when_unfolded(self):
        self.assert_violation(self.caller(["return callee(x)"], unfold={"callee"}))

    def test_established_precondition_proves(self):
        result = self.caller(["return callee(x)"], requires="x >= 10", ensures="result == x - 10")
        self.assertEqual(result["status"], "proved", result)
        self.assertEqual(result["diagnostics"], [])

    def test_guarded_calls_prove(self):
        for body in [
            ["return callee(x) if x >= 10 else 0"],
            ["return 0 if x < 10 else callee(x)"],
            ["return 1 if x >= 10 and callee(x) >= 0 else 0"],
            ["return 1 if x < 10 or callee(x) >= 0 else 0"],
        ]:
            with self.subTest(body=body):
                self.assertEqual(self.caller(body)["status"], "proved")

    def test_wrong_guard_is_reported(self):
        for body in [
            ["return callee(x) if x < 10 else 0"],
            ["return 1 if x >= 10 or callee(x) >= 0 else 0"],
            ["return 1 if callee(x) >= 0 and x >= 10 else 0"],
        ]:
            with self.subTest(body=body):
                self.assert_violation(self.caller(body))

    def test_unused_local_call_is_checked(self):
        self.assert_violation(self.caller(["y = callee(x)", "return 1"]))

    def test_local_call_runs_before_a_later_guard(self):
        self.assert_violation(self.caller(["y = callee(x)", "return y if x >= 10 else 0"]))

    def test_nested_call_uses_inner_contract(self):
        self.assertEqual(self.caller(["return callee(callee(x))"], requires="x >= 20")["status"], "proved")
        result = self.caller(["return callee(callee(x))"], requires="x >= 10")
        self.assertEqual(result["status"], "counterexample", result)

    def test_call_inside_an_argument_is_checked(self):
        # The outer call is always valid; only the inner one can fail.
        self.assert_violation(self.caller(["return callee(20 if callee(x) >= 0 else 30)"]))

    def test_contract_only_calls_are_not_call_sites(self):
        # Contract expressions are never executed, so they carry no obligation.
        result = self.caller(["return 1"], ensures="result == 1 or callee(x) == 0")
        self.assertEqual(result["status"], "proved", result)

    def test_unknown_precondition_is_not_proved(self):
        with mock.patch.object(checker, "run_z3", return_value=SolverResult("unknown", {}, "timeout")):
            result = self.caller(["return callee(x)"], requires="x >= 10")
        self.assertEqual(result["status"], "unknown")

    def test_violations_are_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            for _ in range(2):
                result = self.caller(["return callee(x)"], cache_dir=tmp, use_cache=True)
                self.assert_violation(result)
                self.assertEqual(result["cache"], "miss")

    def test_typescript_call_site_is_checked(self):
        source = (
            "//@ requires: x >= 10n\n//@ ensures: result == x - 10n\n"
            "export function callee(x: bigint): bigint { return x - 10n; }\n"
            "//@ requires: x >= 0n\n//@ ensures: result == result\n"
            "export function caller(x: bigint): bigint { return callee(x); }\n"
        )
        functions, diagnostics = ts_parse_source(source)
        results, diags = check_functions(functions, diagnostics)
        self.assertEqual(diags, [])
        self.assert_violation({r["name"]: r for r in results}["caller"])


if __name__ == "__main__":
    unittest.main()
