#!/usr/bin/env python3
"""Tests for the runners, and for each way a run that checked nothing once counted as proof.

unittest and node run for real on small projects. pytest, cargo, Playwright, Verus and TLC are read from
recorded output of the real tools, so these tests run without them.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import test_scripts  # noqa: E402
from test_scripts import run  # noqa: E402
import runners  # noqa: E402


class TrickTests(unittest.TestCase):
    """Each trick got PROVEN, or would have, for code nobody had checked."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()
        fixture = test_scripts.ScriptTests("test_proof_pack_computes_verdicts_and_reports")
        fixture.root = self.root
        self.ev = fixture._write_proof_fixture()
        self.assertEqual(self.verdict()[0], "PROVEN")

    def verdict(self) -> tuple[str, str]:
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", check=True)
        data = json.loads((self.root / "verification/demo/VERDICT.json").read_text())
        return data["overall"], " | ".join(r for v in data["verdicts"] for r in v["reasons"])

    def capture(self, kind, *command):
        run("capture_evidence.py", "--root", str(self.root), "--kind", kind, "--out", str(self.ev / f"{kind}.json"),
            "--track", "src/pricing.rs", "--", *command, check=True)
        return json.loads((self.ev / f"{kind}.json").read_text())

    def expect_not_proven(self, *words):
        overall, reasons = self.verdict()
        self.assertEqual(overall, "NOT PROVEN", reasons)
        for word in words:
            self.assertIn(word, reasons)

    def write_tests(self, body):
        (self.root / "tests").mkdir(exist_ok=True)
        (self.root / "tests/test_x.py").write_text("import unittest\nclass T(unittest.TestCase):\n" + body)

    def test_true_as_the_proof(self):
        self.assertIsNone(self.capture("proof", "true")["tool"])
        self.expect_not_proven("proof", "`true`", "not a verifier or test runner")

    def test_echo_of_a_verifier_result(self):
        self.capture("proof", "echo", "verification results:: 3 verified, 0 errors")
        self.expect_not_proven("proof", "`echo ", "not a verifier or test runner")

    def test_shell_around_a_verifier_result(self):
        self.capture("proof", "sh", "-c", "echo 'verification results:: 3 verified, 0 errors'")
        self.expect_not_proven("proof", "`sh ", "not a verifier or test runner")

    def test_oracle_run_with_no_tests(self):
        self.write_tests("    pass\n")
        self.capture("oracles", "cargo", "test", "--no-such-flag")            # a real tool that ran nothing
        self.expect_not_proven("oracles", "exited")
        for command in ([sys.executable, "-m", "unittest", "tests/test_x.py"], ["node", "--test", "tests/empty.test.mjs"]):
            (self.root / "tests/empty.test.mjs").write_text("export {};\n")
            self.capture("oracles", *command)
            self.expect_not_proven("oracles", "no tests ran")

    def test_oracle_run_where_every_test_is_skipped(self):
        self.write_tests("    @unittest.skip('later')\n    def test_a(self): pass\n")
        self.assertEqual(self.capture("oracles", sys.executable, "-m", "unittest", "tests/test_x.py")["counts"],
                         {"passed": 0, "failed": 0, "skipped": 1})
        self.expect_not_proven("oracles", "every test was skipped")

    def test_grep_as_the_mutation_command(self):
        plan = self.root / "mutation-plan.json"
        plan.write_text(json.dumps({"command": ["grep", "-q", "ok", "src/pricing.rs"], "mutants": [
            {"id": "M1", "file": "src/pricing.rs", "find": "ok", "replace": "no"}]}))
        run("spec_mutate.py", "--workspace", str(self.root), "--plan", str(plan), "--out", str(self.ev / "spec_mutation.json"), check=True)
        self.expect_not_proven("spec mutation", "`grep ", "not a verifier or test runner")

    def test_a_mutant_that_no_tool_could_check_is_not_hidden(self):
        data = json.loads((self.ev / "spec_mutation.json").read_text())
        data["mutants"].append({"id": "M2", "status": "unviable", "tool": None, "reason": "`true` is not a verifier"})
        (self.ev / "spec_mutation.json").write_text(json.dumps(data))
        self.expect_not_proven("M2", "`true`")

    def test_a_missing_verifier_kills_nothing(self):
        plan = self.root / "mutation-plan.json"
        plan.write_text(json.dumps({"command": ["cargo", "verus", "--no-such-flag"], "mutants": [
            {"id": "M1", "file": "src/pricing.rs", "find": "ok", "replace": "no"}]}))
        run("spec_mutate.py", "--workspace", str(self.root), "--plan", str(plan), "--out", str(self.ev / "spec_mutation.json"), check=True)
        self.expect_not_proven("killed nothing")

    def test_tests_as_the_proof(self):
        self.write_tests("    def test_a(self): pass\n")
        self.capture("proof", sys.executable, "-m", "unittest", "tests/test_x.py")
        self.expect_not_proven("proof", "unittest cannot give proof evidence")

    def test_a_replay_with_any_test_runner_counts(self):
        self.write_tests("    def test_a(self): pass\n")
        self.capture("trace_replay", sys.executable, "-m", "unittest", "tests/test_x.py")
        overall, reasons = self.verdict()
        self.assertEqual(overall, "PROVEN", reasons)

    def test_evidence_from_an_older_version(self):
        for name in ("proof", "oracles", "spec_mutation"):
            path = self.ev / f"{name}.json"
            before = path.read_text()
            data = json.loads(before)
            data.pop("tool", None)
            for m in data.get("mutants") or []:
                m.pop("tool")
            path.write_text(json.dumps(data))
            self.expect_not_proven("captured by an older version; run it again")
            path.write_text(before)

    def test_evidence_written_by_prove_keeps_working(self):
        data = json.loads((self.ev / "proof.json").read_text())
        (self.ev / "proof.json").unlink()
        new = {"kind": "proof", "command": ["prove.py", "--name", "demo"], "exit_code": 0, "errors": 0,
               "source_hashes": data["source_hashes"], "functions": [{"file": "src/pricing.rs", "name": "f", "status": "proved"}]}
        (self.ev / "proof.python.json").write_text(json.dumps(new))
        mutation = {"mutants": [{"id": "PM-src/a.py:1:1-<-><=", "status": "killed", "killer": "verifier"}], "summary": {"killed": 1}}
        (self.ev / "spec_mutation.json").write_text(json.dumps(mutation))
        overall, reasons = self.verdict()
        self.assertEqual(overall, "PROVEN", reasons)
        new["functions"][0]["status"] = "no_contract"
        (self.ev / "proof.python.json").write_text(json.dumps(new))
        self.expect_not_proven("proof.python", "no function was proved")


