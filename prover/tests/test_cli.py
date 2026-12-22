import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "prover" / "proofcheck.py"
PRICING = ROOT / "prover" / "examples" / "python" / "pricing.py"


def run_cli(*args):
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )


class CliTests(unittest.TestCase):
    def test_pricing_json_is_deterministic_and_proved(self):
        first = run_cli(str(PRICING), "--no-cache", "--json")
        second = run_cli(str(PRICING), "--no-cache", "--json")
        self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
        self.assertEqual(first.stdout, second.stdout)
        report = json.loads(first.stdout)
        self.assertEqual(report["schema"], "prooflab.prover.report.v1")
        self.assertEqual(len(report["results"]), 3)
        self.assertEqual([r["name"] for r in report["results"]], ["apply_coupon", "shipping_fee", "order_total"])
        for result in report["results"]:
            self.assertEqual(result["status"], "proved")
            self.assertEqual(result["cache"], "miss")
            self.assertIsNone(result["counterexample"])
        self.assertEqual(report["summary"]["proved"], 3)
        self.assertEqual(report["summary"]["counterexample"], 0)
        self.assertEqual(report["diagnostics"], [])

    def test_buggy_file_exits_one_with_counterexample(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "buggy.py"
            path.write_text(
                """
@requires("total >= 0")
@ensures("result == (0 if total >= 5000 else 500)")
def shipping_fee(total: int) -> int:
    return 0 if total > 5000 else 500
"""
            )
            proc = run_cli(str(path), "--no-cache", "--json")
            self.assertEqual(proc.returncode, 1)
            report = json.loads(proc.stdout)
            result = report["results"][0]
            self.assertEqual(result["status"], "counterexample")
            self.assertIn("total", result["counterexample"])
            self.assertEqual(report["summary"]["counterexample"], 1)

    def test_unsupported_construct_reports_diagnostic_not_proved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.py"
            path.write_text(
                """
@ensures("result == x")
def f(x: int) -> int:
    for i in range(3):
        pass
    return x
"""
            )
            proc = run_cli(str(path), "--no-cache", "--json")
            self.assertEqual(proc.returncode, 1)
            report = json.loads(proc.stdout)
            self.assertEqual(report["results"], [])
            codes = [d["code"] for d in report["diagnostics"]]
            self.assertIn("unsupported_statement", codes)
            self.assertEqual(report["summary"]["proved"], 0)

    def test_unfold_flag_reports_unfolded_functions(self):
        proc = run_cli(str(PRICING), "--no-cache", "--json", "--unfold", "apply_coupon")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        report = json.loads(proc.stdout)
        by_name = {r["name"]: r for r in report["results"]}
        self.assertEqual(by_name["order_total"]["unfolded"], ["apply_coupon"])
        self.assertEqual(by_name["shipping_fee"]["unfolded"], [])
        self.assertTrue(all(r["status"] == "proved" for r in report["results"]))

    def test_unknown_unfold_and_usage_errors(self):
        proc = run_cli(str(PRICING), "--no-cache", "--json", "--unfold", "nosuch")
        self.assertEqual(proc.returncode, 1)
        report = json.loads(proc.stdout)
        self.assertIn("unknown_unfold", [d["code"] for d in report["diagnostics"]])

        with tempfile.TemporaryDirectory() as tmp:
            txt = Path(tmp) / "x.txt"
            txt.write_text("hi")
            self.assertEqual(run_cli(str(txt)).returncode, 2)
            missing = Path(tmp) / "missing.py"
            self.assertEqual(run_cli(str(missing)).returncode, 2)

    def test_cache_dir_second_run_hits(self):
        with tempfile.TemporaryDirectory() as tmp:
            r1 = run_cli(str(PRICING), "--json", "--cache-dir", tmp)
            r2 = run_cli(str(PRICING), "--json", "--cache-dir", tmp)
            self.assertEqual(r1.returncode, 0)
            self.assertEqual(r2.returncode, 0)
            first = json.loads(r1.stdout)
            second = json.loads(r2.stdout)
            self.assertTrue(all(r["cache"] == "miss" for r in first["results"]))
            self.assertTrue(all(r["cache"] == "hit" for r in second["results"]))
            self.assertTrue(all(r["status"] == "proved" for r in second["results"]))

    def test_empty_file_reports_no_functions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.py"
            path.write_text("\n")
            proc = run_cli(str(path), "--no-cache", "--json")
            self.assertEqual(proc.returncode, 1)
            report = json.loads(proc.stdout)
            self.assertIn("no_functions", [d["code"] for d in report["diagnostics"]])

    def test_human_output(self):
        proc = run_cli(str(PRICING), "--no-cache")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("apply_coupon", proc.stdout)
        self.assertIn("proved", proc.stdout)
        self.assertIn("summary:", proc.stdout)


if __name__ == "__main__":
    unittest.main()
