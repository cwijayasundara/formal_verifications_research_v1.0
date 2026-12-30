#!/usr/bin/env python3
"""Tests for test_gap.py and verify_skill.py on small real projects."""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import test_gap  # noqa: E402

PY = '''"""Fees."""


def fee(total: int) -> int:
    """Free from 5000."""
    if total >= 5000:
        return 0
    return 500


def unused() -> int:
    return 7
'''
WEAK = "import sys\nsys.path.insert(0, 'src')\nimport fees\nassert fees.fee(9000) == 0\nfees.fee(1)\n"
STRONG = WEAK + "assert fees.fee(5000) == 0 and fees.fee(4999) == 500\n"
TS = '''export interface Cart {
  total: number;
}

export function fee(cart: Cart): number {
  if (cart.total >= 5000) {
    return 0;
  } else {
    return 500;
  }
}

export const never = (): number => {
  return 7;
};
'''
TS_TEST = '''import { fee } from "../src/fees.ts";
if (fee({ total: 9000 }) !== 0) throw new Error("fee");
'''
SKILL = '''---
name: verify
description: How to check fees.
---

# Verify fees

## Feature map
- **Fees** (`src/fees.py`): free from 5000.

## Fast check
```bash
python3 tests/check.py
```

## Full checks
None.

## When a check fails
Three rounds, then ask.

## Flaky tests
Find the cause.
'''


def node_runs_typescript() -> bool:
    return bool(shutil.which("node")) and subprocess.run(
        ["node", "-e", "require('node:module').stripTypeScriptTypes('let a: number')"], capture_output=True).returncode == 0


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self.put("src/fees.py", PY)

    def put(self, rel: str, text: str) -> None:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text)

    def cli(self, script: str, *args: str):
        return subprocess.run([sys.executable, str(SCRIPTS / script), "--root", str(self.root), *args],
                              capture_output=True, text=True, timeout=120)


class GapTests(Base):
    def test_python_coverage_and_survivors_are_measured(self):
        self.put("tests/check.py", WEAK)
        row = test_gap.measure(self.root, ["src/fees.py"], ["python3 tests/check.py"])
        self.assertEqual(row["files"][0]["lines_not_run"], [12])
        self.assertEqual(row["files"][0]["statement_coverage"], 0.8333)
        self.assertTrue(row["files"][0]["gap"])
        self.assertIn("fee, line 6: >= becomes >", {s["change"] for s in row["survivors"]})
        self.assertNotIn(12, {s["line"] for s in row["survivors"]})        # a line no test runs is not a survivor
        self.assertEqual((self.root / "src/fees.py").read_text(), PY)      # only copies are changed

    def test_better_tests_close_the_gap(self):
        self.put("tests/check.py", STRONG)
        row = test_gap.measure(self.root, ["src/fees.py"], ["python3 tests/check.py"])["files"][0]
        self.assertEqual((row["mutants_survived"], row["gap"]), (0, False))
        self.assertGreater(row["mutants_total"], 3)

    @unittest.skipUnless(node_runs_typescript(), "needs Node 22.18 or newer")
    def test_typescript_coverage_ignores_types_and_finds_missed_lines(self):
        self.put("package.json", '{"type": "module"}')
        self.put("src/fees.ts", TS)
        self.put("tests/check.ts", TS_TEST)
        row = test_gap.measure(self.root, ["src/fees.ts"], ["node tests/check.ts"], min_coverage=0.5)
        self.assertEqual(row["files"][0]["lines_not_run"], [9, 14])
        self.assertTrue(row["survivors"])

    def test_failing_tests_and_files_never_loaded_are_reported(self):
        self.put("tests/check.py", "raise SystemExit(3)\n")
        proc = self.cli("test_gap.py", "--file", "src/fees.py", "--tests", "python3 tests/check.py")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("must pass", proc.stderr)
        self.put("tests/check.py", "")
        proc = self.cli("test_gap.py", "--file", "src/fees.py", "--tests", "python3 tests/check.py")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("not loaded by the tests", proc.stdout)

    def test_a_digit_in_a_regular_expression_is_not_a_number(self):
        text = "export function f(a: string): number {\n  const x = 8 / 2 / 1;\n  if (/^[0-9/]{3}\\/1$/i.test(a)) return 4;\n  return a.replace( /7/g, '').length;\n}\n"
        mutated = {text[c[0]:c[1]] for c in test_gap.changes(text, "a.ts", set(range(1, 9)), 40)}
        self.assertEqual(mutated & set("0123456789"), set("8214"))

    def test_functions_only_a_contract_uses_are_left_out(self):
        text = "@Pure\ndef total(n):\n    return n + 1\n\ndef f(n):\n    Ensures(Result() == total(n))\n    return n + 1\n"
        self.assertEqual(test_gap.spec_only(text), {"total"})
        self.assertEqual(test_gap.spec_only(text + "\ndef g(n):\n    return total(n)\n"), set())