# --- recorded output of the real tools ---------------------------------------

PYTEST_XML = """<?xml version="1.0" encoding="utf-8"?><testsuites name="pytest tests"><testsuite name="pytest" errors="1" failures="1" skipped="2" tests="7">\
<testcase classname="test_a" name="test_R1_ok" time="0.000" /><testcase classname="test_a" name="test_R2_bad" time="0.000">\
<failure message="assert 1 == 2">&gt; def test_R2_bad(): assert 1==2</failure></testcase><testcase classname="test_a" name="test_R3" time="0.000">\
<skipped type="pytest.skip" message="x">test_a.py:4: x</skipped></testcase><testcase classname="test_a" name="test_R4" time="0.000">\
<skipped type="pytest.xfail" message="" /></testcase><testcase classname="test_a" name="test_R5[\\xe9 a\\nb]" time="0.000" />\
<testcase classname="test_a" name="test_R6_teardown" time="0.000"><error message="failed on teardown">boom</error></testcase>\
<testcase classname="test_a.TestK" name="test_in" time="0.000" /></testsuite></testsuites>"""
PYTEST_OK = '<testsuites><testsuite name="pytest"><testcase classname="test_a" name="test_R1_ok" /></testsuite></testsuites>'
PYTEST_NONE = '<testsuites><testsuite name="pytest" tests="0" /></testsuites>'
PYTEST_OUT = "FAILED test_a.py::test_R2_bad - assert 1 == 2\n========== 1 failed, 4 passed, 1 skipped, 1 xfailed, 1 error in 0.02s ==========\n"

CARGO = """
running 5 tests
test test_R3 ... ignored, slow
test test_R5 ... ignored
test test_R1_free ... ok
test test_R4_panics - should panic ... ok
test test_R2_bad ... FAILED

failures:

---- test_R2_bad stdout ----

thread 'test_R2_bad' (230410049) panicked at tests/pricing.rs:3:26:
assertion `left == right` failed

test result: FAILED. 2 passed; 1 failed; 2 ignored; 0 measured; 0 filtered out; finished in 0.00s

"""
CARGO_OK = """
running 1 test
test tests::test_R1_unit ... ok

test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s

   Doc-tests demo

running 1 test
test src/lib.rs - f (line 1) ... ok

test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.29s

"""
CARGO_NONE = "\nrunning 0 tests\n\ntest result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s\n\n"

