#!/usr/bin/env python3
"""Tests for the one command that rechecks everything, each on a small real project in a real git repository."""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import approve  # noqa: E402
import plan as core  # noqa: E402
import test_plan_build  # noqa: E402
import verify  # noqa: E402

RIGHT = "def shipping_fee(total):\n    return 0 if total >= 5000 else 500\n"
WRONG = RIGHT.replace(">=", ">")
STRONG = '''import unittest
from shipping import shipping_fee

class Fee(unittest.TestCase):
    def test_R1_free_from_50(self):
        for total, fee in ((0, 500), (4999, 500), (5000, 0), (5001, 0)):
            self.assertEqual(shipping_fee(total), fee)
'''
WEAK = '''import unittest
from shipping import shipping_fee

class Fee(unittest.TestCase):
    def test_R1_runs(self):
        shipping_fee(0); shipping_fee(5000)
'''
UNIT = {"id": "unit", "runner": "unittest", "kinds": ["example"], "paths": ["tests/test_shipping.py"]}


def requirement(**changes):
    return test_plan_build.requirement(**{"files": ["src/shipping.py"], **changes})


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = pathlib.Path(tmp.name).resolve()
        self.home, self.root = self.top / "home", self.top / "a repo é"
        self.home.mkdir()
        self.root.mkdir()
        env = {"HOME": str(self.home), "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "Ana", "GIT_AUTHOR_EMAIL": "a@example.test",
               "GIT_COMMITTER_NAME": "Ana", "GIT_COMMITTER_EMAIL": "a@example.test"}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("GIT_CONFIG_GLOBAL", None)
        self.pdir = self.root / "verification/demo"

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "step")
        return self.git("rev-parse", "HEAD")

    def approve(self):
        data = core.load_plan(self.pdir)
        approve.record({"cwd": str(self.root), "command_args": f"demo {core.plan_hash(data)[:8]}"})

    def start(self, *reqs, files=(), checks=(UNIT,), **changes):
        """A committed project with an approved plan and no code yet."""
        self.write("README.md", "demo\n")
        for rel, text in dict(files).items():
            self.write(rel, text)
        self.git("init", "-q")
        self.git("config", "user.name", "Ana")
        core.save_plan(self.pdir, test_plan_build.build(*(reqs or [requirement()]), source_commit=self.commit(), **changes))
        self.checks(*checks)
        self.approve()

    def checks(self, *checks):
        self.write("verification/demo/checks.json", json.dumps({"schema": "checks/v1", "checks": list(checks)}))

    def verify(self, *args):
        done = subprocess.run([sys.executable, str(HERE.parent / "verify.py"), args[0], "--root", str(self.root), "--name", "demo", *args[1:]],
                              capture_output=True, text=True, timeout=300)
        self.assertNotIn("Traceback", done.stderr)
        self.out = done.stdout + done.stderr
        return done.returncode

    def lock(self, *args):
        self.assertEqual(self.verify("lock", *args), 0, self.out)
        self.commit()

    def refused(self, *words, args=()):
        before = (self.pdir / "LOCK.json").read_text() if (self.pdir / "LOCK.json").exists() else None
        self.assertEqual(self.verify("lock", *args), 1, self.out)
        for word in words:
            self.assertIn(word, self.out)
        self.assertEqual((self.pdir / "LOCK.json").read_text() if (self.pdir / "LOCK.json").exists() else None, before)

    def built(self, tests=STRONG, code=RIGHT, *reqs, **changes):
        self.start(*reqs, **changes)
        self.write("tests/test_shipping.py", tests)
        self.lock()
        self.write("src/shipping.py", code)

    def verdict(self, want, *words):
        code = self.verify("run")
        self.assertTrue(self.out.startswith(f"# {want}: "), self.out)
        self.assertEqual(code, 0 if want == "VERIFIED" else 1)
        for word in words:
            self.assertIn(word, self.out)
        if self.pdir.is_dir():
            self.result = json.loads((self.pdir / "RESULT.json").read_text())
            self.assertEqual(self.result["verdict"], want)
            self.assertEqual((self.pdir / "RESULT.md").read_text(), self.out)


