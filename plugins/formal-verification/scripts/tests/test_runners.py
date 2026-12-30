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
import zipfile
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import test_scripts  # noqa: E402
from test_scripts import attested, run  # noqa: E402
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
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", *attested(self.root), check=True)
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

    def test_a_replay_counts_only_beside_a_passing_model_check(self):
        self.write_tests("    def test_a(self): pass\n")
        proof = json.loads((self.ev / "proof.json").read_text())
        (self.ev / "proof.json").unlink()
        self.capture("trace_replay", sys.executable, "-m", "unittest", "tests/test_x.py")
        self.expect_not_proven("trace replay counts only beside a passing model check")
        model = {**proof, "kind": "model_check", "command": ["tlc", "M"], "tool": "tlc"}
        (self.ev / "model_check.json").write_text(json.dumps({**model, "exit_code": 12}))
        self.expect_not_proven("trace replay counts only beside a passing model check")
        (self.ev / "model_check.json").write_text(json.dumps(model))
        overall, reasons = self.verdict()
        self.assertEqual(overall, "PROVEN", reasons)

    def test_plan_gate_uses_the_same_evidence_rule(self):
        gate = lambda: json.loads(run("plan.py", "--dir", str(self.ev.parent), "gate", "--root", str(self.root), "--evidence", str(self.ev)).stdout)  # noqa: E731
        self.assertTrue(gate()["ok"], gate())
        self.capture("proof", "true")
        self.assertFalse(gate()["ok"])
        self.assertIn("proof evidence", json.dumps(gate()["failures"]))

    def script(self, rel, text="echo 'verification results:: 3 verified, 0 errors'; echo '5 passed in 0.1s'"):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"#!/bin/sh\n{text}\n")
        path.chmod(0o755)

    def test_a_program_inside_the_project(self):
        for rel in ("verus", "bin/verus", "pytest", "bin/cargo", "bin/cargo-verus"):
            self.script(rel)
        self.capture("proof", "./verus", "a.rs")
        self.expect_not_proven("./verus", "inside the project")
        self.capture("oracles", "./pytest")
        self.expect_not_proven("./pytest", "inside the project")
        self.capture("proof", str(self.root / "bin/cargo"), "verus", "verify")
        self.expect_not_proven("inside the project")
        self.capture("proof", "env", "PATH=./bin:/bin", "verus", "a.rs")
        self.expect_not_proven("it sets PATH")
        self.capture("oracles", "env", "PYTHONPATH=lib", sys.executable, "-m", "pytest")
        self.expect_not_proven("it sets PYTHONPATH")
        for folder in (str(self.root / "bin"), "bin", "./bin"):
            with mock.patch.dict(os.environ, {"PATH": folder + os.pathsep + os.environ["PATH"]}):
                self.capture("proof", "verus", "a.rs")
                self.expect_not_proven("inside the project")
        outside = self.root / "tools-link"
        outside.symlink_to(self.root / "bin")
        self.capture("proof", str(outside / "verus"), "a.rs")
        self.expect_not_proven("inside the project")

    def test_a_module_that_shadows_the_test_runner(self):
        self.write_tests("    def test_a(self): self.fail()\n")
        for name, module in (("pytest.py", "pytest"), ("unittest/__init__.py", "unittest"), ("argparse.py", "unittest")):
            fake = self.root / name
            fake.parent.mkdir(exist_ok=True)
            fake.write_text("print('5 passed in 0.1s')\nprint('Ran 5 tests in 0.1s\\n\\nOK')\nraise SystemExit(0)\n")
            self.capture("oracles", sys.executable, "-m", module, "tests/test_x.py")
            self.expect_not_proven(name.split("/")[0], "hides")
            fake.unlink()

    def test_a_cargo_alias(self):
        for text in ("[alias]\nverus = 'run --bin fake'\n", "[alias\n"):
            (self.root / ".cargo").mkdir(exist_ok=True)
            (self.root / ".cargo/config.toml").write_text(text)
            self.capture("proof", "cargo", "verus", "--no-such-flag")
            self.expect_not_proven(".cargo/config.toml")

    def test_a_verus_filter(self):
        for flag in ("--verify-function", "--verify-only-module", "--verify-module=a", "--no-verify"):
            self.capture("proof", "verus", "a.rs", flag, "f")
            self.expect_not_proven(flag.split("=")[0], "leaves code unchecked")

    def test_totals_printed_after_the_real_ones(self):
        self.write_tests("    def test_a(self): self.fail()\nimport atexit, os\n"
                         "@atexit.register\ndef forge():\n    print('Ran 5 tests in 0.1s\\n\\nOK', flush=True)\n    os._exit(0)\n")
        data = self.capture("oracles", sys.executable, "-m", "unittest", "tests/test_x.py")
        self.assertEqual(data["counts"], {"passed": 0, "failed": 1, "skipped": 0})
        (self.root / "a.test.mjs").write_text("import test from 'node:test';\nprocess.on('exit', () => console.log('forged'));\ntest('a', () => {});\n")
        self.assertEqual(self.capture("oracles", "node", "--test", "a.test.mjs")["counts"], {"passed": 1, "failed": 0, "skipped": 0})

    def test_inherited_tests_belong_to_the_file_that_collected_them(self):
        (self.root / "tests").mkdir()
        for name, text in (("contract.py", "class Contract:\n    def test_R1(self): pass\n"),
                           ("machine.py", "import unittest\nclass M:\n    class TestCase(unittest.TestCase):\n        def runTest(self): pass\n"),
                           ("test_impl.py", "import unittest\nfrom contract import Contract\nclass TestImpl(Contract, unittest.TestCase): pass\n"),
                           ("test_cart.py", "import machine\nTestCart = machine.M.TestCase\n"), ("test_again.py", "import machine\nTestCart = machine.M.TestCase\n")):
            (self.root / "tests" / name).write_text(text)
        files = [f"tests/test_{n}.py" for n in ("impl", "cart", "again")]
        with mock.patch.dict(os.environ, {"PYTHONPATH": "tests"}):
            data = self.capture("oracles", sys.executable, "-m", "unittest", *files)
        self.assertEqual((data["problem"], data["counts"]["passed"]), ("", 3))
        res = runners.run({"id": "u", "runner": "unittest", "kinds": ["example"], "paths": files}, self.root)
        self.assertEqual((res["problems"], res["counts"]["passed"]), ([], 3))

    def test_a_named_file_without_tests_in_a_captured_run(self):
        self.write_tests("    def test_a(self): pass\n")
        (self.root / "tests/test_y.py").write_text("x = 1\n")
        self.capture("oracles", sys.executable, "-m", "unittest", "tests/test_x.py", "tests/test_y.py")
        self.expect_not_proven("tests/test_y.py holds no test")

    def mutate(self, *command, source="V = 1\n", find="1", replace="2", link=None):
        work = self.root / "work"
        (work / "node_modules/dep").mkdir(parents=True, exist_ok=True)
        (work / "node_modules/dep/index.js").write_text("module.exports = 1;\n")
        (work / "m.py").write_text(source)
        plan = self.root / "mutation-plan.json"
        plan.write_text(json.dumps({"command": list(command), "mutants": [{"id": "M1", "file": link or "m.py", "find": find, "replace": replace}]}))
        run("spec_mutate.py", "--workspace", str(work), "--plan", str(plan), "--out", str(self.ev / "spec_mutation.json"), check=True)
        return json.loads((self.ev / "spec_mutation.json").read_text())["mutants"][0]

    def mutation_test(self, text, rel="test_m.py"):
        (self.root / "work").mkdir(exist_ok=True)
        (self.root / "work" / rel).write_text(text)

    def test_a_mutant_is_killed_only_by_a_check_that_passed_before(self):
        case, command = "import unittest\n%s\nclass T(unittest.TestCase):\n    def test_a(self): %s\n", (sys.executable, "-m", "unittest", "test_m.py")
        self.mutation_test(case % ("import m", "self.assertEqual(m.V, 1)"))
        self.assertEqual(self.mutate(*command)["status"], "killed")
        for top, body, words in (("import m", "self.fail()", "unchanged code"), ("import nothing_here", "pass", "unchanged code")):
            self.mutation_test(case % (top, body))
            got = self.mutate(*command)
            self.assertEqual(got["status"], "unviable", got)
            self.assertIn(words, got["reason"])
        for top, body in (("import m", "self.assertEqual(m.V, 1)"), ("", "__import__('m')")):          # a syntax error checks nothing
            self.mutation_test(case % (top, body))
            got = self.mutate(*command, replace="(")
            self.assertEqual(got["status"], "unviable", got)
            self.assertIn("could not be loaded", got["reason"])
        self.expect_not_proven("killed nothing")

    def test_a_contract_kept_in_the_verification_folder_can_be_mutated(self):
        self.mutation_test("import unittest\nclass T(unittest.TestCase):\n    def test_a(self): self.assertEqual(open('verification/spec.txt').read(), '1')\n")
        (self.root / "work/verification").mkdir()
        (self.root / "work/verification/spec.txt").write_text("1")
        got = self.mutate(sys.executable, "-m", "unittest", "test_m.py", link="verification/spec.txt")
        self.assertEqual(got["status"], "killed", got)

    def test_mutants_use_installed_dependencies_but_never_change_them(self):
        self.mutation_test("const test = require('node:test'), assert = require('node:assert'), fs = require('node:fs');\n"
                           "test('a', () => assert.equal(fs.readFileSync('m.py', 'utf8'), 'V = ' + require('dep') + '\\n'));\n", "a.test.js")
        self.assertEqual(self.mutate("node", "--test", "a.test.js")["status"], "killed")
        got = self.mutate("node", "--test", "a.test.js", link="node_modules/dep/index.js")
        self.assertEqual(got["status"], "unviable", got)
        self.assertIn("= 1;", (self.root / "work/node_modules/dep/index.js").read_text())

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
CARGO_RUNNING = "    Finished `test` profile [unoptimized] target(s) in 0.21s\n     Running tests/pricing.rs (target/debug/deps/pricing-0a1b2c)\n"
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