PLAYWRIGHT = json.loads('''
{
 "suites": [
  {
   "title": "tests/a.spec.js",
   "file": "tests/a.spec.js",
   "specs": [
    {
     "title": "@R1 free “é”",
     "ok": true,
     "tags": [
      "R1"
     ],
     "tests": [
      {
       "expectedStatus": "passed",
       "projectName": "",
       "status": "expected"
      }
     ]
    },
    {
     "title": "R4 expected fail",
     "ok": true,
     "tags": [],
     "tests": [
      {
       "expectedStatus": "failed",
       "projectName": "",
       "status": "expected"
      }
     ]
    }
   ],
   "suites": [
    {
     "title": "group",
     "file": "tests/a.spec.js",
     "specs": [
      {
       "title": "R2 bad",
       "ok": false,
       "tags": [
        "R7"
       ],
       "tests": [
        {
         "expectedStatus": "passed",
         "projectName": "",
         "status": "unexpected"
        }
       ]
      },
      {
       "title": "R3",
       "ok": true,
       "tags": [],
       "tests": [
        {
         "expectedStatus": "skipped",
         "projectName": "",
         "status": "skipped"
        }
       ]
      }
     ]
    }
   ]
  }
 ],
 "errors": [],
 "stats": {
  "expected": 2,
  "skipped": 1,
  "unexpected": 1,
  "flaky": 0
 }
}
''')
PLAYWRIGHT_LIST = """
Running 7 tests using 3 workers

  3 passed (1s)
  ✘  3 tests/flaky.spec.js:1:48 › R5 flaky (3ms)

  1 failed
    tests/a.spec.js:3:28 › group › R2 bad @R7 ─────────────
  1 flaky
    tests/flaky.spec.js:1:48 › R5 flaky ───────────────────
  1 skipped
  4 passed (654ms)
"""

VERUS_OK = "verification results:: 2 verified, 0 errors\n"
VERUS_BAD = "error: postcondition not satisfied\n --> bad.rs:3:45\n\nverification results:: 1 verified, 1 errors\nerror: aborting due to 1 previous error\n"
VERUS_CARGO = ("verification results:: 2408 verified, 0 errors\nverification results:: %d verified, 0 errors\nverification results:: 0 verified, 0 errors\n",
               "    Checking vstd v0.0.0-2026-12-13-1030\n    Checking prooflab v0.1.0 (/w/cv)\n    Finished `dev` profile in 15.57s\n")

TLC_OK = """TLC2 Version 2026.12.16.022133 (rev: 7c00e6c)
Computing initial states...
Finished computing initial states: 1 distinct state generated at 2026-12-30 10:48:05.
Model checking completed. No error has been found.
  Estimates of the probability that TLC did not check all reachable states
90 states generated, 49 distinct states found, 0 states left on queue.
The depth of the complete state graph search is 9.
"""
TLC_BAD = """Error: Invariant RoleNeverChanges is violated.
Error: The behavior up to this point is:
State 1: <Initial predicate>
32 states generated, 21 distinct states found, 0 states left on queue.
"""
TLC_PARSE = "***Parse Error***\nWas expecting \"---- MODULE (beginning of module)\"\nError: Parsing or semantic analysis failed.\n"


class RunnerCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()

    def put(self, rel, text="") -> str:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text)
        return rel

    def check(self, runner, *paths, kinds=("example",)):
        return {"id": "unit", "runner": runner, "kinds": list(kinds), "paths": list(paths)}

    def go(self, runner, *paths, timeout=60, **kw):
        res = runners.run(self.check(runner, *paths, **kw), self.root, timeout)
        self.assertEqual(set(res), {"id", "runner", "kinds", "command", "ok", "problems", "tests", "counts", "duration_sec", "output_tail"})
        self.assertEqual(res["ok"], not res["problems"])
        return res

    def recorded(self, runner, *paths, code=0, out="", err="", report=None, **kw):
        """run() with the tool replaced by what it once printed and wrote."""
        def fake(cmd, cwd, env, timeout):
            self.cmd, self.env = cmd, env
            for a in cmd:
                if report is not None and a.startswith("--junitxml="):
                    pathlib.Path(a.split("=", 1)[1]).write_text(report)
            return code, out, err
        with mock.patch.object(runners, "run_bounded", fake):
            return self.go(runner, *paths, **kw)

    def outcomes(self, res):
        return {t["id"]: t["outcome"] for t in res["tests"]}

    def fails(self, res, *words):
        self.assertFalse(res["ok"])
        for word in words:
            self.assertIn(word, " | ".join(res["problems"]))


class RequirementIdTests(unittest.TestCase):
    def test_whole_tokens_only(self):
        for text, ids in (("test_R1_free_shipping", ["R1"]), ("@R1 free shipping", ["R1"]), ("test_R10_x", ["R10"]), ("xR1 R1x éR1 r1", []),
                          ("R2 > R1.R2\nR3", ["R2", "R1", "R3"]), ("", [])):
            self.assertEqual(runners.requirement_ids(text), ids, text)