class RunTests(Case):
    def test_correct_code_verifies(self):
        self.built()
        self.verdict("VERIFIED", "R1", "example (1)", "locked again 0 times", "covers only the requirements with a proof check")
        self.assertEqual(self.result["plan_sha256"], core.plan_hash(core.load_plan(self.pdir)))
        self.assertRegex(self.result["files_sha256"], "^[0-9a-f]{64}$")
        self.assertIn(self.result["files_sha256"], self.out)
        self.assertIn(self.result["plan_sha256"], self.out)
        self.assertGreater(self.result["strength"][0]["tried"], 2)
        self.assertEqual(self.git("status", "--porcelain").splitlines(), ["?? src/", "?? verification/demo/RESULT.json", "?? verification/demo/RESULT.md"])

    def test_the_wrong_shipping_fee_does_not(self):
        self.built(code=WRONG)
        self.verdict("NOT VERIFIED", "check unit: 1 failed", "test_R1_free_from_50", "Test strength was not measured")

    def test_weak_tests_do_not_and_the_unnoticed_changes_are_listed(self):
        self.built(tests=WEAK)
        self.verdict("NOT VERIFIED", "the tests noticed only 0 of", "Changes no test noticed", "- src/shipping.py:2: ")
        self.assertTrue(self.result["unnoticed"])

    def test_code_no_test_runs_does_not(self):
        self.built(STRONG, RIGHT, requirement(files=["src/shipping.py", "src/other.py"]))
        self.write("src/other.py", "def f(a):\n    return a + 1\n")
        self.verdict("NOT VERIFIED", "src/other.py: no change could be tried")

    def test_an_empty_file_needs_no_strength_but_a_constant_does(self):
        self.built(STRONG, RIGHT, requirement(files=["src/shipping.py", "src/__init__.py"]))
        self.write("src/__init__.py", "")
        self.verdict("VERIFIED")
        self.write("src/__init__.py", "LIMIT = 5\n")
        self.verdict("NOT VERIFIED", "src/__init__.py: no change could be tried")

    def test_an_unexpected_error_is_a_failure_with_a_reason(self):
        self.built()
        with mock.patch.object(verify, "cover", side_effect=RuntimeError("boom")):
            result = verify.judge(self.root, "demo", 60, None)
        self.assertEqual(result["verdict"], "NOT VERIFIED")
        self.assertIn("the check could not finish (RuntimeError: boom)", result["failures"])

    def test_an_edited_test_does_not(self):
        self.built()
        self.write("tests/test_shipping.py", STRONG + "\n")
        self.verdict("NOT VERIFIED", "tests/test_shipping.py changed after the tests were locked")

    def test_an_edited_helper_new_conftest_or_checks_do_not(self):
        self.start()
        self.write("tests/test_shipping.py", STRONG)
        self.write("tests/data/hélper two.py", "A = 1\n")
        self.lock()
        self.write("src/shipping.py", RIGHT)
        self.write("tests/data/hélper two.py", "A = 2\n")
        self.write("conftest.py", "")
        self.checks({**UNIT, "id": "renamed"})
        self.verdict("NOT VERIFIED", "tests/data/hélper two.py changed", "conftest.py was added", "checks.json changed")

    def test_a_deleted_test_does_not(self):
        self.built()
        (self.root / "tests/test_shipping.py").unlink()
        self.verdict("NOT VERIFIED", "tests/test_shipping.py is gone")

    def test_an_edited_plan_does_not(self):
        self.built()
        data = core.load_plan(self.pdir)
        data["requirements"][0]["statement"] = "Everything ships free"
        core.save_plan(self.pdir, data)
        self.verdict("NOT VERIFIED", "not approved as it is now", "locked for another version of the plan")
        self.approve()
        self.verdict("NOT VERIFIED", "locked for another version of the plan")

    def test_a_hand_written_result_counts_for_nothing(self):
        self.built(code=WRONG)
        self.write("verification/demo/RESULT.json", json.dumps({"schema": "result/v1", "verdict": "VERIFIED"}))
        self.verdict("NOT VERIFIED")

    def test_a_skipped_test_does_not(self):
        self.built(tests=STRONG + "\n    @unittest.skipIf(shipping_fee(0), 'later')\n    def test_R1_more(self): pass\n")
        self.verdict("NOT VERIFIED", "1 skipped")

    def test_an_unplanned_file_does_not(self):
        self.built()
        self.write("src/extra.py", "A = 1\n")
        self.verdict("NOT VERIFIED", "src/extra.py changed, and no requirement lists it")

    def test_a_missing_planned_file_does_not(self):
        self.built(STRONG, RIGHT, requirement(files=["src/shipping.py", "src/other.py"]))
        self.verdict("NOT VERIFIED", "src/other.py is in the plan and does not exist")

    def test_a_missing_kind_does_not(self):
        self.built()
        lock = json.loads((self.pdir / "LOCK.json").read_text())
        self.checks({**UNIT, "kinds": ["integration"]})
        lock["files"]["verification/demo/checks.json"] = verify.sha256_file(self.pdir / "checks.json")
        self.write("verification/demo/LOCK.json", json.dumps(lock))
        self.verdict("NOT VERIFIED", "R1 needs example evidence, and no passing example test names it")

    def test_an_approval_nobody_typed_is_only_partly(self):
        self.built()
        shutil.rmtree(self.home / ".claude")
        self.verdict("PARTLY VERIFIED", "no person typed the approval", "/formal-verification:formalize-approve demo")

    def test_a_plan_without_approval_does_not(self):
        self.built()
        data = core.load_plan(self.pdir)
        data["approvals"] = []
        core.save_plan(self.pdir, data)
        self.verdict("NOT VERIFIED", "not approved")

    def test_an_open_decision_does_not(self):
        self.built()
        data = core.load_plan(self.pdir)
        data["decisions"] = [test_plan_build.decision()]
        core.save_plan(self.pdir, data)
        self.verdict("NOT VERIFIED", "a decision is still open: DC-1")

    def test_no_lock_or_a_broken_lock_does_not(self):
        self.built()
        self.write("verification/demo/LOCK.json", "{")
        self.verdict("NOT VERIFIED", "LOCK.json cannot be read")
        (self.pdir / "LOCK.json").unlink()
        self.verdict("NOT VERIFIED", "never locked")

    def test_a_language_that_cannot_be_measured_is_only_partly(self):
        self.built(STRONG, RIGHT, requirement(files=["src/shipping.py", "src/page.js"]))
        self.write("src/page.js", "export const a = 1\n")
        self.verdict("PARTLY VERIFIED", "src/page.js: test strength cannot be measured")

    def test_a_check_that_hangs_is_stopped_and_fails(self):
        self.built(code="import subprocess, time\nsubprocess.Popen(['sleep', '60'])\ntime.sleep(60)\n")
        started = time.monotonic()
        self.assertEqual(self.verify("run", "--timeout", "2"), 1)
        self.assertLess(time.monotonic() - started, 30)
        self.assertIn("ran longer than 2 seconds", self.out)
        self.assertTrue(self.out.startswith("# NOT VERIFIED"))

    def test_no_git_no_commits_and_no_plan_give_a_clear_message(self):
        self.write("verification/demo/PLAN.json", json.dumps(test_plan_build.build()))
        for words in ("not in a git repository", "no commits yet"):
            self.verdict("NOT VERIFIED", words)
            self.refused(words)
            self.git("init", "-q")
        self.commit()
        self.verdict("NOT VERIFIED", "no source_commit")
        shutil.rmtree(self.pdir)
        self.verdict("NOT VERIFIED", "plan missing")
        self.assertFalse(self.pdir.exists())

    def test_ci_counts_only_a_github_review(self):
        self.built(files={"verification/approvers.json": json.dumps({"people": [{"name": "Ana", "github": "ana"}]})})
        shutil.rmtree(self.home / ".claude")
        head, reviews = self.commit(), self.top / "reviews.json"
        args = ("run", "--ci", "--pr-reviews", str(reviews), "--pr-head", head, "--pr-author", "bot")
        self.assertEqual(self.verify(*args), 1)
        self.assertIn("reviews cannot be read", self.out)
        reviews.write_text("[]")
        self.assertEqual(self.verify(*args), 1)
        self.assertTrue(self.out.startswith("# PARTLY VERIFIED"), self.out)
        self.assertIn("no approving pull request review by ana", self.out)
        reviews.write_text(json.dumps([{"user": {"login": "ana", "type": "User"}, "state": "APPROVED", "commit_id": head}]))
        self.assertEqual(self.verify(*args), 0, self.out)
        self.assertIn("made in CI", self.out)
        self.assertEqual(self.verify("run", "--ci"), 2)
        self.assertEqual(self.verify("run", "--pr-head", head), 2)

    def test_quick_gives_no_verdict(self):
        self.built()
        self.assertEqual(self.verify("run", "--quick"), verify.QUICK_PASSED)
        self.assertIn("R1: pass", self.out)
        self.write("src/shipping.py", WRONG)
        self.assertEqual(self.verify("run", "--quick"), 1)
        self.assertIn("R1: fail", self.out)
        self.assertNotIn("VERIFIED", self.out)
        self.assertFalse((self.pdir / "RESULT.json").exists() or (self.pdir / "RESULT.md").exists())

    def test_typescript_is_measured_too(self):
        test = "import test from 'node:test'; import assert from 'node:assert/strict'; import { fee } from '../src/fee.ts';\n" \
               "test('@R1 free shipping', () => { for (const [t, f] of [[0, 500], [4999, 500], [5000, 0], [5001, 0]]) assert.equal(fee(t), f); });\n"
        self.start(requirement(files=["src/fee.ts"]), checks=[{"id": "ts", "runner": "node-test", "kinds": ["example"], "paths": ["tests/fee.test.ts"]}])
        self.write("tests/fee.test.ts", test)
        self.lock()
        self.write("src/fee.ts", "export function fee(total: number): number {\n  return total >= 5000 ? 0 : 500;\n}\n")
        self.verdict("VERIFIED", "src/fee.ts: noticed")


