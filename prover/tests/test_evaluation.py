import json
import subprocess
import sys
import unittest
from pathlib import Path

from proverlib.checker import check_functions
from proverlib.py_frontend import parse_source

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "prover" / "proofcheck.py"
PY_CLEAN = ROOT / "prover" / "examples" / "python" / "pricing.py"
TS_CLEAN = ROOT / "prover" / "examples" / "ts" / "pricing.ts"
PY_BUGGY = ROOT / "prover" / "examples" / "python" / "buggy_pricing.py"
TS_BUGGY = ROOT / "prover" / "examples" / "ts" / "buggy_pricing.ts"


def run_cli(*args):
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )


class EvaluationTests(unittest.TestCase):
    def test_clean_examples_exit_zero(self):
        for path in (PY_CLEAN, TS_CLEAN):
            proc = run_cli(str(path), "--no-cache", "--json")
            self.assertEqual(proc.returncode, 0, f"{path}: {proc.stdout}{proc.stderr}")
            report = json.loads(proc.stdout)
            self.assertEqual(report["summary"]["proved"], 3, path)
            self.assertEqual(report["summary"]["counterexample"], 0, path)

    def test_buggy_python_fixture_counterexamples(self):
        proc = run_cli(str(PY_BUGGY), "--no-cache", "--json")
        self.assertEqual(proc.returncode, 1)
        report = json.loads(proc.stdout)
        self.assertEqual(len(report["results"]), 3)
        for result in report["results"]:
            self.assertEqual(result["status"], "counterexample", result)
            self.assertTrue(result["counterexample"], result)
        self.assertEqual(report["summary"]["counterexample"], 3)

    def test_buggy_ts_fixture_counterexamples(self):
        proc = run_cli(str(TS_BUGGY), "--no-cache", "--json")
        self.assertEqual(proc.returncode, 1)
        report = json.loads(proc.stdout)
        self.assertEqual(len(report["results"]), 3)
        for result in report["results"]:
            self.assertEqual(result["status"], "counterexample", result)
            self.assertTrue(result["counterexample"], result)
        self.assertEqual(report["summary"]["counterexample"], 3)

    def test_opaque_vs_unfold_changes_proof(self):
        source = """
@requires("x >= 0")
@ensures("result >= 0")
def callee(x: int) -> int:
    return 5


@requires("x >= 0")
@ensures("result == 5")
def caller(x: int) -> int:
    return callee(x)
"""
        functions, diagnostics = parse_source(source, "t.py")
        opaque_results, opaque_diags = check_functions(functions, diagnostics, unfold=())
        self.assertEqual(opaque_diags, [])
        by_name = {r["name"]: r for r in opaque_results}
        self.assertEqual(by_name["callee"]["status"], "proved")
        self.assertEqual(by_name["caller"]["status"], "counterexample")

        unfolded_results, unfolded_diags = check_functions(functions, diagnostics, unfold={"callee"})
        self.assertEqual(unfolded_diags, [])
        by_name_u = {r["name"]: r for r in unfolded_results}
        self.assertEqual(by_name_u["callee"]["status"], "proved")
        self.assertEqual(by_name_u["caller"]["status"], "proved")
        self.assertEqual(by_name_u["caller"]["unfolded"], ["callee"])

    def test_weakened_contract_proves_buggy_body_as_spec_gap_evidence(self):
        source = """
@requires("x >= 0")
@ensures("result >= 0")
def weakened(x: int) -> int:
    return x + 1
"""
        functions, diagnostics = parse_source(source, "t.py")
        results, diags = check_functions(functions, diagnostics)
        self.assertEqual(diags, [])
        self.assertEqual(results[0]["status"], "proved")

    def test_unsupported_construct_reported(self):
        source = """
@ensures("result == x")
def bad(x: int) -> int:
    return x // 0
"""
        functions, diagnostics = parse_source(source, "t.py")
        results, diags = check_functions(functions, diagnostics)
        self.assertEqual(results, [])
        self.assertIn("unsupported_divisor", [d["code"] for d in diags])


if __name__ == "__main__":
    unittest.main()