class ProblemTests(RunnerCase):
    def bad(self, words, **change):
        self.put("tests/test_a.py")
        found = runners.problems({**self.check("unittest", "tests/test_a.py"), **change}, self.root)
        self.assertTrue(any(words in f for f in found), found)

    def test_a_good_check_has_none(self):
        self.put("tests/test_a.py")
        self.assertEqual(runners.problems(self.check("unittest", "tests/test_a.py", kinds=("example", "integration")), self.root), [])

    def test_each_wrong_shape_is_named(self):
        (self.root / "link.py").symlink_to("/etc/hosts")
        self.bad("unknown runner 'make'", runner="make")
        self.bad("unknown runner", runner=["pytest"])
        self.bad("unknown kind 'magic'", kinds=["magic"])
        self.bad("at least one kind", kinds=[])
        self.bad("unknown key args", args=["-k", "x"])
        self.bad("needs an id", id="")
        self.bad("at least one file", paths=[])
        self.bad("does not exist", paths=["tests/none.py"])
        self.bad("is absolute", paths=[str(self.root / "tests/test_a.py")])
        self.bad("leaves the project folder", paths=["../x.py"])
        self.bad("leaves the project folder", paths=["link.py"])
        self.bad("is not a path", paths=[3])
        self.bad("is not a path", paths=["a" + chr(0) + "b"])
        self.bad("read as an option", paths=["--co"])
        self.assertTrue(runners.problems(None, self.root))
        self.assertTrue(runners.problems({}, self.root))

    def test_a_runner_gives_only_its_own_kinds(self):
        for runner, kind in (("pytest", "browser"), ("pytest", "proof"), ("node-test", "model"), ("playwright", "proof"),
                             ("verus", "example"), ("tlc", "proof"), ("prove", "model")):
            self.bad(f"{runner} cannot give {kind} evidence", runner=runner, kinds=[kind])

    def test_property_needs_generated_input(self):
        for name, text, ok in (("test_a.py", "from hypothesis import given", True), ("test_b.py", "# hypothesis would be nice", False),
                               ("test_c.py", "rng = random.Random(7)", True), ("test_d.py", "rng = random.Random()", False),
                               ("test_e.py", "# random.Random(7)", False), ("a.test.ts", "import fc from 'fast-check'", True)):
            runner = "node-test" if name.endswith(".ts") else "pytest"
            for kind in ("property", "stateful"):
                found = runners.problems(self.check(runner, self.put(name, text), kinds=(kind,)), self.root)
                self.assertEqual(not found, ok, (text, found))
        self.put("Cargo.toml")
        self.assertEqual(runners.problems(self.check("cargo-test", self.put("tests/p.rs", "use proptest::prelude::*;"), kinds=("property",)), self.root), [])

    def test_paths_must_fit_the_runner(self):
        for runner, kind, rel, words in (("cargo-test", "example", "tests/a.rs", "Cargo.toml"), ("verus", "proof", "a.txt", ".rs file"),
                                         ("tlc", "model", "M.tla", "M.cfg"), ("prove", "proof", "src/a.py", "PLAN.json")):
            found = runners.problems(self.check(runner, self.put(rel), kinds=(kind,)), self.root)
            self.assertTrue(any(words in f for f in found), found)


class CommandTests(RunnerCase):
    def test_python_comes_from_the_project(self):
        check = self.check("pytest", self.put("test_a.py"))
        self.assertEqual(runners.command(check, self.root), ["python3", "-m", "pytest", "-o", "addopts=", "-p", "no:cacheprovider", "test_a.py"])
        (self.root / ".venv").mkdir()
        self.assertEqual(runners.command(check, self.root)[0], ".venv/bin/python")
        self.fails(runners.run(check, self.root), "cannot run .venv/bin/python")

    def test_cargo_runs_the_named_test_files_or_everything(self):
        self.put("Cargo.toml"), self.put("sub/Cargo.toml")
        a, b, lib, sub = self.put("tests/a.rs"), self.put("tests/b.rs"), self.put("src/lib.rs"), self.put("sub/tests/c.rs")
        command = lambda *p: runners.command(self.check("cargo-test", *p), self.root)  # noqa: E731
        self.assertEqual(command(a, b), ["cargo", "test", "--no-fail-fast", "--test", "a", "--test", "b"])
        self.assertEqual(command(a, lib), ["cargo", "test", "--no-fail-fast"])
        self.assertEqual(command(sub), ["cargo", "test", "--no-fail-fast", "--manifest-path", "sub/Cargo.toml", "--test", "c"])
        with self.assertRaises(ValueError):
            command(a, sub)

    def test_paths_are_escaped_where_the_tool_reads_a_pattern(self):
        rel = self.put("e2e/[id] (x).spec.ts")
        self.assertEqual(runners.command(self.check("playwright", rel), self.root)[-1], r"e2e/\[id\] \(x\).spec.ts")
        self.assertEqual(runners.command(self.check("node-test", rel), self.root)[-1], "e2e/[[]id] (x).spec.ts")


