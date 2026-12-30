#!/usr/bin/env python3
"""Tests for the plan gate's closed loopholes, PLAN.html answers, and the Python and TypeScript prover adapter.

Verifier output is parsed from captured samples, so these run without Nagini, CrossHair or Dafny. The
live run is reference/scripts/polyglot-check.sh.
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
import plan  # noqa: E402
import prove  # noqa: E402
import trust_gate  # noqa: E402
from test_scripts import ScriptTests, attested, git_baseline, minimal_plan, run, sha, write_approvers  # noqa: E402


class LoopholeTests(unittest.TestCase):
    """Each case was PROVEN before this gate existed."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.fixture = ScriptTests("test_proof_pack_computes_verdicts_and_reports")
        self.fixture.root = self.root
        self.ev = self.fixture._write_proof_fixture()
        self.pdir = self.root / "verification/demo"

    def verdict(self, *args) -> tuple[str, str]:
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", *(args or attested(self.root)), check=True)
        data = json.loads((self.pdir / "VERDICT.json").read_text())
        return data["overall"], " | ".join(r for v in data["verdicts"] for r in v["reasons"])

    def change(self, fn, approve=False):
        data = plan.load_plan(self.pdir)
        fn(data)
        plan.save_plan(self.pdir, self.fixture._approve(data) if approve else data)

    def requirements(self, fn):
        rows = json.loads((self.ev / "requirements.json").read_text())
        fn(rows)
        (self.ev / "requirements.json").write_text(json.dumps(rows))

    def expect(self, overall, words, *args):
        got, reasons = self.verdict(*args)
        self.assertEqual(got, overall, reasons)
        self.assertIn(words, reasons)

    def test_baseline_is_proven(self):
        self.assertEqual(self.verdict(), ("PROVEN", self.verdict()[1]))

    def test_unplanned_file_in_no_evidence(self):
        (self.root / "src/extra.rs").write_text("pub fn extra() {}\n")
        self.expect("NOT PROVEN", "src/extra.rs")

    def test_critical_proof_reported_not_applicable(self):
        self.requirements(lambda rows: rows[0].update(status="not_applicable"))
        self.expect("NOT PROVEN", "R1")

    def test_statement_swapped_under_the_same_id(self):
        self.requirements(lambda rows: rows[0].update(statement="Something easier"))
        self.expect("NOT PROVEN", "different statement")

    def test_critical_flag_dropped(self):
        self.requirements(lambda rows: rows[0].update(critical=False))
        self.expect("NOT PROVEN", "critical flag")

    def test_unanswered_objection(self):
        run("plan.py", "--dir", str(self.pdir), "take", "--decision", "DC-1", "--stance", "objects", "--note", "no",
            "--by", "Bo", "--role", "reviewer", check=True)
        self.expect("PARTLY PROVEN", "objection to DC-1 by Bo")

    def test_reviewer_with_findings(self):
        run("plan.py", "--dir", str(self.pdir), "record-review", "--reviewer", "rev-c", "--model-family", "family-c",
            "--verdict", "findings", "--by", "claude", "--role", "agent", check=True)
        self.expect("PARTLY PROVEN", "rev-c")

    def test_review_of_older_content_does_not_count(self):
        self.change(lambda d: [r.update(plan_sha256="0" * 64) for r in d["readiness"]["reviews"]])
        self.expect("PARTLY PROVEN", "claimed by no model family", "--fail-under", "PARTLY")

    def test_approver_not_on_the_list(self):
        self.change(lambda d: d["approvals"][-1].update(by="claude"))
        self.expect("NOT PROVEN", "'claude'")

    def test_moving_source_commit_needs_a_new_approval(self):
        (self.root / "src/extra.rs").write_text("pub fn extra() {}\n")
        head = git_baseline(self.root)
        self.change(lambda d: d.update(source_commit=head))
        self.expect("NOT PROVEN", "state is draft")

    def test_tested_needs_a_captured_run(self):
        (self.ev / "oracles.json").unlink()
        self.expect("NOT PROVEN", "no test run was captured")

    def test_mutation_that_killed_nothing(self):
        (self.ev / "spec_mutation.json").write_text(json.dumps({
            "mutants": [{"id": "M1", "status": "unviable"}],
            "summary": {"total": 1, "killed": 0, "survived": 0, "unviable": 1}}))
        self.expect("NOT PROVEN", "killed nothing")

    def test_identity_comes_from_a_pull_request_review(self):
        head = git_baseline(self.root)
        reviews = self.root / "reviews.json"
        args = ("--pr-reviews", str(reviews), "--pr-head", head, "--pr-author", "bot", "--require-identity")
        reviews.write_text("[]")
        self.expect("NOT PROVEN", "not attested", *args)
        row = {"user": {"login": "ana", "type": "User"}, "state": "APPROVED", "commit_id": head, "submitted_at": "2026-12-29T00:00:00Z"}
        reviews.write_text(json.dumps([row]))
        self.assertEqual(self.verdict(*args)[0], "PROVEN")
        reviews.write_text(json.dumps([row, dict(row, state="CHANGES_REQUESTED", submitted_at="2026-12-30T00:00:00Z")]))
        self.expect("NOT PROVEN", "not attested", *args)

    def test_fail_under_sets_the_exit_code(self):
        base = ("--root", str(self.root), "--name", "demo", "--fail-under", "PROVEN", *attested(self.root))
        self.assertEqual(run("proof_pack.py", *base).returncode, 0)
        self.requirements(lambda rows: rows[0].update(status="tested"))
        self.assertEqual(run("proof_pack.py", *base).returncode, 1)

    def test_failed_worked_example(self):
        (self.ev / "examples.json").write_text(json.dumps({"runtime": [
            {"decision": "DC-1", "symbol": "apply_coupon", "args": [101, 10], "ok": False}], "contract": []}))
        self.expect("NOT PROVEN", "worked example of DC-1")