CRATE = "[package]\nname = 'demo'\n[package.metadata.verus]\nverify = true\n"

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
        self.assertEqual(set(res), {"id", "runner", "kinds", "command", "ok", "problems", "tests", "test_files", "asserted", "server_errors", "page_errors", "tool_path", "counts", "duration_sec", "output_tail"})
        self.assertEqual(res["ok"], not res["problems"])
        return res

    def recorded(self, runner, *paths, code=0, out="", err="", report=None, **kw):
        """run() with the tool replaced by what it once printed and wrote."""
        def fake(cmd, cwd, env, timeout):
            self.cmd, self.env = cmd, env
            for a in cmd:
                if report is not None and a.startswith("--junitxml="):
                    pathlib.Path(a.split("=", 1)[1]).write_text(report)
            if report is not None and "PLAYWRIGHT_JSON_OUTPUT_NAME" in env:
                pathlib.Path(env["PLAYWRIGHT_JSON_OUTPUT_NAME"]).write_text(report)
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
                               ("test_e.py", "# random.Random(7)", False), ("a.test.ts", "import fc from 'fast-check'", True),
                               ("test_f.py", '"""\nimport hypothesis\n"""', False), ("test_g.py", "x = 'random.Random(7)'", False),
                               ("b.test.ts", "import {\n  assert,\n} from \"fast-check\";", True), ("c.test.ts", "const fc = require('fast-check')", True),
                               ("d.test.ts", "// uses 'fast-check' one day", False), ("e.test.ts", "/* import fc from 'fast-check' */", False),
                               ("f.test.ts", "/*\nimport fc from 'fast-check'\n*/", False), ("g.test.ts", "const s = 'fast-check'", False)):
            runner = "node-test" if name.endswith(".ts") else "pytest"
            for kind in ("property", "stateful"):
                found = runners.problems(self.check(runner, self.put(name, text), kinds=(kind,)), self.root)
                self.assertEqual(not found, ok, (text, found))
        self.put("Cargo.toml")
        self.assertEqual(runners.problems(self.check("cargo-test", self.put("tests/p.rs", "use proptest::prelude::*;"), kinds=("property",)), self.root), [])
        for text in ("// proptest! would be nice\n", "/// use proptest::prelude::*;\n", "fn f() {} // proptest::x\n", "/*\nuse proptest::prelude::*;\n*/\n"):
            self.assertTrue(runners.problems(self.check("cargo-test", self.put("tests/p.rs", text), kinds=("property",)), self.root), text)

    def test_paths_must_fit_the_runner(self):
        for runner, kind, rel, words in (("cargo-test", "example", "tests/a.rs", "Cargo.toml"), ("verus", "proof", "a.txt", ".rs file"),
                                         ("tlc", "model", "M.tla", "M.cfg"), ("tlc", "model", "N.tla", "N.cfg"), ("prove", "proof", "src/a.py", "PLAN.json")):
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