class UnittestRunnerTests(RunnerCase):
    def write_tests(self, body, rel="tests/test_a.py"):
        return self.put(rel, "import unittest\nclass T(unittest.TestCase):\n" + body)

    def test_pass(self):
        res = self.go("unittest", self.write_tests("    def test_R1_ok(self): pass\n    def test_b(self):\n        with self.subTest('x'): pass\n"))
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["counts"], {"passed": 2, "failed": 0, "skipped": 0})
        self.assertIn({"id": "test_a.T.test_R1_ok", "outcome": "passed", "requirements": ["R1"]}, res["tests"])

    def test_fail_error_subtest_and_unexpected_success(self):
        res = self.go("unittest", self.write_tests("    def test_a(self): self.fail()\n    def test_b(self): raise OSError\n    def test_ok(self): pass\n"
                                             "    def test_c(self):\n        with self.subTest('x'): self.fail()\n"
                                             "    @unittest.expectedFailure\n    def test_d(self): pass\n"))
        self.fails(res, "4 failed")
        self.assertEqual(res["counts"]["passed"], 1)

    def test_skip_and_expected_failure_are_not_a_pass(self):
        self.fails(self.go("unittest", self.write_tests("    def test_a(self): pass\n    @unittest.skip('x')\n    def test_b(self): pass\n"
                                                  "    @unittest.expectedFailure\n    def test_c(self): self.fail()\n")), "2 skipped")
        self.fails(self.go("unittest", self.put("tests/test_m.py", "import unittest\nraise unittest.SkipTest('x')\n")), "1 skipped")

    def test_empty(self):
        self.fails(self.go("unittest", self.put("tests/test_a.py", "x = 1\n")), "no tests ran")
        self.fails(self.go("unittest", "tests", self.put("tests/none.txt")), "failed")          # a file that is not Python

    def test_hang_is_stopped_with_its_children(self):
        started, mark = time.monotonic(), self.root / "alive"
        child = f"import time, pathlib\nfor _ in range(100): time.sleep(.2); pathlib.Path({str(mark)!r}).write_text(str(time.time()))"
        res = self.go("unittest", self.write_tests(f"    def test_a(self):\n        import subprocess, sys\n        subprocess.run([sys.executable, '-c', {child!r}])\n"), timeout=2)
        self.fails(res, "longer than 2 seconds")
        self.assertLess(time.monotonic() - started, 15)
        self.assertTrue(mark.exists())               # the child did start
        last = mark.read_text()
        time.sleep(.8)
        self.assertEqual(mark.read_text(), last)

    def test_unloadable_or_silent_runs_fail(self):
        self.fails(self.go("unittest", self.put("tests/test_a.py", "x = (\n")), "1 failed")
        self.fails(self.go("unittest", self.put("tests/test_b.py", "import sys\nsys.exit(0)\n")), "1 failed")
        self.fails(self.go("unittest", self.write_tests("    def test_a(self):\n        import os\n        os._exit(0)\n")), "no result this plugin can read")

    def test_same_file_name_twice_is_never_silently_dropped(self):
        a, b = self.write_tests("    def test_a(self): pass\n", "a/test_x.py"), self.write_tests("    def test_b(self): self.fail()\n", "b/test_x.py")
        self.fails(self.go("unittest", a, b), "1 failed")

    def test_strange_paths_and_packages(self):
        self.put("tests é \n x/helper.py", "V = 1\n")
        odd = self.put("tests é \n x/test_ü.py", "import unittest\nfrom helper import V\nclass T(unittest.TestCase):\n    def test_R1(self): self.assertEqual(V, 1)\n")
        self.put("pkg/__init__.py"), self.put("pkg/h.py", "V = 1\n")
        inside = self.put("pkg/test_p.py", "import unittest\nfrom .h import V\nclass T(unittest.TestCase):\n    def test_R2(self): pass\n")
        res = self.go("unittest", odd, inside)
        self.assertTrue(res["ok"], res)
        self.assertEqual(sorted(r for t in res["tests"] for r in t["requirements"]), ["R1", "R2"])