class LockTests(Case):
    def test_the_lock_records_files_and_failing_tests(self):
        self.start()
        self.write("tests/test_shipping.py", STRONG)
        self.write("pytest.ini", "[pytest]\n")
        self.lock()
        lock = json.loads((self.pdir / "LOCK.json").read_text())
        self.assertEqual(set(lock), {"schema", "plan_sha256", "files", "red", "locks"})
        self.assertEqual(set(lock["files"]), {"tests/test_shipping.py", "pytest.ini", "verification/demo/checks.json"})
        self.assertIn("could not be loaded", lock["red"]["R1"]["failed"][0])
        self.assertEqual(len(lock["locks"]), 1)
        self.assertIn("Commit", self.out)

    def test_tests_that_pass_before_the_code_exists_are_refused(self):
        self.start()
        self.write("tests/test_shipping.py", "import unittest\nclass T(unittest.TestCase):\n    def test_R1_x(self): pass\n    def test_other(self): self.fail()\n")
        self.refused("R1 passes before the code exists", '"existing": true')

    def test_an_existing_requirement_may_pass(self):
        self.start(requirement(existing=True), files={"src/shipping.py": RIGHT})
        self.write("tests/test_shipping.py", STRONG)
        self.lock()
        self.verdict("VERIFIED")

    def test_every_kind_needs_a_check_that_names_the_requirement(self):
        self.start(requirement(checks=["example", "property"]), requirement(id="R10"))
        self.write("tests/test_shipping.py", STRONG.replace("R1_", "R10_"))
        self.refused("R1 needs example evidence", "R1 needs property evidence")
        self.assertNotIn("R10 needs", self.out)

    def test_an_unapproved_plan_a_missing_test_file_and_bad_checks_are_refused(self):
        self.start()
        self.refused("tests/test_shipping.py does not exist")
        self.write("tests/test_shipping.py", STRONG)
        self.write("verification/demo/checks.json", '{"schema": "checks/v1", "checks": []}')
        self.refused("at least one check")
        self.checks(UNIT, UNIT)
        self.refused("two checks have the id unit")
        self.checks()
        data = core.load_plan(self.pdir)
        data["request"] = "Other"
        core.save_plan(self.pdir, data)
        self.refused("not approved")

    def test_a_check_that_shows_nothing_is_refused(self):
        self.start()
        self.write("tests/test_shipping.py", "import time\n# R1\ntime.sleep(60)\n")
        self.refused("ran longer than 2 seconds", "shows nothing", args=("--timeout", "2"))

    def test_planned_code_cannot_be_locked_as_a_test(self):
        self.start(files={"src/shipping.py": "import unittest\nclass T(unittest.TestCase):\n    def test_R1(self): self.fail()\n"},
                   checks=[{**UNIT, "paths": ["src/shipping.py"]}])
        self.refused("src/shipping.py is code the plan asks for")

    def test_a_second_lock_needs_a_reason_and_still_must_fail_without_the_code(self):
        self.built()
        self.write("tests/test_shipping.py", STRONG + "\n    def test_R1_large(self): self.assertEqual(shipping_fee(10**9), 0)\n")
        self.refused("already locked", "--reason")
        (self.pdir / "LOCK.json").unlink()
        self.assertEqual(self.verify("lock"), 1)               # deleting the lock does not make it the first one
        self.assertIn("already locked", self.out)
        self.lock("--reason", "large totals were missing")
        self.verdict("VERIFIED", "locked again 1 time after", "large totals were missing")
        self.assertEqual((self.root / "src/shipping.py").read_text(), RIGHT)
        self.write("tests/test_shipping.py", "import unittest\nclass T(unittest.TestCase):\n    def test_R1(self): pass\n")
        self.refused("R1 passes before the code exists", args=("--reason", "easier"))