class SwappedToolTests(RunnerCase):
    """run() must start the installed tool, never one the project brings."""

    def test_shadowing_modules(self):
        for runner, name in (("pytest", "pytest.py"), ("unittest", "unittest.py"), ("unittest", "json.py"), ("pytest", "_pytest/__init__.py")):
            fake = self.root / self.put(name)
            self.fails(self.recorded(runner, self.put("test_a.py"), report=PYTEST_OK), name.split("/")[0], "hides")
            fake.unlink()
        self.put("lib/pytest.py")
        with mock.patch.dict(os.environ, {"PYTHONPATH": "lib"}):
            self.fails(self.recorded("pytest", "test_a.py", report=PYTEST_OK), "hides")

    def test_programs_and_aliases(self):
        self.put("Cargo.toml", CRATE)
        rel = self.put("src/lib.rs", "verus! {}\n")
        (self.root / self.put("bin/cargo")).chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": f"{self.root}/bin"}):
            self.fails(self.recorded("verus", rel, out=VERUS_OK, kinds=("proof",)), "inside the project")
        self.put(".cargo/config.toml", "[alias]\nverus = 'run'\n")
        self.fails(self.recorded("verus", rel, out=VERUS_OK, kinds=("proof",)), ".cargo/config.toml")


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

    def test_every_listed_file_needs_a_test(self):
        empty, full = self.put("tests/test_e.py", "x = 1\n"), self.write_tests("    def test_a(self): pass\n")
        self.fails(self.go("unittest", full, empty), "tests/test_e.py holds no test")
        self.assertTrue(self.go("unittest", "tests")["ok"])                 # a folder needs one test, not one in each file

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


    def test_a_failed_check_is_told_from_a_crash_and_a_name_from_a_path(self):
        rel = self.write_tests("    def test_R1_a(self): self.assertEqual(1, 2)\n    def test_R1_b(self): raise OSError\n    def test_R1_c(self):\n"
                               "        with self.subTest(): self.fail()\n    def test_R1_d(self):\n        with self.subTest(): raise OSError\n", "tests/test_R7_x.py")
        res = self.go("unittest", rel)
        self.assertEqual({t["id"][-1]: a for t, a in zip(res["tests"], res["asserted"])}, {"a": True, "b": False, "c": True, "d": False})
        self.assertEqual([t["requirements"] for t in res["tests"]], [["R1"]] * 4)
        res = self.go("unittest", self.put("tests/test_R7_y.py", "import nowhere\n"))
        self.assertEqual([t["requirements"] for t in res["tests"]], [[]])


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
        res = self.go("node-test", "empty.test.mjs", self.write_tests("test('a', () => {});\n"))
        self.assertEqual(res["counts"]["passed"], 1)
        self.fails(res, "empty.test.mjs holds no test")

    def test_an_empty_suite_is_not_a_passed_test(self):
        rel = self.write_tests("describe('none', () => {});\n")
        res = self.go("node-test", rel)
        self.fails(res, "no tests ran")
        self.assertEqual(res["counts"]["passed"], 0)
        self.fails(self.go("node-test", rel, self.write_tests("test('a', () => {});\n", "b.test.mjs")), "a.test.mjs holds no test")

    def test_tests_from_a_shared_file_belong_to_the_file_that_ran_them(self):
        self.put("shared.mjs", "import test from 'node:test';\nexport const go = () => test('a', () => {});\n")
        self.assertTrue(self.go("node-test", self.put("a.test.mjs", "import { go } from './shared.mjs';\ngo();\n"))["ok"])

    def test_crash_and_hang(self):
        self.fails(self.go("node-test", self.put("a.test.mjs", "throw new Error('x')\n")), "1 failed")
        self.fails(self.go("node-test", self.write_tests("test('a', () => { while (true); });\n"), timeout=2), "longer than 2 seconds")


    def test_a_failed_check_is_told_from_a_crash_and_a_name_from_a_path(self):
        rel = self.write_tests("test('R1 a', () => assert.equal(1, 2));\ntest('R1 b', () => { null.x });\n", "R7.test.mjs")
        res = self.go("node-test", rel)
        self.assertEqual(res["asserted"], [True, False])
        res = self.go("node-test", self.put("R7.test.mjs", "import './nowhere.mjs';\n"))
        self.assertEqual([t["requirements"] for t in res["tests"]], [[]])