class NodeRunnerTests(RunnerCase):
    HEAD = "import test, { describe, it } from 'node:test';\nimport assert from 'node:assert';\n"

    def write_tests(self, body, rel="a.test.mjs"):
        return self.put(rel, self.HEAD + body)

    def test_pass_with_strange_names(self):
        rel = self.write_tests("test('R1 \"x\" <é>\\nline', () => { console.log('ℹ pass 99') });\ndescribe('R2 suite', () => { it('works', () => {}) });\n",
                         "a é/[id] \n b.test.mjs")
        res = self.go("node-test", rel)
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.outcomes(res), {'R1 "x" <é>\nline': "passed", "R2 suite > works": "passed"})
        self.assertEqual([t["requirements"] for t in res["tests"]], [["R1"], ["R2"]])

    def test_fail_skip_and_todo(self):
        self.fails(self.go("node-test", self.write_tests("test('a', () => assert.equal(1, 2));\ntest('b', () => {});\n")), "1 failed")
        self.fails(self.go("node-test", self.write_tests("test('a', () => {});\ntest.skip('b', () => {});\ntest.todo('c');\n")), "2 skipped")
        self.fails(self.go("node-test", self.write_tests("describe.skip('s', () => { it('b', () => {}) });\n")), "1 skipped")

    def test_a_file_without_tests_is_not_a_passed_test(self):
        self.fails(self.go("node-test", self.put("empty.test.mjs", "export {};\n")), "no tests ran")
        self.assertEqual(self.go("node-test", "empty.test.mjs", self.write_tests("test('a', () => {});\n"))["counts"]["passed"], 1)

    def test_crash_and_hang(self):
        self.fails(self.go("node-test", self.put("a.test.mjs", "throw new Error('x')\n")), "1 failed")
        self.fails(self.go("node-test", self.write_tests("test('a', () => { while (true); });\n"), timeout=2), "longer than 2 seconds")


