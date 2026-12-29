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

    def test_functions_only_a_contract_uses_are_left_out(self):
        text = "@Pure\ndef total(n):\n    return n + 1\n\ndef f(n):\n    Ensures(Result() == total(n))\n    return n + 1\n"
        self.assertEqual(test_gap.spec_only(text), {"total"})
        self.assertEqual(test_gap.spec_only(text + "\ndef g(n):\n    return total(n)\n"), set())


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