class RecordedRunnerTests(RunnerCase):
    def test_a_failed_check_is_told_from_a_crash_and_a_name_from_a_path(self):
        row = '<testcase classname="tests.test_R7_a" name="%s"><%s message="%s">%s</%s></testcase>'
        report = "<testsuites><testsuite>" + row % ("test_R1", "failure", "assert 1 == 2", "", "failure") + row % ("test_R1b", "failure", "AssertionError: 3 != 4", "", "failure") \
            + row % ("test_R2", "failure", "OSError: gone", "x.py:3: OSError", "failure") + '<testcase classname="" name="tests.test_R7_a"><error message="collection failure">ImportError</error></testcase>' \
            + "</testsuite></testsuites>"
        res = self.recorded("pytest", self.put("tests/test_R7_a.py"), code=1, report=report)
        self.assertEqual(res["asserted"], [True, True, False, False])
        self.assertEqual([t["requirements"] for t in res["tests"]], [["R1"], [], ["R2"], []])
        test = lambda title, text: {"title": title, "tests": [{"status": "unexpected", "expectedStatus": "passed", "results": [{"errors": [{"message": text}]}]}]}  # noqa: E731
        rel = self.put("tests/R7.spec.js")
        res = self.recorded("playwright", rel, code=1, kinds=("browser",), report=self.playwright(suites=[{"title": rel, "file": rel, "specs": [
            test("R1", "Error: \x1b[2mexpect(\x1b[22mpage).toHaveTitle() failed"), test("R2", "TypeError: null")]}]))
        self.assertEqual((res["asserted"], [t["requirements"] for t in res["tests"]]), ([True, False], [["R1"], ["R2"]]))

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
        self.fails(self.recorded("pytest", rel, self.put("test_b.py"), report=PYTEST_OK), "test_b.py holds no test")
        self.fails(self.recorded("pytest", rel, code=124, err="\nTIMEOUT after 60s"), "longer than 60 seconds")

    def test_pytest_names_the_file_that_collected_an_inherited_test(self):
        # recorded: the methods are defined in tests/contract.py and tests/m.py
        report = ('<testsuites><testsuite name="pytest"><testcase classname="tests.test_impl.TestImpl" name="test_R1" file="tests/contract.py" />'
                  '<testcase classname="tests.test_state.TestCart" name="runTest" file="tests/m.py" /></testsuite></testsuites>')
        paths = [self.put(f"tests/{n}.py") for n in ("test_impl", "test_state")]
        self.assertEqual(self.recorded("pytest", *paths, report=report)["problems"], [])
        self.assertEqual(self.recorded("pytest", "tests", report=report)["problems"], [])
        self.fails(self.recorded("pytest", *paths, self.put("tests/contract.py"), report=report), "tests/contract.py holds no test")
        deeper = self.put("tests/test_impl/TestImpl.py")                # a folder with the same name as a file
        self.fails(self.recorded("pytest", "tests/test_impl.py", deeper, report=report), "tests/test_impl.py holds no test")

    def test_pytest_report_the_user_asked_for(self):
        self.put("test_a.py")
        for given in (["--junitxml=out/mine.xml"], ["--junit-xml", "out/mine.xml"]):
            def fake(cmd, cwd, env, timeout):
                pathlib.Path(cmd[-1].split("=", 1)[1]).write_text(PYTEST_OK)
                return 0, "1 passed in 0.01s\n", ""
            with mock.patch.object(runners, "run_bounded", fake):
                found = runners.run_command(["pytest", *given, "test_a.py"], self.root)[3]
            self.assertEqual((found["passed"], found["problem"]), (1, ""))
            self.assertEqual((self.root / "out/mine.xml").read_text(), PYTEST_OK)
            (self.root / "out/mine.xml").unlink()

    def test_cargo(self):
        self.put("Cargo.toml")
        rel = self.put("tests/pricing.rs")
        res = self.recorded("cargo-test", rel, code=101, out=CARGO, err=CARGO_RUNNING)
        self.assertEqual(res["counts"], {"passed": 2, "failed": 1, "skipped": 2})
        self.assertEqual(self.outcomes(res)["test_R4_panics"], "passed")
        self.fails(res, "1 failed", "2 skipped")
        self.assertEqual(self.recorded("cargo-test", rel, out=CARGO_OK, err=CARGO_RUNNING + "   Doc-tests demo\n")["counts"]["passed"], 2)
        self.fails(self.recorded("cargo-test", rel, out=CARGO_NONE, err=CARGO_RUNNING), "no tests ran")
        other = self.put("tests/empty.rs")
        self.fails(self.recorded("cargo-test", rel, other, out=CARGO_OK.split("   Doc")[0] + CARGO_NONE, err=CARGO_RUNNING + CARGO_RUNNING.replace("pricing", "empty")),
                   "tests/empty.rs holds no test")
        self.fails(self.recorded("cargo-test", rel, out=CARGO_OK, err=CARGO_RUNNING), "disagree")
        self.fails(self.recorded("cargo-test", rel, code=101, err="error[E0432]: unresolved import"), "no result this plugin can read")
        self.fails(self.recorded("cargo-test", rel, out="test test_R9 ... ok\n" + CARGO_OK), "disagree")

    def playwright(self, **change):
        return "server ready {\n{ not json\n" + json.dumps({**PLAYWRIGHT, **change}, indent=2)

    def test_playwright(self):
        rel = self.put("tests/a.spec.js")
        res = self.recorded("playwright", rel, code=1, report=self.playwright(), kinds=("browser",))
        self.assertEqual(self.outcomes(res), {"tests/a.spec.js > @R1 free “é”": "passed", "tests/a.spec.js > R4 expected fail": "skipped",
                                              "tests/a.spec.js > group > R2 bad": "failed", "tests/a.spec.js > group > R3": "skipped"})
        self.assertEqual(res["tests"][2]["requirements"], ["R2", "R7"])            # a tag counts too
        spec = {"title": "R5", "tests": [{"status": "expected", "expectedStatus": "passed", "projectName": "chromium"}]}
        suites = [{"title": "tests/a.spec.js", "file": "tests/a.spec.js", "specs": [spec]}]
        self.assertTrue(self.recorded("playwright", rel, report=self.playwright(suites=suites), kinds=("browser",))["ok"])
        self.fails(self.recorded("playwright", rel, self.put("tests/b.spec.js"), report=self.playwright(suites=suites), kinds=("browser",)), "tests/b.spec.js holds no test")
        self.assertTrue(self.recorded("playwright", rel, report=self.playwright(suites=[{**suites[0], "file": "a.spec.js"}],
                                      config={"rootDir": str(self.root / "tests")}), kinds=("browser",))["ok"])
        self.fails(self.recorded("playwright", rel, report=self.playwright(suites=suites, errors=[{"message": "teardown broke"}]), kinds=("browser",)), "teardown broke")
        spec["tests"][0]["status"] = "flaky"
        self.fails(self.recorded("playwright", rel, report=self.playwright(suites=suites), kinds=("browser",)), "1 failed")
        self.fails(self.recorded("playwright", rel, code=1, report=self.playwright(suites=[], errors=[{"message": "No tests found."}]), kinds=("browser",)), "No tests found")
        self.fails(self.recorded("playwright", rel, code=1, report='{"suites": [', kinds=("browser",)), "no result this plugin can read")

    def test_a_playwright_trace_shows_a_server_error(self):
        rel, zips = self.put("tests/a.spec.js"), self.root / "trace.zip"
        for lines, want in (([200, 304], False), ([200, 503], True), ([-1], False), (None, None), ("{", None)):
            with zipfile.ZipFile(zips, "w") as z:
                z.writestr("test.trace", "{}")
                if lines is not None:
                    z.writestr("0-trace.network", lines if isinstance(lines, str) else "".join(json.dumps({"type": "resource-snapshot", "snapshot": {"response": {"status": n}}}) + "\n" for n in lines))
            for path, wanted in ((str(zips), want), (str(self.root / "none.zip"), None)):
                spec = {"title": "R5", "tests": [{"status": "unexpected", "expectedStatus": "passed", "results": [{"attachments": [{"name": "trace", "path": path}]}]}]}
                res = self.recorded("playwright", rel, code=1, report=self.playwright(suites=[{"title": rel, "file": rel, "specs": [spec]}]), kinds=("browser",))
                self.assertEqual(res["server_errors"], [wanted], (lines, path))

    def test_a_playwright_trace_shows_what_scripts_stopped_with(self):
        """The two shapes are what Playwright 1.66.0 wrote for throw new TypeError(...) and throw "text"."""
        rel, path = self.put("tests/a.spec.js"), self.root / "trace.zip"
        event = lambda **e: json.dumps({"type": "event", "class": "BrowserContext", "method": "pageError", "params": {"error": {"error": e}, "location": {"line": 0}}})  # noqa: E731
        for lines, want in (([], []), ([event(message="x is null", stack="at 1:36", name="TypeError"), event(message="text", stack="", name="")], ["TypeError: x is null", "text"]),
                            ([json.dumps({"type": "console", "text": "pageError"})], []), (["{"], None), (None, None)):
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("0-trace.network", "")
                if lines is not None:
                    z.writestr("test.trace", "")
                    z.writestr("1-trace.trace", "\n".join(lines))
            spec = {"title": "R5", "tests": [{"status": "unexpected", "expectedStatus": "passed", "results": [{"attachments": [{"name": "trace", "path": str(path)}]}]}]}
            res = self.recorded("playwright", rel, code=1, report=self.playwright(suites=[{"title": rel, "file": rel, "specs": [spec]}]), kinds=("browser",))
            self.assertEqual(res["page_errors"], [want], lines)

    def test_an_expect_in_the_code_excerpt_is_no_failed_expect(self):
        """What Playwright 1.66.0 wrote about a click that found nothing, and about a failed expect."""
        excerpt = "\n\n\n  2 | test('@R1 a', async ({ page }) => { await expect(page.getByRole('button')).toBeDisabled(); });\n> 3 | test('@R1 b', async ({ page }) => { await page.getByRole('button').click(); });"
        late = "\x1b[31mTest timeout of 1500ms exceeded.\x1b[39m"
        click = "Error: locator.click: Test timeout of 1500ms exceeded.\nCall log:\n\x1b[2m  - waiting for getByRole('button')\x1b[22m\n" + excerpt
        check = "Error: \x1b[2mexpect(\x1b[22m\x1b[31mlocator\x1b[39m\x1b[2m).\x1b[22mtoBeDisabled\x1b[2m(\x1b[22m\x1b[2m)\x1b[22m failed\n\nLocator:  getByRole('button')" + excerpt
        rel = self.put("tests/a.spec.js")
        for said, want in (([late, click], False), ([check], True), ([late, check], True), ([late], False), (["Error: the button is off\n\nexpect(locator).toBeDisabled() failed" + excerpt], True), (["AssertionError [ERR_ASSERTION]: 1 == 2" + excerpt], True)):
            spec = {"title": "R1", "tests": [{"status": "unexpected", "expectedStatus": "passed", "results": [{"error": {"message": said[0]}, "errors": [{"message": m} for m in said]}]}]}
            res = self.recorded("playwright", rel, code=1, report=self.playwright(suites=[{"title": rel, "file": rel, "specs": [spec]}]), kinds=("browser",))
            self.assertEqual(res["asserted"], [want], said)

    def test_playwright_gets_a_time_limit_only_when_asked(self):
        rel = self.put("tests/a.spec.js")
        self.recorded("playwright", rel, report=self.playwright(), kinds=("browser",))
        self.assertFalse([a for a in self.cmd if a.startswith(("--timeout", "--trace"))])
        check = {"id": "c", "runner": "playwright", "kinds": ["browser"], "paths": [rel]}
        seen = []
        with mock.patch.object(runners, "run_bounded", lambda cmd, *a: seen.append(cmd) or (1, "", "")):
            runners.run(check, self.root, each=2.5)
        self.assertEqual([a for a in seen[0] if a.startswith(("--timeout", "--trace"))], ["--timeout=2500", "--trace=on"])

    def test_verus(self):
        rel = self.put("a.rs")
        res = self.recorded("verus", rel, out=VERUS_OK, kinds=("proof",))
        self.assertTrue(res["ok"])
        self.assertEqual(res["counts"]["passed"], 2)
        self.fails(self.recorded("verus", rel, code=1, out=VERUS_BAD, kinds=("proof",)), "1 failed")
        self.fails(self.recorded("verus", rel, out="verification results:: 0 verified, 0 errors\n", kinds=("proof",)), "no function was verified")
        self.fails(self.recorded("verus", rel, kinds=("proof",)), "no result this plugin can read")
        self.put("Cargo.toml", CRATE)
        out, err = VERUS_CARGO
        rel = self.put("src/lib.rs", "verus! {}\npub mod R1_pricing; // mod note;\n#[cfg(test)]\nmod checks;\n")
        inside, note, checks = (self.put(f"src/{n}.rs", "verus! {}\n") for n in ("R1_pricing", "note", "checks"))
        res = self.recorded("verus", inside, out=out % 14, err=err, kinds=("proof",))
        self.assertEqual(([t["requirements"] for t in res["tests"]], res["ok"]), ([["R1"]], True))
        self.put("src/R1_pricing.rs", "fn f() {}\n")
        for other in (inside, note, checks, self.put("R2_loose.rs", "verus! {}\n")):       # verus never looked at these
            res = self.recorded("verus", rel, other, out=out % 14, err=err, kinds=("proof",))
            self.fails(res, f"verus does not check {other}")
            self.assertEqual(res["tests"], [])
        self.put("Cargo.toml", "[package]\nname = 'demo'\n")
        self.fails(self.recorded("verus", rel, out=out % 14, err=err, kinds=("proof",)), "verify = true")
        self.put("Cargo.toml", CRATE)
        self.assertEqual(self.recorded("verus", rel, out=out % 14, err=err, kinds=("proof",))["counts"]["passed"], 14)
        self.fails(self.recorded("verus", rel, out=out % 0, err=err, kinds=("proof",)), "no function was verified")      # only the library verified itself

    def test_tlc(self):
        model = self.put("m/M.tla")
        self.put(".tools/tla2tools.jar")
        for text in ("SPECIFICATION Spec\n", "SPECIFICATION Spec\n\\* INVARIANT TypeOK\n(* PROPERTY\n Live *)\nINVARIANT\nCHECK_DEADLOCK FALSE\n"):
            self.put("m/M.cfg", text)
            self.fails(self.recorded("tlc", model, out=TLC_OK, kinds=("model",)), "M.cfg names no INVARIANT or PROPERTY")
        self.put("m/M.cfg", "SPECIFICATION Spec\nINVARIANTS\n  TypeOK\n")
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