class BaselineTests(Base):
    """--baseline compares this run with a report saved before tests were pruned."""

    def run_gap(self, suite: str, *args: str):
        self.put("tests/check.py", suite)
        return self.cli("test_gap.py", "--file", "src/fees.py", "--tests", "python3 tests/check.py", *args)

    def save_baseline(self, suite: str = STRONG, *args: str) -> str:
        path = str(self.root / "before.json")
        proc = self.run_gap(suite, "--out", path, *args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return path

    def lost(self, proc) -> list[str]:
        return [line for line in proc.stdout.splitlines() if line.startswith("LOST ")]

    def assert_refused(self, proc, message: str) -> None:
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn(message, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_a_prune_that_loses_a_catch_is_refused(self):
        before = self.save_baseline()
        proc = self.run_gap(WEAK, "--baseline", before, "--out", str(self.root / "after.json"))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("LOST src/fees.py: fee, line 6: >= becomes >   | if total >= 5000:", self.lost(proc))
        self.assertTrue(json.loads((self.root / "after.json").read_text())["survivors"])

    def test_a_prune_that_loses_nothing_passes(self):
        before = self.save_baseline()
        proc = self.run_gap(STRONG, "--baseline", before)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(self.lost(proc), [])

    def test_a_line_no_test_runs_any_more_is_a_loss(self):
        before = self.save_baseline()
        upper = WEAK.replace("fees.fee(1)\n", "assert fees.fee(5000) == 0\n")
        proc = self.run_gap(upper, "--baseline", before)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("LOST src/fees.py: line 8 is no longer run by any test", self.lost(proc))

    def test_part_of_a_statement_that_no_test_runs_any_more_is_a_loss(self):
        self.put("src/fees.py", "def f(x, y):\n    return (x and\n            y > 5)\n")
        head = "import sys\nsys.path.insert(0, 'src')\nimport fees\nassert fees.f(0, 6) == 0\n"
        before = self.save_baseline(head + "assert fees.f(1, 6) is True\nassert fees.f(1, 5) is False\n")
        proc = self.run_gap(head, "--baseline", before)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertEqual(self.lost(proc), ["LOST src/fees.py: line 3 is no longer run by any test"])

    def test_a_baseline_without_the_run_lines_needs_to_be_measured_again(self):
        path = pathlib.Path(self.save_baseline())
        report = json.loads(path.read_text())
        del report["files"][0]["lines_run"]
        path.write_text(json.dumps(report))
        self.assert_refused(self.run_gap(STRONG, "--baseline", str(path)),
                            "does not record which lines ran; measure the baseline again")

    def test_a_file_no_test_loads_any_more_is_a_loss(self):
        before = self.save_baseline()
        proc = self.run_gap("", "--baseline", before)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertEqual(self.lost(proc), ["LOST src/fees.py: no test loads the file any more"])

    def test_changed_source_file_set_or_limit_needs_a_new_baseline(self):
        before = self.save_baseline()
        proc = self.run_gap(STRONG, "--baseline", before, "--max-mutants", "3")
        self.assert_refused(proc, "measure the baseline again: --max-mutants differs")
        self.put("src/other.py", "X = 1\n")
        both = STRONG + "import other\n"
        out = self.root / "after.json"
        proc = self.run_gap(both, "--file", "src/other.py", "--baseline", before, "--out", str(out))
        self.assert_refused(proc, "measure the baseline again: src/other.py is in only one of the two runs")
        self.assertEqual(len(json.loads(out.read_text())["files"]), 2)    # the report is still written
        self.put("src/fees.py", PY + "\n")
        self.assert_refused(self.run_gap(STRONG, "--baseline", before), "measure the baseline again: src/fees.py changed")

    def test_a_baseline_that_cannot_be_read_as_a_report_is_refused(self):
        report = json.loads(pathlib.Path(self.save_baseline()).read_text())
        bad = self.root / "bad.json"
        self.assert_refused(self.run_gap(STRONG, "--baseline", str(bad)), "cannot read the baseline")
        for text in ("not json", "[]", "{}", json.dumps({**report, "schema": "other/v1"}),
                     json.dumps({**report, "survivors": [{"file": "src/fees.py"}]}),
                     json.dumps({**report, "files": [None]})):
            bad.write_text(text)
            self.assert_refused(self.run_gap(STRONG, "--baseline", str(bad)), "baseline")

    def test_the_report_does_not_overwrite_the_baseline(self):
        before = self.save_baseline()
        saved = pathlib.Path(before).read_text()
        self.assert_refused(self.run_gap(WEAK, "--baseline", before, "--out", before), "overwrite the baseline")
        self.assertEqual(pathlib.Path(before).read_text(), saved)

    def test_the_same_change_twice_on_a_line_is_counted(self):
        one = {"file": "a.py", "line": 1, "change": "f, line 1: 1 becomes 2"}
        other = {**one, "change": "f, line 1: + becomes -"}
        self.assertEqual(test_gap.losses({"survivors": [one]}, {"survivors": [one, one, other]}), [one, other])
        self.assertEqual(test_gap.losses({"survivors": [one, one]}, {"survivors": [one]}), [])


class VerifySkillTests(Base):
    def setUp(self):
        super().setUp()
        self.put("tests/check.py", STRONG)
        self.put(".claude/skills/verify/SKILL.md", SKILL)

    def report(self, *args: str) -> dict:
        return json.loads(self.cli("verify_skill.py", "--json", *args).stdout)

    def test_good_skill_passes_and_is_stressed(self):
        r = self.report()
        self.assertTrue(r["ok"], r["problems"])
        self.assertEqual([x["exit_code"] for x in r["runs"]], [0, 0, 0])
        self.assertTrue(any(c["status"] == "caught" for c in r["changes"]))

    def test_check_that_notices_nothing_is_a_problem(self):
        self.put("tests/check.py", "")
        self.assertIn("noticed none", " ".join(self.report()["problems"]))

    def test_flaky_slow_and_tree_changing_checks_are_problems(self):
        self.put("tests/check.py", "import pathlib, sys\np = pathlib.Path('n')\nif p.exists(): sys.exit(1)\np.write_text('')\n")
        self.assertIn("run 2 exited 1", " ".join(self.report()["problems"]))
        self.put("tests/check.py", "import time\ntime.sleep(5)\n")
        self.assertIn("took longer", " ".join(self.report("--max-seconds", "1")["problems"]))
        self.put("tests/check.py", "open('src/fees.py', 'a').write('\\n')\n")
        self.assertIn("changes tracked files: src/fees.py", " ".join(self.report()["problems"]))

    def test_incomplete_skill_is_not_run(self):
        self.put(".claude/skills/verify/SKILL.md", SKILL.replace("src/fees.py", "src/gone.py").replace("## Flaky tests", "## Other"))
        r = self.report()
        self.assertEqual(r["runs"], [])
        self.assertIn("src/gone.py", " ".join(r["problems"]))
        self.assertIn("'Flaky tests'", " ".join(r["problems"]))


if __name__ == "__main__":
    unittest.main()