class RecordedRunnerTests(RunnerCase):
    def test_pytest(self):
        rel = self.put("test_a.py")
        with mock.patch.dict("os.environ", {"PYTEST_ADDOPTS": "-k nothing"}):
            res = self.recorded("pytest", rel, code=1, report=PYTEST_XML)
        self.assertNotIn("PYTEST_ADDOPTS", self.env)
        self.assertEqual(res["counts"], {"passed": 3, "failed": 2, "skipped": 2})
        self.assertEqual(self.outcomes(res)["test_a::test_R6_teardown"], "failed")
        self.assertTrue(self.recorded("pytest", rel, report=PYTEST_OK)["ok"])
        self.fails(self.recorded("pytest", rel, code=5, report=PYTEST_NONE), "no tests ran")
        self.fails(self.recorded("pytest", rel, code=1, report=PYTEST_OK), "exited 1 without naming a failed test")
        self.fails(self.recorded("pytest", rel, report="<testsuites><testc"), "no result this plugin can read")
        self.fails(self.recorded("pytest", rel, code=1, err="No module named pytest"), "no result this plugin can read")
        self.fails(self.recorded("pytest", rel, code=124, err="\nTIMEOUT after 60s"), "longer than 60 seconds")

    def test_cargo(self):
        self.put("Cargo.toml")
        rel = self.put("tests/pricing.rs")
        res = self.recorded("cargo-test", rel, code=101, out=CARGO)
        self.assertEqual(res["counts"], {"passed": 2, "failed": 1, "skipped": 2})
        self.assertEqual(self.outcomes(res)["test_R4_panics"], "passed")
        self.fails(res, "1 failed", "2 skipped")
        self.assertEqual(self.recorded("cargo-test", rel, out=CARGO_OK)["counts"]["passed"], 2)
        self.fails(self.recorded("cargo-test", rel, out=CARGO_NONE), "no tests ran")
        self.fails(self.recorded("cargo-test", rel, code=101, err="error[E0432]: unresolved import"), "no result this plugin can read")
        self.fails(self.recorded("cargo-test", rel, out="test test_R9 ... ok\n" + CARGO_OK), "disagree")

    def playwright(self, **change):
        return "server ready {\n{ not json\n" + json.dumps({**PLAYWRIGHT, **change}, indent=2)

    def test_playwright(self):
        rel = self.put("tests/a.spec.js")
        res = self.recorded("playwright", rel, code=1, out=self.playwright(), kinds=("browser",))
        self.assertEqual(self.outcomes(res), {"tests/a.spec.js > @R1 free “é”": "passed", "tests/a.spec.js > R4 expected fail": "skipped",
                                              "tests/a.spec.js > group > R2 bad": "failed", "tests/a.spec.js > group > R3": "skipped"})
        self.assertEqual(res["tests"][2]["requirements"], ["R2", "R7"])            # a tag counts too
        spec = {"title": "R5", "tests": [{"status": "expected", "expectedStatus": "passed", "projectName": "chromium"}]}
        suites = [{"title": "tests/a.spec.js", "specs": [spec]}]
        self.assertTrue(self.recorded("playwright", rel, out=self.playwright(suites=suites), kinds=("browser",))["ok"])
        self.fails(self.recorded("playwright", rel, out=self.playwright(suites=suites, errors=[{"message": "teardown broke"}]), kinds=("browser",)), "teardown broke")
        spec["tests"][0]["status"] = "flaky"
        self.fails(self.recorded("playwright", rel, out=self.playwright(suites=suites), kinds=("browser",)), "1 failed")
        self.fails(self.recorded("playwright", rel, code=1, out=self.playwright(suites=[], errors=[{"message": "No tests found."}]), kinds=("browser",)), "No tests found")
        self.fails(self.recorded("playwright", rel, code=1, out='{"suites": [', kinds=("browser",)), "no result this plugin can read")

    def test_verus(self):
        rel = self.put("a.rs")
        res = self.recorded("verus", rel, out=VERUS_OK, kinds=("proof",))
        self.assertTrue(res["ok"])
        self.assertEqual(res["counts"]["passed"], 2)
        self.fails(self.recorded("verus", rel, code=1, out=VERUS_BAD, kinds=("proof",)), "1 failed")
        self.fails(self.recorded("verus", rel, out="verification results:: 0 verified, 0 errors\n", kinds=("proof",)), "no function was verified")
        self.fails(self.recorded("verus", rel, kinds=("proof",)), "no result this plugin can read")
        self.put("Cargo.toml")
        out, err = VERUS_CARGO
        self.assertEqual(self.recorded("verus", rel, out=out % 14, err=err, kinds=("proof",))["counts"]["passed"], 14)
        self.fails(self.recorded("verus", rel, out=out % 0, err=err, kinds=("proof",)), "no function was verified")      # only the library verified itself

    def test_tlc(self):
        model = self.put("m/M.tla")
        self.put("m/M.cfg"), self.put(".tools/tla2tools.jar")
        res = self.recorded("tlc", model, out=TLC_OK, kinds=("model",))
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["counts"]["passed"], 49)
        self.assertEqual(res["command"][2:4], [".tools/tla2tools.jar", "tlc2.TLC"])
        self.fails(self.recorded("tlc", model, code=12, out=TLC_BAD, kinds=("model",)), "1 failed")
        self.fails(self.recorded("tlc", model, code=150, out=TLC_PARSE, kinds=("model",)), "no result this plugin can read")
        self.fails(self.recorded("tlc", model, out=TLC_OK.replace("49 distinct", "0 distinct"), kinds=("model",)), "no states were checked")
        (self.root / ".tools/tla2tools.jar").unlink()
        self.fails(self.recorded("tlc", model, out=TLC_OK, kinds=("model",)), "tla2tools.jar was not found")

    def test_prove_reads_only_what_this_run_wrote(self):
        plan = self.put("verification/demo/PLAN.json", "{}")
        old = self.root / self.put("verification/demo/evidence/proof.python.json", json.dumps({"functions": [{"file": "a.py", "name": "f", "status": "proved"}]}))
        self.fails(self.recorded("prove", plan, code=2, kinds=("proof",)), "no function was proved")
        self.assertFalse(old.exists())

        def fake(cmd, cwd, env, timeout):
            old.write_text(json.dumps({"functions": [{"file": "a.py", "name": n, "status": s} for n, s in self.states.items()]}))
            return self.code, "", ""
        with mock.patch.object(runners, "run_bounded", fake):
            self.states, self.code = {"f": "proved", "g": "confirmed", "h": "no_contract"}, 0
            self.assertEqual(self.go("prove", plan, kinds=("proof",))["counts"], {"passed": 2, "failed": 0, "skipped": 0})
            self.states, self.code = {"f": "proved", "g": "unknown"}, 0
            self.fails(self.go("prove", plan, kinds=("proof",)), "1 failed")
            self.states, self.code = {"f": "proved"}, 1                            # a surviving mutant or a wrong example
            self.fails(self.go("prove", plan, kinds=("proof",)), "exited 1")