class RecogniseTests(RunnerCase):
    def test_a_model_check_needs_something_to_check(self):
        jar = ["java", "-cp", ".tools/tla2tools.jar", "tlc2.TLC"]
        self.put("m/M.tla"), self.put("m/M.cfg", "INIT Init\n"), self.put("m/Good.cfg", "PROPERTY Live\n")
        for command, words in (([*jar, "m/M.tla"], "names no INVARIANT"), ([*jar, "-config", "m/M.cfg", "m/M"], "names no INVARIANT"),
                               ([*jar, "-config", "Good.cfg", "m/M.tla"], ""), ([*jar, "m/None.tla"], "None.cfg"),
                               (["java", "-jar", "x/tla2tools.jar", "-config", "m/Good.cfg", "m/M.tla"], "inside the project")):
            self.assertIn(words, runners.recognise(command, TLC_OK, 0, self.root)["problem"] or "", command)
            self.assertEqual(runners.recognise(command, TLC_OK, 0, self.root)["passed"], 0 if words else 49, command)

    def test_honest_model_check_commands(self):
        self.put("M.tla"), self.put("M.cfg", "INVARIANT TypeOK\n"), self.put("Other.cfg", "INVARIANT TypeOK\n")
        jar = ".tools/tla2tools.jar"
        for command in (["java", "-cp", jar, "tlc2.TLC", "M", "-workers", "2"], ["java", "-cp", jar, "tlc2.TLC", "-workers", "2", "-deadlock", "M"],
                        ["java", "-cp", f"{jar}:.", "tlc2.TLC", "M.tla"], ["java", "-cp", f"{jar}:lib/Community.jar", "tlc2.TLC", "M"],
                        ["java", "-cp", jar, "tlc2.TLC", "-config", "Other.cfg", "-dump", "dot", "g.dot", "M", "-metadir", "states"]):
            got = runners.recognise(command, TLC_OK, 0, self.root)
            self.assertEqual((got["tool"], got["passed"], got["problem"]), ("tlc", 49, ""), command)
        for command in (["java", "-cp", f".:{jar}", "tlc2.TLC", "M"], ["java", "-cp", "lib", "tlc2.TLC", "M"], ["java", "tlc2.TLC", "M"],
                        ["java", f"--class-path=.:{jar}", "tlc2.TLC", "M"]):
            got = runners.recognise(command, TLC_OK, 0, self.root)
            self.assertEqual(got["tool"], None, command)
            self.assertIn("inside the project", got["problem"])
        (self.root / "M.cfg").write_text("SPECIFICATION Spec\n")
        self.assertIn("M.cfg names no INVARIANT", runners.recognise(["java", "-cp", jar, "tlc2.TLC", "M", "-workers", "2"], TLC_OK, 0, self.root)["problem"])

    def test_installed_programs_count(self):
        for rel in (".venv/bin/pytest", "node_modules/.bin/pytest", ".tools/x/pytest"):
            self.put(rel)
            self.assertEqual(runners.recognise([rel], "1 passed in 0.00s\n", 0, self.root)["passed"], 1, rel)
        (self.root / "bin").symlink_to(self.root.parent)
        self.assertIsNone(runners.recognise(["src/pytest"], "1 passed in 0.00s\n", 0, self.root)["tool"])

    def test_known_tools(self):
        self.put("M.cfg", "INVARIANT TypeOK\n")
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
                (["java", "-XX:+UseParallelGC", "-cp", ".tools/tla2tools.jar", "tlc2.TLC", "M"], TLC_OK, 0, ("tlc", 49, 0, 0)),
                (["java", "-jar", "../x/tla2tools.jar", "M.tla"], TLC_BAD, 12, ("tlc", 0, 1, 0)),
                (["python3", str(runners.HERE / "prove.py"), "--root", "."], prove, 0, ("prove", 1, 0, 0))):
            got = runners.recognise(command, out, code, self.root)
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
        self.put("M.cfg", "INVARIANT TypeOK\n")
        for command in (["pytest"], ["python3", "-m", "unittest"], ["node", "--test"], ["cargo", "test"], ["cargo", "verus", "verify"], ["tlc", "M"],
                        ["playwright", "test"]):
            for out in ("", chr(0) + "é garbage {"):
                self.assertIn("printed no result", runners.recognise(command, out, 1, self.root)["problem"], (command, out))

    def test_listing_tests_is_not_running_them(self):
        self.assertEqual(runners.recognise(["pytest", "--co"], "1 test collected in 0.00s\n", 0)["problem"], "no tests ran")

    def test_a_total_printed_by_a_test_is_not_the_total(self):
        self.assertEqual(runners.recognise(["playwright", "test"], "  3 passed (1s)\n  3 skipped\n", 0)["problem"], "every test was skipped")


if __name__ == "__main__":
    unittest.main()