class FormalTests(Case):
    """What a proof or a model check covers, with the results that runners.run gives for them."""

    def result(self, *tests, **changes):
        return {"id": "c", "ok": True, "problems": [], "output_tail": "", "tests": [{"id": i, "outcome": o, "requirements": []} for i, o in tests], **changes}

    def test_a_model_covers_the_requirements_its_file_names(self):
        self.write("model/Cart.tla", "\\* R1: never paid twice\n")
        check = {"id": "c", "runner": "tlc", "kinds": ["model"], "paths": ["model/Cart.tla"]}
        reqs = [requirement(checks=["model"]), requirement(id="R2", checks=["model"])]
        rows = verify.cover({"requirements": reqs}, [check], [self.result(("model/Cart.tla", "passed"))], self.root)
        self.assertEqual([r["kinds"]["model"] for r in rows], [1, 0])
        self.assertEqual([verify.names(r, check, self.root) for r in reqs], [True, False])
        rows = verify.cover({"requirements": reqs}, [check], [self.result(ok=False)], self.root)
        self.assertEqual(rows[0]["kinds"]["model"], 0)

    def test_the_prover_covers_a_requirement_when_its_own_function_is_proved(self):
        check = {"id": "c", "runner": "prove", "kinds": ["proof"], "paths": ["verification/demo/PLAN.json"]}
        r = requirement(checks=["proof"], disposition="prove", entrypoint={"file": "src/a.py", "symbol": "fee"})
        for test, count in ((("src/a.py::fee", "passed"), 1), (("src/a.py::other", "passed"), 0), (("src/a.py::fee", "failed"), 0)):
            self.assertEqual(verify.cover({"requirements": [r]}, [check], [self.result(test)], self.root)[0]["kinds"]["proof"], count)

    def test_rust_that_does_not_compile_counts_as_not_loaded(self):
        self.write("tests/fee.rs", "// R1\n")
        check = {"id": "c", "runner": "cargo-test", "kinds": ["example"], "paths": ["tests/fee.rs"]}
        lost = self.result(problems=["cargo-test exited 101 and left no result this plugin can read"], output_tail="error[E0432]: unresolved import\nerror: could not compile")
        self.assertEqual(verify.not_loaded(check, lost, self.root), ["tests/fee.rs"])
        self.assertEqual(verify.not_loaded(check, {**lost, "output_tail": "error: no such command"}, self.root), [])

    def test_tools_above_the_project_are_found_from_a_copy(self):
        (self.top / ".tools").mkdir()
        copy = self.top / "copy"
        copy.mkdir()
        verify.link_tools(self.root, copy)
        self.assertEqual((copy / ".tools").resolve(), self.top / ".tools")


if __name__ == "__main__":
    unittest.main()