class RecogniseTests(unittest.TestCase):
    def test_known_tools(self):
        prove = "  src/a.py::f: proved\n  src/a.py::g: no_contract\n"
        for command, out, code, expected in (
                (["pytest", "-q"], "1 passed in 0.00s\n", 0, ("pytest", 1, 0, 0)),
                (["uv", "run", "pytest"], PYTEST_OUT, 1, ("pytest", 4, 2, 2)),
                (["env", "A=b", ".venv/bin/python", "-X", "dev", "-m", "pytest"], "=== 2 passed, 1 warning in 63.21s (0:01:03) ===\n", 0, ("pytest", 2, 0, 0)),
                (["python3", "-m", "unittest"], "Ran 3 tests in 0.1s\n\nFAILED (failures=1, skipped=1)\n", 1, ("unittest", 1, 1, 1)),
                (["cargo", "+nightly", "test"], CARGO_OK + CARGO_NONE, 0, ("cargo-test", 2, 0, 0)),
                (["npx", "playwright", "test"], PLAYWRIGHT_LIST, 1, ("playwright", 4, 2, 1)),
                (["npx", "playwright", "test"], json.dumps(PLAYWRIGHT), 1, ("playwright", 1, 1, 2)),
                (["cargo", "verus", "verify"], VERUS_CARGO[0] % 14 + VERUS_CARGO[1], 0, ("verus", 14, 0, 0)),
                (["/x/verus", "a.rs"], VERUS_BAD, 1, ("verus", 1, 1, 0)),
                (["java", "-XX:+UseParallelGC", "-cp", "tla2tools.jar", "tlc2.TLC", "M"], TLC_OK, 0, ("tlc", 49, 0, 0)),
                (["java", "-jar", "x/tla2tools.jar", "M.tla"], TLC_BAD, 12, ("tlc", 0, 1, 0)),
                (["python3", str(runners.HERE / "prove.py"), "--root", "."], prove, 0, ("prove", 1, 0, 0))):
            got = runners.recognise(command, out, code)
            self.assertEqual((got["tool"], got["passed"], got["failed"], got["skipped"]), expected, command)
            self.assertEqual(got["problem"], "", command)

    def test_real_node_output(self):
        with tempfile.TemporaryDirectory() as td:
            (pathlib.Path(td) / "a.test.mjs").write_text(NodeRunnerTests.HEAD + "test('a', () => { console.log('ℹ pass 99') });\ntest.skip('b', () => {});\n")
            (pathlib.Path(td) / "empty.test.mjs").write_text("export {};\n")
            for reporter in ("spec", "tap", "junit"):
                for name, counts in (("a", (1, 0, 1)), ("empty", (0, 0, 0))):
                    command = ["node", "--test", f"--test-reporter={reporter}", f"{name}.test.mjs"]
                    env = {k: v for k, v in os.environ.items() if k != "NODE_TEST_CONTEXT"}
                    out = subprocess.run(command, cwd=td, env=env, capture_output=True, text=True).stdout
                    got = runners.recognise(command, out, 0)
                    self.assertEqual((got["passed"], got["failed"], got["skipped"]), counts, (reporter, name, out))
                    self.assertEqual(got["problem"], "" if name == "a" else "no tests ran")

    def test_nothing_else_is_recognised(self):
        everything = VERUS_OK + TLC_OK + CARGO_OK + "5 passed in 0.1s\nRan 5 tests in 0.1s\n\nOK\n" + PLAYWRIGHT_LIST
        for command in (["true"], ["echo", "x"], ["cat", "log"], ["grep", "-q", "x"], ["sh", "-c", "cargo verus verify"], ["bash", "run-tlc.sh"],
                        ["env", "sh", "-c", "pytest"], ["env", "-S", "pytest"], ["python3", "-c", "print()"], ["python3", "tests/test_a.py"], ["python3", "prove.py"],
                        ["node", "fake.js", "--test"], ["node", "-e", "x", "--test"], ["java", "-jar", "fake.jar", "tlc2.TLC"], ["java", "Fake", "tlc2.TLC"],
                        ["npm", "test"], ["cargo", "run"], ["cargo"], ["npx"], ["env"], [], "cargo verus verify", None, [1]):
            got = runners.recognise(command, everything, 0)
            self.assertIsNone(got["tool"], command)
            self.assertEqual((got["passed"], bool(got["problem"])), (0, True), command)

    def test_a_known_tool_that_says_nothing_readable(self):
        for command in (["pytest"], ["python3", "-m", "unittest"], ["node", "--test"], ["cargo", "test"], ["cargo", "verus", "verify"], ["tlc", "M"],
                        ["playwright", "test"]):
            for out in ("", chr(0) + "é garbage {"):
                self.assertIn("printed no result", runners.recognise(command, out, 1)["problem"], (command, out))

    def test_listing_tests_is_not_running_them(self):
        self.assertEqual(runners.recognise(["pytest", "--co"], "1 test collected in 0.00s\n", 0)["problem"], "no tests ran")

    def test_a_total_printed_by_a_test_is_not_the_total(self):
        self.assertEqual(runners.recognise(["playwright", "test"], "  3 passed (1s)\n  3 skipped\n", 0)["problem"], "every test was skipped")


if __name__ == "__main__":
    unittest.main()