class ApplyTests(unittest.TestCase):
    """Answers exported from PLAN.html."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pdir = pathlib.Path(self.tmp.name) / "verification/demo"
        data = minimal_plan()
        data["decisions"][0].update(status="open", settled=None)
        self.pdir.mkdir(parents=True)
        plan.save_plan(self.pdir, data)
        self.file = self.pdir / "plan-responses.json"

    def apply(self, actions, digest=None, role="author"):
        self.file.write_text(json.dumps({
            "schema": "plan-responses/v1", "plan": "demo", "by": "Ana", "role": role,
            "plan_sha256": digest or plan.plan_hash(plan.load_plan(self.pdir)), "responses": actions}))
        return run("plan.py", "--dir", str(self.pdir), "apply", "--responses", str(self.file))

    def test_answer_is_applied_and_page_rewritten(self):
        res = self.apply([{"event": "settle", "decision": "DC-1", "option": "b", "why": "Keep it."},
                          {"event": "comment", "anchor": "requirement:R1", "text": "Say cents."}])
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        data = plan.load_plan(self.pdir)
        self.assertEqual(data["decisions"][0]["settled"]["option"], "b")
        self.assertEqual(data["comments"][0]["text"], "Say cents.")
        self.assertIn("Keep it.", (self.pdir / "PLAN.html").read_text())

    def test_stale_or_partly_bad_answers_change_nothing(self):
        before = (self.pdir / "PLAN.json").read_bytes()
        good = {"event": "settle", "decision": "DC-1", "option": "b", "why": "Keep it."}
        self.assertNotEqual(self.apply([good], digest="0" * 64).returncode, 0)
        self.assertNotEqual(self.apply([good, {"event": "settle", "decision": "NOPE", "option": "a", "why": "x"}]).returncode, 0)
        self.assertNotEqual(self.apply([good], role="agent").returncode, 0)
        self.assertEqual((self.pdir / "PLAN.json").read_bytes(), before)

    def test_existing_views_follow_every_event(self):
        run("plan.py", "--dir", str(self.pdir), "render", check=True)
        run("plan.py", "--dir", str(self.pdir), "settle", "--decision", "DC-1", "--option", "b", "--why", "Keep it.",
            "--by", "Ana", "--role", "author", check=True)
        self.assertIn("Keep it.", (self.pdir / "INTENT_ARTIFACT.md").read_text())
        self.assertFalse((self.pdir / "PLAN.html").exists())

    def test_page_cannot_be_broken_out_of(self):
        data = plan.load_plan(self.pdir)
        data["intent"] = "</script><img src=x onerror=alert(1)>"
        page = plan.render_html(data)
        self.assertNotIn("</script><img", page)
        self.assertNotIn("<img src=x", page)
        self.assertNotIn("https://", page)


NAGINI = '''from nagini_contracts.contracts import *
def good(n: int) -> int:
    Ensures(Result() == n + 1)
    return n + 1
def bad(n: int) -> int:
    Ensures(Result() == n)
    return n + 1
def plain(n: int) -> int:
    return n
def loop(n: int) -> int:
    Ensures(Result() == 42)
    while True:
        pass
def ping(n: int) -> int:
    return pong(n)
def pong(n: int) -> int:
    return ping(n)
'''


class PythonAdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name).resolve()
        (self.root / "src").mkdir()

    def prove(self, text, code, out):
        (self.root / "src/m.py").write_text(text)
        with mock.patch.object(prove, "execute", return_value=(code, out)):
            res = prove.prove_python(prove.Tools(self.root, None), self.root, "src/m.py", 1)
        return {f["name"]: f["status"] for f in res["functions"]}, {a["id"] for a in res["assumptions"]}

    def test_failure_is_pinned_to_its_function(self):
        status, assumed = self.prove(NAGINI, 1, "Verification failed\nErrors:\nPostcondition might not hold. (m.py@6.12--6.25)\n")
        self.assertEqual((status["good"], status["bad"], status["plain"]), ("proved", "failed", "no_contract"))
        self.assertLessEqual({"terminates-loop", "terminates-ping", "terminates-pong", "python-types"}, assumed)
        self.assertNotIn("terminates-good", assumed)

    def test_tool_error_or_timeout_proves_nothing(self):
        for code, out in ((1, "Translation failed\nInvalid program"), (124, "timeout after 1s"), (0, "")):
            self.assertNotEqual(self.prove(NAGINI, code, out)[0]["good"], "proved")

    def test_crosshair_exit_zero_is_not_confirmation(self):
        text = 'def f(n: int) -> int:\n    """\n    post: _ == n\n    """\n    return n\n'
        self.assertEqual(self.prove(text, 0, "src/m.py:3: info: Confirmed over all paths.\n")[0]["f"], "confirmed")
        self.assertEqual(self.prove(text, 0, "src/m.py:3: info: Not confirmed.\n")[0]["f"], "unknown")
        self.assertEqual(self.prove(text, 0, "")[0]["f"], "unknown")
        self.assertEqual(self.prove(text, 1, "src/m.py:3: error: false when calling f(0)\n")[0]["f"], "failed")

    def test_local_imports_are_followed(self):
        (self.root / "src/dep.py").write_text("X = 1\n")
        (self.root / "src/m.py").write_text("from dep import X\nimport json\n")
        self.assertEqual(prove.py_local_imports(self.root, "src/m.py"), ["src/dep.py"])

    def test_scratch_copy_carries_imports_from_other_folders(self):
        (self.root / "lib").mkdir()
        (self.root / "unrelated").mkdir()
        (self.root / "lib/dep.py").write_text("X = 1\n")
        (self.root / "src/m.py").write_text("from lib.dep import X\n")
        with prove.scratch_copy(self.root, ["src/m.py"]) as work:
            self.assertTrue((work / "lib/dep.py").exists())
            self.assertFalse((work / "unrelated").exists())
        self.assertFalse(work.exists())

    def test_mutants_never_touch_contracts(self):
        text = NAGINI + "def edge(n: int) -> int:\n    Requires(n > 3)\n    return 0 if n >= 7 else 5\n"
        found = prove._py_mutants(text, {"edge"})
        lines = {m[4] for m in found}
        self.assertEqual(lines, {text[:text.index("return 0 if")].count("\n") + 1})
        self.assertIn(">", {m[2] for m in found})

    def test_runtime_shim(self):
        (self.root / "src/m.py").write_text(NAGINI.replace("n + 1)\n    return", "n + 1)\n    Requires(n > 0)\n    return", 1))
        env = dict(os.environ, PYTHONPATH=f"{HERE.parents[1] / 'runtime'}{os.pathsep}{self.root / 'src'}")
        code = "import m; print(m.good(-1))"
        plain = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
        self.assertEqual(plain.stdout.strip(), "0", plain.stderr)
        checked = subprocess.run([sys.executable, "-c", code], env=dict(env, FV_CONTRACTS="check"), capture_output=True, text=True)
        self.assertIn("ContractError", checked.stderr)


TS = '''//@ ensures \\result >= 0
export function fee(total: number, o: { a: number }): { fee: number } | null {
  // total > 1 is a comment
  const label = "a > b";
  return total >= 5000 ? null : { fee: 500 };
}
export const twice = (n: number): number => {
  return n + n;
};
'''


class TypeScriptAdapterTests(unittest.TestCase):
    def test_body_skips_object_types(self):
        start, end = prove.ts_body(TS, "fee")
        self.assertTrue(TS[start:end].startswith("{\n  // total"))
        self.assertTrue(TS[start:end].endswith("};\n}"))

    def test_mutants_skip_comments_strings_and_types(self):
        found = prove._ts_mutants(TS, {"fee"})
        self.assertEqual({TS.count("\n", 0, m[0]) + 1 for m in found}, {5})
        self.assertEqual({TS[m[0]:m[1]] for m in found}, {">=", "5000", "500"})
        self.assertEqual({TS[m[0]:m[1]] for m in prove._ts_mutants(TS, {"twice"})}, {"+"})

    def test_failures_are_named_and_a_silent_run_is_an_error(self):
        with tempfile.TemporaryDirectory() as td:
            work = pathlib.Path(td)
            (work / "m.ts").write_text(TS)
            (work / "m.dfy").write_text("lemma fee_ensures(total: int)\n  ensures fee(total) >= 0\n{\n}\n")
            tools = prove.Tools(work, None)
            for out, code, status, names in (
                    ("m.dfy(3,0): Error: a postcondition\nDafny program verifier finished with 1 verified, 1 error\n", 1, "failed", ["fee"]),
                    ("Dafny program verifier finished with 2 verified, 0 errors\n", 0, "proved", []),
                    ("Dafny program verifier finished with 1 verified, 0 errors, 1 time out\n", 1, "timeout", []),
                    ("", 0, "error", [])):
                with mock.patch.object(prove, "execute", side_effect=[(0, ""), (code, out)]):
                    res = prove.run_lsc(tools, work, "m.ts", 1)
                self.assertEqual((res["status"], res["names"]), (status, names), out)


class EscapeTests(unittest.TestCase):
    def scan(self, name, text) -> bool:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / name).write_text(text)
            (root / "c.json").write_text(json.dumps({"verified_sources": [{"path": name, "sha256": sha(root / name)}],
                                                    "scan_files": [name], "trusted_roots": ["."]}))
            return run("trust_gate.py", "--root", td, "--config", str(root / "c.json"), "--out", str(root / "t.json")).returncode == 0

    def test_each_language_escape_is_refused(self):
        for name, text in (("a.py", "Assume(False)\n"), ("a.py", "from nagini_contracts.contracts import Assume as A\n"),
                           ("a.py", "@ContractOnly\ndef f(): ...\n"), ("a.py", "Requires(False)\n"), ("a.py", "# crosshair: off\n"),
                           ("a.ts", "//@ assume x > 0\n"), ("a.ts", "  //@ skip\n"), ("a.ts", "//@ extern\n"), ("a.ts", "//@ requires false\n"),
                           ("a.dfy", "assume x > 0;\n"), ("a.dfy", "lemma {:axiom} L()\n"), ("a.dfy", "method {:verify false} M()\n")):
            self.assertFalse(self.scan(name, text), text)

    def test_ordinary_contracts_pass(self):
        self.assertTrue(self.scan("a.py", "Requires(n > 0)\nAssert(n > 0)\n"))
        self.assertTrue(self.scan("a.ts", "//@ requires n > 0\n//@ assert n > 0\n// we assume nothing\n"))


class TimeoutTests(unittest.TestCase):
    def test_limit_stops_grandchildren_that_hold_the_pipes(self):
        from common import run_bounded
        started = time.monotonic()
        code, _, err = run_bounded(["sh", "-c", f"{sys.executable} -c 'while True: pass' && true"], timeout=1)
        self.assertEqual(code, 124)
        self.assertIn("TIMEOUT", err)
        self.assertLess(time.monotonic() - started, 10)

    def test_limit_stops_a_child_that_left_the_process_group(self):
        from common import run_bounded
        with tempfile.TemporaryDirectory() as td:
            mark = pathlib.Path(td) / "pid"
            child = f"import os, subprocess; p = subprocess.Popen(['sleep', '15'], start_new_session=True); open({str(mark)!r}, 'w').write(str(p.pid)); p.wait()"
            started = time.monotonic()
            code, out, err = run_bounded([sys.executable, "-c", f"print('said', flush=True)\n{child}"], timeout=2)
            self.assertLess(time.monotonic() - started, 9)
            self.assertEqual((code, out), (124, "said\n"))
            self.assertIn("TIMEOUT", err)
            time.sleep(.2)
            with self.assertRaises(ProcessLookupError):
                os.kill(int(mark.read_text()), 0)

    def test_verifier_never_sees_the_runtime_stand_in(self):
        with mock.patch.dict(os.environ, {"PYTHONPATH": "/shim"}), \
                mock.patch.object(prove, "execute", return_value=(1, "")) as call:
            prove.run_nagini(prove.Tools(pathlib.Path("/none"), None), pathlib.Path("."), "a.py", 1)
        self.assertNotIn("PYTHONPATH", call.call_args.args[2])


class ExampleTests(unittest.TestCase):
    def setUp(self):
        self.data = minimal_plan()
        self.data["decisions"][0]["binding"] = {"file": "src/m.py", "symbol": "pay", "args": ["subtotal", "percent"], "result": "payable"}

    def test_roles_follow_the_settled_option(self):
        rows = {r["option"]: r for r in prove.worked_examples(self.data)}
        self.assertEqual((rows["a"]["role"], rows["b"]["role"], rows["b"]["expected"]), ("twin", "spot", 90))
        self.assertFalse(rows["b"]["assumed"])

    def test_examples_run_against_the_code(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "src").mkdir()
            for body, ok in (("s * (100 - p) // 100", True), ("s - s * p // 100", False)):
                (root / "src/m.py").write_text(f"def pay(s, p):\n    return {body}\n")
                self.assertEqual([r["ok"] for r in prove.run_examples(root, prove.worked_examples(self.data), 30)], [ok])

    def test_hints_may_only_be_assertions(self):
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / "h.json"
            for bad in ("Assume(False)", "//@ assume false", "Assert(True); Assume(False)", "Assert(True)\n    Assume(False)"):
                p.write_text(json.dumps({"X": [bad]}))
                with self.assertRaises(SystemExit):
                    prove.load_hints(p)
            p.write_text(json.dumps({"X": ["Assert(1 == 1)", "//@ assert 1 === 1"]}))
            self.assertEqual(len(prove.load_hints(p)["X"]), 2)


if __name__ == "__main__":
    unittest.main()
