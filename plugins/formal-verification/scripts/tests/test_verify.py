#!/usr/bin/env python3
"""Tests for the one command that rechecks everything, each on a small real project in a real git repository."""
from __future__ import annotations

import contextlib
import io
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
    name = "demo"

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
        base = self.commit()
        self.git("branch", "-f", "base")
        core.save_plan(self.pdir, test_plan_build.build(*(reqs or [requirement()]), source_commit=base, **changes))
        self.checks(*checks)
        self.approve()

    def checks(self, *checks):
        self.write("verification/demo/checks.json", json.dumps({"schema": "checks/v1", "checks": list(checks)}))

    def verify(self, *args):
        done = subprocess.run([sys.executable, str(HERE.parent / "verify.py"), args[0], "--root", str(self.root), "--name", self.name, *args[1:]],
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
        self.verdict("VERIFIED", "R1", "example (1)", "covers only the requirements with a proof check")
        self.assertEqual(self.result["plan_sha256"], core.plan_hash(core.load_plan(self.pdir)))
        self.assertRegex(self.result["files_sha256"], "^[0-9a-f]{64}$")
        self.assertNotIn("locked again", self.out)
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
        self.verdict("NOT VERIFIED", "src/other.py: no test loads this file")

    def test_an_empty_file_may_stay_unloaded_but_a_constant_may_not(self):
        self.built(STRONG, RIGHT, requirement(files=["src/shipping.py", "src/__init__.py"]))
        self.write("src/__init__.py", "")
        self.verdict("VERIFIED")
        self.write("src/__init__.py", "LIMIT = 5\n")
        self.verdict("NOT VERIFIED", "src/__init__.py: no test loads this file")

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
        self.verdict("NOT VERIFIED", "src/extra.py changed, and no approved requirement lists it")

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
        args = ("run", "--ci", "--base", "base", "--pr-reviews", str(reviews), "--pr-head", head, "--pr-author", "bot")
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


    def ci(self, *words, want=1):
        """A run in CI on what is committed now, with a review by the approver."""
        head, reviews = self.commit(), self.top / "reviews.json"
        reviews.write_text(json.dumps([{"user": {"login": "ana", "type": "User"}, "state": "APPROVED", "commit_id": head}]))
        self.assertEqual(self.verify("run", "--ci", "--base", "base", "--pr-reviews", str(reviews), "--pr-head", head, "--pr-author", "bot"), want, self.out)
        for word in words:
            self.assertIn(word, self.out)


GREET = [{"given": "Al", "when": "greet('Al') is called", "then": "it returns 'Hello, Al'"}]
APPROVERS = {"verification/approvers.json": json.dumps({"people": [{"name": "Ana", "github": "ana"}]})}
FEE_TS = "export function fee(total: number): number {\n  return total >= 5000 ? 0 : 500;\n}\n"
FEE_TEST = """import test from 'node:test'; import assert from 'node:assert/strict'; import { fee } from '../src/fee.ts';
test('@R1 far', () => { for (const [t, f] of [[0, 500], [4999, 500], [5001, 0]]) assert.equal(fee(t), f); });
test('@R1 exact', () => assert.equal(fee(5000), 0));
"""


class TrickTests(Case):
    """Ways to look verified that a review found. Each one used to print VERIFIED."""
    ci = RunTests.ci

    def typescript(self, code, files=()):
        self.start(requirement(files=["src/fee.ts"]), checks=[{"id": "ts", "runner": "node-test", "kinds": ["example"], "paths": ["tests/fee.test.ts"]}])
        self.write("tests/fee.test.ts", FEE_TEST)
        self.lock()
        for rel, text in {"src/fee.ts": code, **dict(files)}.items():
            self.write(rel, text)

    def test_an_unbuilt_requirement_with_an_empty_test(self):
        self.built(STRONG + "    def test_R2_refund_is_full(self):\n        fee = 0\n", RIGHT, requirement(), requirement(id="R2", statement="Refunds are paid in full"))
        self.verdict("NOT VERIFIED", "R2: its tests still pass when the code is changed")
        self.assertNotIn("R1: its tests", self.out)

    def test_a_function_no_test_calls(self):
        self.built(code=RIGHT + "\ndef refund(total): return total * 99 - 7\n\nif __name__ == '__main__':\n    print(shipping_fee(1))\n")
        self.verdict("NOT VERIFIED", "src/shipping.py:4: no test calls refund")
        self.assertNotIn("no test runs line", self.out)

    def test_a_typescript_function_no_test_calls(self):
        self.typescript(FEE_TS + "export const refund = (n: number) => n * 99;\n")
        self.verdict("NOT VERIFIED", "src/fee.ts:4: no test calls refund")

    def test_a_branch_no_test_runs_is_only_partly(self):
        self.built(code="def shipping_fee(total):\n    if total == 7000:\n        return 999\n    return 0 if total >= 5000 else 500\n")
        self.verdict("PARTLY VERIFIED", "src/shipping.py: no test runs line 3")

    def test_settings_that_choose_which_tests_run(self):
        self.built()
        for rel in ("pyproject.toml", "setup.cfg", "tox.ini", "package.json", "tsconfig.base.json", "sitecustomize.py", ".cargo/config.toml"):
            self.write(rel, "")
        self.verdict("NOT VERIFIED", *(f"{rel} was added after the tests were locked" for rel in ("pyproject.toml", "setup.cfg", "tox.ini", "package.json",
                                                                                                "tsconfig.base.json", "sitecustomize.py", ".cargo/config.toml")))

    def test_a_locked_test_that_no_longer_runs(self):
        self.built(tests=STRONG + "    def test_R1_more(self): self.assertEqual(shipping_fee(6000), 0)\n", code=RIGHT + "import sys\n"
                   "sys.modules['test_shipping'].__dict__.setdefault('load_tests', lambda loader, tests, pattern: loader.suiteClass(\n"
                   "    t for s in tests for t in s if t._testMethodName != 'test_R1_more'))\n")
        self.verdict("NOT VERIFIED", "test_R1_more in tests/test_shipping.py was there when the tests were locked")

    def test_a_new_helper_that_stands_in_for_the_code(self):
        self.built()
        self.write("tests/shipping.py", RIGHT)
        self.verdict("NOT VERIFIED", "tests/shipping.py was added after the tests were locked")

    def test_code_outside_the_planned_folders(self):
        self.typescript(FEE_TS)
        for rel in ("lib/rules.py", "src/rules.mts", "tools/run.sh", "public/page.html", "docs/notes.md"):
            self.write(rel, "")
        self.verdict("NOT VERIFIED", *(f"{rel} changed, and no approved requirement lists it" for rel in ("lib/rules.py", "src/rules.mts", "tools/run.sh", "public/page.html")))
        self.assertIn("docs/notes.md changed", " ".join(self.result["notes"]))

    def test_another_plan_excuses_a_file_only_when_a_person_approved_it(self):
        self.built()
        self.write("src/extra.py", "A = 1\n")
        other = test_plan_build.build(requirement(files=["src/extra.py"]), name="other", source_commit=core.load_plan(self.pdir)["source_commit"])
        core.save_plan(self.root / "verification/other", other)
        for event in ("mark-ready", "approve"):
            self.assertEqual(core.apply_event(other, {"event": event, "by": "agent", "role": "approver", "on": "2026-12-30"}), [])
        core.save_plan(self.root / "verification/other", other)
        self.verdict("NOT VERIFIED", "src/extra.py changed, and no approved requirement lists it")
        approve.record({"cwd": str(self.root), "command_args": f"other {core.plan_hash(other)[:8]}"})
        self.verdict("VERIFIED")

    def test_files_git_was_told_not_to_look_at(self):
        self.start(files={"src/util ü.py": "A = 1\n", "src/b.py": "B = 1\n"})
        self.write("tests/test_shipping.py", STRONG)
        self.lock()
        self.write("src/shipping.py", RIGHT)
        self.git("update-index", "--assume-unchanged", "src/util ü.py")
        self.git("update-index", "--skip-worktree", "src/b.py")
        self.verdict("NOT VERIFIED", "git was told to ignore changes in src/util ü.py", "git was told to ignore changes in src/b.py")

    def test_code_that_lies_outside_the_project(self):
        self.built()
        (self.root / "src/shipping.py").unlink()
        (self.top / "out.py").write_text(RIGHT)
        (self.root / "src/shipping.py").symlink_to(self.top / "out.py")
        self.verdict("NOT VERIFIED", "src/shipping.py leads to a file outside the project")

    def forge(self, tests):
        self.write("tests/test_shipping.py", tests)
        lock = json.loads((self.pdir / "LOCK.json").read_text())
        lock["files"]["tests/test_shipping.py"] = verify.sha256_file(self.root / "tests/test_shipping.py")
        self.write("verification/demo/LOCK.json", json.dumps(lock))

    def test_a_lock_changed_by_hand_shows_in_the_history(self):
        self.built(code=WRONG, files=APPROVERS)
        self.forge(STRONG.replace("(5000, 0), ", ""))
        self.verdict("NOT VERIFIED", "LOCK.json was changed by hand, not by verify.py lock")
        self.ci("LOCK.json was changed by hand in commit")

    def test_ci_counts_locks_from_the_history_and_needs_all_of_it(self):
        self.built(files=APPROVERS)
        self.write("tests/test_shipping.py", STRONG + "\n")
        self.lock("--reason", "tidy")
        self.ci("locked again 1 time after", "tidy (changed: tests/test_shipping.py)", want=0)
        whole = self.root
        self.root = self.top / "clone"
        subprocess.run(["git", "clone", "-q", "--depth", "1", "--no-single-branch", f"file://{whole}", str(self.root)], check=True, capture_output=True)
        self.git("branch", "base", "origin/base")
        self.ci("fetch-depth: 0")

    def test_ci_repeats_the_failing_run(self):
        self.start(files={**APPROVERS, "src/shipping.py": RIGHT})
        self.write("tests/test_shipping.py", STRONG)
        checks = verify.read_checks(self.root, "demo")
        files = {f: verify.sha256_file(self.root / f) for f in verify.locked_files(self.root, "demo", checks)}
        self.write("verification/demo/LOCK.json", json.dumps({"schema": "lock/v1", "plan_sha256": core.plan_hash(core.load_plan(self.pdir)), "files": files,
                                                              "red": {"R1": {"failed": ["made up"], "passed": 0}}, "tests": {}, "locks": [{"at": "now", "reason": "first lock"}]}))
        self.ci("without the new code: R1 passes before the code exists")

    def test_a_clash_between_runs_does_not_count_as_a_catch(self):
        self.built(tests="import socket, time, unittest\nfrom shipping import shipping_fee\nclass T(unittest.TestCase):\n    def test_R1_runs(self):\n"
                         "        s = socket.socket(); self.addCleanup(s.close)\n        s.bind(('127.0.0.1', 48917)); s.listen()\n        time.sleep(0.2)\n        shipping_fee(5000); shipping_fee(0)\n")
        self.verdict("NOT VERIFIED", "the tests noticed only 0 of")

    def test_a_test_that_changes_its_mind(self):
        count = self.top / "count"
        count.write_text("0")
        self.built(tests=STRONG + f"    def test_R1_moody(self):\n        p = __import__('pathlib').Path({str(count)!r})\n        n = int(p.read_text()) + 1\n"
                                  "        p.write_text(str(n))\n        self.assertEqual(n % 2, 1)\n")
        self.verdict("NOT VERIFIED", "test_R1_moody gives different results on the same code")

    def test_settings_from_outside_do_not_choose_the_tests(self):
        self.typescript(FEE_TS.replace(">=", ">"))
        with mock.patch.dict(os.environ, {"NODE_OPTIONS": "--test-name-pattern=far", "PYTEST_PLUGINS": "x", "PYTHONOPTIMIZE": "2"}):
            self.verdict("NOT VERIFIED", "@R1 exact")

    def test_only_a_file_that_makes_up_inputs_gives_property_evidence(self):
        seeded = "import random, unittest\nfrom shipping import shipping_fee\nclass P(unittest.TestCase):\n    def test_%s_any(self):\n        r = random.Random(7)\n" \
                 "        for _ in range(50): self.assertIn(shipping_fee(r.randint(0, 9999)), (0, 500))\n"
        self.start(requirement(checks=["example", "property"]), checks=[{**UNIT, "kinds": ["example", "property"], "paths": ["tests/test_shipping.py", "tests/test_any.py"]}])
        self.write("tests/test_shipping.py", STRONG)
        self.write("tests/test_any.py", seeded % "other")
        self.refused("R1 needs property evidence", "makes up its own inputs")
        self.write("tests/test_any.py", seeded % "R1")
        self.lock()
        self.write("src/shipping.py", RIGHT)
        self.verdict("VERIFIED", "example (2), property (1)")

    def test_code_that_git_ignores(self):
        self.start(files={".gitignore": "vendor/\nlocal_*\nbuild/\n"})
        self.write("tests/test_shipping.py", STRONG)
        self.lock()
        self.write("src/shipping.py", RIGHT)
        self.write("build/out.py", "")
        self.verdict("VERIFIED")
        self.write("src/local_rates.py", "LIMIT = 1\n")
        self.verdict("PARTLY VERIFIED", "git ignores src/local_rates.py")
        self.write("vendor/rules.py", "def free(n):\n    return n\n")
        self.write("src/shipping.py", "try:\n    from local_rates import LIMIT\nexcept ImportError:\n    LIMIT = 5000\nfrom vendor.rules import free\n" + RIGHT)
        self.verdict("NOT VERIFIED", "src/local_rates.py is imported by the planned code", "vendor/rules.py is imported by the planned code")

    def test_an_old_result_does_not_outlive_a_change(self):
        self.built()
        self.verdict("VERIFIED")
        self.verify("run", "--quick")
        self.assertIn("# VERIFIED", (self.pdir / "RESULT.md").read_text())
        self.write("src/shipping.py", WRONG)
        self.verify("run", "--quick")
        self.assertTrue((self.pdir / "RESULT.md").read_text().startswith("# OUT OF DATE"))
        self.assertEqual(json.loads((self.pdir / "RESULT.json").read_text())["verdict"], "OUT OF DATE")


    def test_planned_code_with_a_test_like_name(self):
        for rel in ("src/test_mode.py", "src/spec/rules.py"):
            with self.subTest(rel):
                shutil.rmtree(self.root)
                self.root.mkdir()
                self.built(STRONG, RIGHT, requirement(files=["src/shipping.py", rel]))
                self.write(rel, "def refund(total):\n    return total * 99 - 7\n")
                self.verdict("NOT VERIFIED", f"{rel}: no test loads this file")

    def test_a_crash_while_loading_is_nobodys_catch(self):
        self.start(requirement(), requirement(id="R2", statement="Refunds are paid in full"), checks=[{**UNIT, "paths": ["tests/test_shipping.py", "tests/test_R2_refund.py"]}])
        self.write("tests/test_shipping.py", STRONG)
        self.write("tests/test_R2_refund.py", "# R2\nimport unittest\nimport shipping\nclass T(unittest.TestCase):\n    def test_refund(self): total = 0\n")
        self.lock()
        self.write("src/shipping.py", "def _limit():\n    return 5000\nLIMIT = _limit() * 1\ndef shipping_fee(total):\n    return 0 if total >= LIMIT else 500\n")
        self.verdict("NOT VERIFIED", "R2 needs example evidence")
        self.write("tests/test_R2_refund.py", (self.root / "tests/test_R2_refund.py").read_text().replace("test_refund", "test_R2_refund"))
        self.lock("--reason", "the name")
        self.write("src/shipping.py", "def _limit():\n    return 5000 // 1\nLIMIT = 10 ** 6 // _limit() * 25\ndef shipping_fee(total):\n    return 0 if total >= LIMIT else 500\n")
        self.verdict("NOT VERIFIED", "R2: ")

    def test_a_crash_does_not_show_that_a_result_is_checked(self):
        test = "import unittest\nfrom greet import greet\nclass T(unittest.TestCase):\n    def test_R1(self): greet('Al')\n"
        self.start(requirement(files=["src/greet.py"], examples=[{**GREET[0], "then": "it greets"}]))
        self.write("tests/test_shipping.py", test)
        self.lock()
        self.write("src/greet.py", "def greet(name):\n    return 'Goodbye, ' + name\n")
        self.verdict("NOT VERIFIED", "R1: no test that names it checks a result")

    def test_a_model_says_nothing_about_the_code(self):
        model = requirement(id="R2", statement="Refunds are paid once", checks=["model"], files=["src/refund.py"], existing=True)
        tlc = {"id": "m", "runner": "tlc", "kinds": ["model"], "paths": ["model/Refund.tla"]}
        self.start(requirement(), model, checks=[UNIT, tlc])
        self.write("model/Refund.tla", "\\* R2\n")
        self.write("model/Refund.cfg", "INVARIANT Ok\n")
        self.write("tests/test_shipping.py", STRONG)
        real = verify.runners.run

        def run(check, *args):                       # what TLC reports for a model that holds
            if check["runner"] != "tlc":
                return real(check, *args)
            return {**{k: check[k] for k in ("id", "runner", "kinds")}, "command": [], "ok": True, "problems": [], "output_tail": "", "duration_sec": 1.0,
                    "counts": {"passed": 1, "failed": 0, "skipped": 0}, "tests": [{"id": "model/Refund.tla", "outcome": "passed", "requirements": []}],
                    "test_files": [""], "asserted": [None], "tool_path": "/usr/bin/java"}
        with mock.patch.object(verify.runners, "run", run), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(verify.lock(self.root, "demo", "", 60), 0)
            self.write("src/shipping.py", RIGHT)
            self.write("src/refund.py", "def refund(total):\n    return total * 99 - 7\n")
            result = verify.judge(self.root, "demo", 60, None)
        self.assertEqual(result["verdict"], "NOT VERIFIED")
        self.assertTrue(any("src/refund.py: no test loads this file" in f for f in result["failures"]), result["failures"])
        self.assertTrue(any(u.startswith("R2: the model checks the design, not this code") for u in result["unsure"]), result["unsure"])

    def test_test_data_outside_the_test_folder(self):
        cases = "[[0, 500], [4999, 500], [5000, 0], [5001, 0]]"
        self.start(files={"data/cases.json": cases})
        self.write("tests/test_shipping.py", "import json, unittest\nfrom shipping import shipping_fee\nclass T(unittest.TestCase):\n    def test_R1(self):\n"
                                             "        for t, f in json.load(open('data/cases.json')): self.assertEqual(shipping_fee(t), f)\n")
        self.lock()
        self.write("src/shipping.py", RIGHT)
        self.write("notes ü.csv", "x")
        self.verdict("PARTLY VERIFIED", "notes ü.csv changed, and no approved requirement lists it")
        self.write("data/cases.json", cases.replace("[5000, 0]", "[5002, 0]"))
        self.verdict("NOT VERIFIED", "data/cases.json changed, and tests/test_shipping.py names it")

    def beside_the_plan(self, where):
        self.start(files=APPROVERS)
        self.write("tests/test_shipping.py", "import json, pathlib, unittest\nfrom shipping import shipping_fee\nROOT = pathlib.Path(__file__).parents[1]\nclass T(unittest.TestCase):\n    def test_R1(self):\n"
                                             f"        for p in {where}:\n            for t, f in json.loads(p.read_text()): self.assertEqual(shipping_fee(t), f)\n        self.assertEqual(shipping_fee(6000), 0)\n")

    def test_test_data_beside_the_plan_is_locked(self):
        cases = "[[0, 500], [4999, 500], [5000, 0], [5001, 0]]"
        for where in ("[ROOT / 'verification/demo/cases.json']", "[ROOT / 'verification' / 'demo' / 'cases.json']", "sorted((ROOT / 'verification/demo').glob('ca*.json'))"):
            with self.subTest(where):
                shutil.rmtree(self.root)
                self.root.mkdir()
                self.beside_the_plan(where)
                self.write("verification/demo/cases.json", cases)
                self.lock()
                self.write("src/shipping.py", RIGHT)
                self.verdict("VERIFIED")
                self.write("src/shipping.py", WRONG)
                self.write("verification/demo/cases.json", cases.replace("[5000, 0]", "[5000, 500]"))
                self.verdict("NOT VERIFIED", "verification/demo/cases.json changed after the tests were locked")
                self.ci("verification/demo/cases.json changed after the tests were locked")

    def test_the_plugins_own_files_are_no_test_data(self):
        self.start()
        for own in ("PLAN.json", "RESULT.json", "app-test/REPORT.md", "evidence/proof.json"):
            self.write("tests/test_shipping.py", STRONG + f"    def test_R1_x(self): self.assertTrue(open('verification/demo/{own}').read())\n")
            self.refused(f"tests/test_shipping.py reads {own.split('/')[0]}", "work out the expected values")
        self.write("tests/test_shipping.py", STRONG + "    def test_R1_x(self): pass  # verification/demo/PLAN.json says why\n")
        self.lock()

    def test_the_pages_and_records_of_the_plugin_are_not_locked(self):
        self.beside_the_plan("[ROOT / 'verification/demo/cases.json']")
        self.write("verification/demo/cases.json", "[[0, 500], [4999, 500], [5000, 0], [5001, 0]]")
        self.lock()
        self.write("src/shipping.py", RIGHT)
        for rel in ("PLAN.html", "INTENT_ARTIFACT.md", "app-test/REPORT.md", "evidence/x.json"):
            self.write(f"verification/demo/{rel}", "x")
        self.verdict("VERIFIED")

    def test_data_beside_the_plan_is_locked_without_being_named(self):
        cases = "[[0, 500], [4999, 500], [5000, 0], [5001, 0]]"
        for where, rel in (("sorted((ROOT / 'verification/demo').glob('bound*.json'))", "boundaries.json"), ("sorted(ROOT.rglob('ca*s.json'))", "cases.json"),
                           ("sorted(ROOT.rglob('or*s.json'))", "oracles.json")):
            with self.subTest(rel):
                shutil.rmtree(self.root)
                self.root.mkdir()
                self.beside_the_plan(where)
                self.write(f"verification/demo/{rel}", cases)
                self.lock()
                self.write("src/shipping.py", RIGHT)
                self.verdict("VERIFIED")
                self.write("src/shipping.py", WRONG)
                self.write(f"verification/demo/{rel}", cases.replace("[5000, 0]", "[5000, 500]"))
                self.verdict("NOT VERIFIED", f"verification/demo/{rel} changed after the tests were locked")

    def test_new_data_beside_the_plan_needs_a_new_lock(self):
        self.built()
        self.write("verification/demo/rates.json", "[1]")
        self.verdict("NOT VERIFIED", "verification/demo/rates.json was added after the tests were locked")

    def test_unknown_data_of_another_plan_is_not_certain(self):
        self.built()
        self.write("verification/other/rates.json", "[1]")
        self.verdict("PARTLY VERIFIED", "verification/other/rates.json changed, and no approved requirement lists it")

    def test_the_word_verification_is_no_path(self):
        for rel, text in (("test_mail.py", "# email verification\ndef note():\n    return 'needs verification'\n"), ("mail.ts", "// verification/other/notes.json\nexport const a = 'email verification';\n")):
            with self.subTest(rel):
                shutil.rmtree(self.root)
                self.root.mkdir()
                self.start(files={f"tests/{rel}": text})
                self.write("tests/test_shipping.py", STRONG)
                self.write("verification/other/patches/a.md", "one\n")
                self.lock()
                self.assertFalse([f for f in json.loads((self.pdir / "LOCK.json").read_text())["files"] if "other" in f])
                self.write("src/shipping.py", RIGHT)
                self.write("verification/other/patches/a.md", "two\n")
                self.verdict("VERIFIED")

    def test_an_app_may_write_its_own_result_file(self):
        self.start()
        own = "    def test_R1_x(self):\n        import pathlib, tempfile\n        with tempfile.TemporaryDirectory() as d:\n            p = pathlib.Path(d, 'RESULT.json')\n            p.write_text('1')\n            self.assertEqual(p.read_text(), '1')\n"
        self.write("tests/test_shipping.py", STRONG + own)
        self.lock()

    def test_a_python_path_from_outside(self):
        self.built(code=WRONG)
        (self.top / "out").mkdir()
        (self.top / "out/sitecustomize.py").write_text("import unittest\nunittest.TestCase.assertEqual = lambda *a: None\n")
        with mock.patch.dict(os.environ, {"PYTHONPATH": str(self.top / "out")}):
            self.verdict("NOT VERIFIED", "check unit: 1 failed")

    def test_only_the_main_block_itself_is_exempt(self):
        for guard_line, tail in (("if __name__ != '__main__':", ""), ("if __name__ == '__main__':\n    pass\nelse:", ""), ("if __name__ == '__main__' or True:", "")):
            with self.subTest(guard_line):
                shutil.rmtree(self.root)
                self.root.mkdir()
                self.built(code=RIGHT + guard_line + "\n    def refund(total):\n        return total * 99 - 7\n")
                self.verdict("NOT VERIFIED", "no test calls refund")

    def test_a_branch_that_was_rewritten_is_not_vouched_for(self):
        self.built(files=APPROVERS)
        self.ci("A branch can be rewritten", "read the tests", want=0)

    def test_work_merged_from_the_base_branch_is_not_the_pull_requests(self):
        self.built(files={**APPROVERS, "lib/other.py": "A = 1\n"})
        self.commit()
        mine = self.git("rev-parse", "--abbrev-ref", "HEAD")
        self.git("checkout", "-q", "base")
        self.write("lib/other.py", "A = 2\n")
        self.commit()
        self.git("checkout", "-q", mine)
        self.git("merge", "-q", "--no-edit", "base")
        self.ci(want=0)
        self.write("lib/other.py", "A = 3\n")
        self.ci("lib/other.py changed, and no approved requirement lists it")


class HonestTests(Case):
    def test_an_old_function_nobody_touched_is_noted(self):
        old = "def legacy(a):\n    if a > 3:\n        return a * 2\n    return a\n\n"
        self.start(files={"src/shipping.py": old})
        self.write("tests/test_shipping.py", STRONG)
        self.lock()
        self.write("src/shipping.py", old + RIGHT)
        self.verdict("VERIFIED", "src/shipping.py:1: no test calls legacy. It did not change")
        self.write("src/shipping.py", old.replace("* 2", "* 3") + RIGHT)
        self.verdict("NOT VERIFIED", "src/shipping.py:1: no test calls legacy. Add a test")

    def test_a_file_with_only_types(self):
        self.start(requirement(files=["src/fee.ts", "src/types.ts"]), checks=[{"id": "ts", "runner": "node-test", "kinds": ["example"], "paths": ["tests/fee.test.ts"]}])
        self.write("tests/fee.test.ts", FEE_TEST)
        self.lock()
        self.write("src/fee.ts", "import type { Cents } from './types.ts';\n" + FEE_TS.replace("number", "Cents"))
        self.write("src/types.ts", "// Money.\nexport type Cents = number;\nexport interface Order {\n  total: Cents;\n}\n")
        self.verdict("VERIFIED", "src/types.ts holds only types")
        self.write("src/types.ts", "export type Cents = number;\nexport const limit = 5000;\n")
        self.verdict("NOT VERIFIED", "src/types.ts: no test loads this file")

    def test_code_that_only_builds_text(self):
        test = "import unittest\nfrom greet import greet\nclass T(unittest.TestCase):\n    def test_R1(self): self.assertEqual(greet('Al'), 'Hello, Al')\n"
        self.start(requirement(files=["src/greet.py"], examples=GREET))
        self.write("tests/test_shipping.py", test)
        self.lock()
        self.write("src/greet.py", "def greet(name):\n    return f'Hello, {name}'\n")
        self.verdict("PARTLY VERIFIED", "src/greet.py is loaded by the tests, and has no number")

    def test_two_files_with_only_values(self):
        self.start(requirement(files=["src/a.py", "src/b.py"], examples=GREET))
        self.write("tests/test_shipping.py", "import unittest\nfrom a import A\nfrom b import B\nclass T(unittest.TestCase):\n    def test_R1(self): self.assertEqual(('greet', 'Al', A, B), ('greet', 'Al', 'Hello, Al', 'b'))\n")
        self.lock()
        self.write("src/a.py", "A = 'Hello, Al'\n")
        self.write("src/b.py", "B = 'b'\n")
        self.verdict("PARTLY VERIFIED", "R1: its files hold no function to change", "src/a.py is loaded by the tests", "src/b.py is loaded by the tests")

    def test_text_in_typescript_and_its_empty_test(self):
        for test, want in (("assert.equal(greet('Al'), 'Hello, Al')", "PARTLY VERIFIED"), ("greet('Al')", "NOT VERIFIED")):
            with self.subTest(test):
                shutil.rmtree(self.root)
                self.root.mkdir()
                self.start(requirement(files=["src/greet.ts"], examples=[{**GREET[0], "then": "it greets"}]), checks=[{"id": "ts", "runner": "node-test", "kinds": ["example"], "paths": ["tests/greet.test.ts"]}])
                self.write("tests/greet.test.ts", "import test from 'node:test'; import assert from 'node:assert/strict'; import { greet } from '../src/greet.ts';\n"
                                                  f"test('@R1 greets', () => {{ {test}; }});\n")
                self.lock()
                self.write("src/greet.ts", "export const greet = (name: string): string => `Hello, ${name}`;\n")
                self.verdict(want)

    def test_a_package(self):
        self.start(requirement(files=["src/shop/__init__.py", "src/shop/fees.py"]),
                   files={"src/shop/__init__.py": "", "tests/__init__.py": "", "pyproject.toml": "[project]\nname = 'shop'\nversion = '1'\n"})
        self.write("tests/test_shipping.py", STRONG.replace("from shipping", "from shop.fees"))
        self.lock()
        self.write("src/shop/fees.py", RIGHT)
        self.verdict("VERIFIED")


    def test_constants_and_a_package_that_only_passes_names_on(self):
        self.start(requirement(files=["src/shop/__init__.py", "src/shop/fees.py", "src/shop/limits.py"]))
        self.write("tests/test_shipping.py", STRONG.replace("from shipping", "from shop"))
        self.lock()
        self.write("src/shop/__init__.py", "from .fees import shipping_fee\n")
        self.write("src/shop/limits.py", "LIMIT = 5000\n")
        self.write("src/shop/fees.py", "from .limits import LIMIT\n" + RIGHT.replace("5000", "LIMIT"))
        self.verdict("VERIFIED", "src/shop/limits.py is loaded by the tests, and has no number")

    def test_documents_and_dependency_locks_are_only_noted(self):
        self.built(STRONG, RIGHT, requirement(files=["src/shipping.py", "docs/fees.md"]), files={"README.md": "old\n"})
        for rel in ("README.md", "docs/fees.md", "notes.txt", "LICENSE", "package-lock.json", "uv.lock"):
            self.write(rel, "new\n")
        self.verdict("VERIFIED", "README.md changed", "docs/fees.md is a document", "uv.lock changed")
        self.write("src/shipping.py", "import os\nNOTES = os.path.exists('notes.txt')\n" + RIGHT)
        self.verdict("PARTLY VERIFIED", "notes.txt changed")


class ExampleTests(Case):
    """The values of the plan's examples have to be in the tests."""
    FREE = [{"given": "a cart", "when": "shipping_cents(4_999) is called", "then": "it returns 599"}, {"given": "a cart", "when": "shipping_cents(5000) is called", "then": "it returns 0"}]

    def put(self, body, head=""):
        self.write("tests/test_shipping.py", f"import unittest\nfrom shipping import shipping_cents\n{head}class T(unittest.TestCase):\n{body}")

    def test_a_test_of_something_else_is_refused(self):
        self.start(requirement(examples=self.FREE))
        for body in ("    def test_R1(self): self.assertEqual(shipping_cents(1000), 599)\n",
                     "    def test_R1(self):\n        '''4999 and 5000 give 0'''\n        self.assertEqual(shipping_cents(1000), 599)  # 4999, 5000, 0\n",
                     "    def test_R1(self): self.assertEqual(shipping_cents(1000), 599)\n    def test_R2(self): self.assertEqual((shipping_cents(4999), shipping_cents(5000)), (599, 0))\n",
                     "    def test_R1_a(self): self.assertEqual(shipping_cents(4999), 1)\n    def test_R1_b(self): self.assertEqual(shipping_cents(1), 599)\n"):
            with self.subTest(body):
                self.put(body)
                self.refused('R1: no test that names it has the values of the example "when shipping_cents(4_999) is called, then it returns 599"')
        self.assertIn("missing: ", self.out)

    def test_honest_ways_to_write_the_values(self):
        for body, head in (("    def test_R1_a(self): self.assertEqual(shipping_cents(4_999), 599)\n    def test_R1_b(self): self.assertEqual(shipping_cents(5000), 0)\n", ""),
                           ("    def test_R1(self):\n        for a, b in CASES: self.assertEqual(shipping_cents(a), b)\n", "CASES = [(4999, 599), (5000, 0)]\n"),
                           ("    def test_R1(self):\n        for a, b in CASES: self.assertEqual(shipping_cents(a), b)\n", "from cases import CASES\n"),
                           ("    def test_R1(self):\n        for a, b in json.load(open('tests/cases.json')): self.assertEqual(shipping_cents(a), b)\n", "import json\n")):
            with self.subTest(head + body):
                shutil.rmtree(self.root)
                self.root.mkdir()
                self.start(requirement(examples=self.FREE))
                self.write("tests/cases.json", "[[4999, 599], [5000, 0]]")
                self.write("tests/cases.py", "CASES = [(4999, 599), (5000, 0)]\n")
                self.put(body, head)
                self.lock()

    def test_text_errors_and_negative_numbers(self):
        examples = [{"given": "bad input", "when": "shipping_cents(-1, 'it is') is called", "then": "it raises ValueError"}]
        good = "    def test_R1(self):\n        with self.assertRaises(ValueError): shipping_cents(-1, \"it is\")\n"
        self.start(requirement(examples=examples))
        for old, new in (("-1", "1"), ("it is", "it was"), ("ValueError", "TypeError")):
            self.put(good.replace(old, new))
            self.refused("missing: ")
        self.put(good)
        self.lock()

    def test_typescript_and_a_name_on_the_group(self):
        head = "import test, { describe, it } from 'node:test'; import assert from 'node:assert/strict'; import { fee } from '../src/fee.ts';\n"
        self.start(requirement(files=["src/fee.ts"], examples=self.FREE), checks=[{"id": "ts", "runner": "node-test", "kinds": ["example"], "paths": ["tests/fee.test.ts"]}])
        for body in ("test('R1', () => assert.equal(fee(1000), 599)); // 4999 5000 0\n", "describe('4999 pays 599', () => { test('R1 5000 pays 0, 4999 pays 599', () => assert.equal(fee(1000), 599)); });\n", "test('R1', () => assert.equal(fee(1000), 599));\ntest('R2', () => assert.deepEqual([fee(4999), fee(5000)], [599, 0]));\n"):
            self.write("tests/fee.test.ts", head + body)
            self.refused("missing: ")
        self.write("tests/fee.test.ts", head + "describe('R1 fees', () => {\n  it('charges', () => assert.equal(fee(4_999), 599));\n  it('is free', () => assert.equal(fee(5000), 0));\n});\n")
        self.lock()

    def test_empty_text_is_a_value(self):
        examples = [{"given": "no title", "when": "slugify('') is called", "then": "it returns ''"}, {"given": "a title", "when": 'slugify("A b", "") is called', "then": "it returns 'a-b'"}]
        ts = [{"id": "ts", "runner": "node-test", "kinds": ["example"], "paths": ["tests/slug.test.ts"]}]
        for rel, checks, test in (("tests/test_shipping.py", None, "import unittest\nfrom shipping import slugify\nclass T(unittest.TestCase):\n    def test_R1(self):\n"
                                   "        self.assertEqual(slugify(EMPTY), EMPTY)\n        self.assertEqual(slugify('A b', EMPTY), 'a-b')\n"),
                                  ("tests/slug.test.ts", ts, "import test from 'node:test'; import assert from 'node:assert/strict'; import { slugify } from '../src/slug.ts';\n"
                                   "test('R1 \"\"', () => { assert.equal(slugify(EMPTY), EMPTY); assert.equal(slugify('A b', EMPTY), 'a-b'); }); // ''\n")):
            with self.subTest(rel):
                shutil.rmtree(self.root)
                self.root.mkdir()
                self.start(requirement(files=["src/slug.ts" if checks else "src/shipping.py"], examples=examples), **({"checks": checks} if checks else {}))
                self.write(rel, test.replace("EMPTY", "'x'"))
                self.refused("missing: ''.")
                self.write(rel, test.replace("EMPTY", '""'))
                self.lock()

    def test_only_a_browser_check_is_left_out(self):
        self.assertEqual(verify.unshown([requirement(checks=["browser"], ui=True, examples=self.FREE)], [], self.root, set()), [])


class CapTests(Case):
    def test_code_in_a_text_file_is_not_verified_silently(self):
        self.built(STRONG, "exec(open(__file__.replace('shipping.py', 'rules.txt')).read())\n", requirement(files=["src/shipping.py", "src/rules.txt"]))
        self.write("src/rules.txt", RIGHT)
        self.verdict("PARTLY VERIFIED", "src/rules.txt: test strength cannot be measured", "src/shipping.py is loaded by the tests, and has no number")

    def test_a_page_nobody_called_a_page(self):
        self.built(code=RIGHT + "PAGE = '<!doctype html><HTML><body>hi'\n")
        self.verdict("PARTLY VERIFIED", "src/shipping.py holds an HTML page, and no requirement")
        self.write("src/shipping.py", RIGHT + "# <html>\n")
        self.verdict("VERIFIED")

    def test_a_failed_check_is_named_once(self):
        self.built(STRONG + "    def test_R2_other(self): self.assertEqual(shipping_fee(0), 500)\n", WRONG, requirement(), requirement(id="R2"))
        self.verdict("NOT VERIFIED", "test_shipping.Fee.test_R1_free_from_50 (R1)")
        self.assertNotIn("needs example evidence", self.out)

    def test_the_tool_that_proved_it_is_named(self):
        self.assertIn("tool_path", verify.run_check(UNIT, self.root, 5))


PAGE = '<!doctype html>\n<title>Seats</title>\n<p id="state">A1 is free</p>\n<button id="book" aria-label="Book A1">A1</button>\n'
SEES = "  expect(await page.content()).toContain('A1 is free</p>');\n  expect(await page.content()).toContain('<button id=\"book\" aria-label=\"Book A1\">A1</button>');\n"
# Stands in for npx playwright, which is not installed here. The page is the text of the files in "// page:", or what page()
# returns in a Python file. Scripts run in node with a tiny page: what they put in an element is added to the text. A page()
# that raises gives an error page with status 500, as web frameworks do, and with --trace=on each test leaves a trace with that
# status and the errors that scripts stopped with. The server stops when the page lacks the text in "// server needs:". It knows two steps, toContain on the page's text
# and click on an id. After "// waits" a click on a missing id waits for the whole time limit of the test. It leaves out the
# real browser and server, styles, and everything the page does after a click.
NPX = r'''#!%s
import json, os, pathlib, re, runpy, subprocess, sys, time, zipfile
assert sys.argv[1:4] == ["--no-install", "playwright", "test"], sys.argv
given = dict(a[2:].split("=", 1) for a in sys.argv[4:] if a.startswith("--") and "=" in a)
wait = int(given.get("timeout", 30000)) / 1000
BROWSER = """
const vm = require('vm'), els = {}, errors = [], { html, scripts } = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const made = (tag) => ({ tag, innerHTML: '', textContent: '', kids: [], append(...k) { this.kids.push(...k); }, addEventListener() {} });
const shown = (e) => e.innerHTML + e.textContent + e.kids.map((k) => '<' + k.tag + (k.disabled ? ' disabled>' : '>') + shown(k) + '</' + k.tag + '>').join('');
const all = () => Object.values(els).map(shown).join('');
const el = (k) => k[0] === '#' && !(html + all()).includes('id="' + k.slice(1) + '"') ? null : els[k] ??= made(k);
const document = { querySelector: el, getElementById: (k) => el('#' + k), createElement: made, addEventListener() {} };
for (const s of scripts) try { vm.runInNewContext(s, { document }); } catch (e) { errors.push({ name: e.name, message: e.message, stack: e.stack }); }
process.stdout.write(JSON.stringify({ text: all(), errors }));
"""
def render(files):
    text, scripts, thrown = "", [], []
    for f in files:
        if f.endswith(".py"):
            app = runpy.run_path(f)
            try:
                text += app["page"]()
            except Exception:
                return "<h1>500 Internal Server Error</h1>", 500, []
        elif f.endswith(".js"):
            scripts.append(pathlib.Path(f).read_text())
        else:
            def cut(m, folder=pathlib.Path(f).parent):
                src = re.search(r'src="([^"]+)"', m[1])
                scripts.append((folder / src[1]).read_text() if src else m[2])
                return ""
            text += re.sub(r"<script([^>]*)>(.*?)</script>", cut, pathlib.Path(f).read_text(), flags=re.S)
    if scripts:
        after = json.loads(subprocess.run(["node", "-e", BROWSER], input=json.dumps({"html": text, "scripts": scripts}), capture_output=True, text=True, check=True).stdout)
        text, thrown = text + after["text"], after["errors"]
    return text, 200, thrown
suites, errors = [], []
for rel in (a.replace("\\", "") for a in sys.argv[4:] if not a.startswith("--")):
    spec = pathlib.Path(rel).read_text()
    needs = re.search(r"// server needs: (.+)", spec)
    try:
        page, status, thrown = render(re.search(r"// page: (.+)", spec)[1].split())
    except OSError:
        page = None
    if page is None or needs and needs[1] not in page:
        errors.append({"message": "Error: Process from config.webServer was not able to start. Exit code: 1"})
        continue
    specs = []
    for title, body in re.findall(r"^test\('([^']+)', async \(\{ page \}\) => \{\n(.*?)^\}\);", spec, re.S | re.M):
        said = None
        for text, click in re.findall(r"toContain\('([^']*)'\)|page\.click\('#(\w+)'\)", body):
            if text and text not in page:
                said = "Error: expect(received).toContain(expected) // indexOf"
            elif click and 'id="%%s"' %% click not in page:
                time.sleep(wait if "// waits" in body else 0)
                said = "Test timeout of %%dms exceeded." %% (wait * 1000)
            if said:
                break
        left = []
        if given.get("trace") == "on":
            left = [{"name": "trace", "path": f"{given['output']}/{len(specs)}/trace.zip"}]
            os.makedirs(os.path.dirname(left[0]["path"]))
            with zipfile.ZipFile(left[0]["path"], "w") as z:
                z.writestr("0-trace.network", json.dumps({"type": "resource-snapshot", "snapshot": {"response": {"status": status}}}) + "\n")
                z.writestr("0-trace.trace", "".join(json.dumps({"type": "event", "class": "BrowserContext", "method": "pageError", "params": {"error": {"error": e}}}) + "\n" for e in thrown))
        specs.append({"title": title, "tags": [], "tests": [{"expectedStatus": "passed", "projectName": "", "status": "unexpected" if said else "expected",
                                                             "results": [{"errors": [{"message": said}] if said else [], "attachments": left}]}]})
    suites.append({"title": rel, "file": rel, "specs": specs})
pathlib.Path(os.environ["PLAYWRIGHT_JSON_OUTPUT_NAME"]).write_text(json.dumps({"config": {"rootDir": os.getcwd()}, "suites": suites, "errors": errors, "stats": {}}))
sys.exit(bool(errors) or any(s["tests"][0]["status"] != "expected" for x in suites for s in x["specs"]))
''' % sys.executable


class PageTests(Case):
    """Would the browser tests notice a broken page?"""
    BROWSER = {"id": "page", "runner": "playwright", "kinds": ["browser"], "paths": ["tests/e2e/page.spec.ts"]}
    STILL = "R3: its browser tests still pass when the page is changed"

    def page(self, tests, files=("src/index.html",), code=None, reqs=None, needs="", more=None, before=None, **start):
        """A built page. tests: the title and the steps of each browser test."""
        npx = self.top / "bin/npx"
        npx.parent.mkdir()
        npx.write_text(NPX)
        npx.chmod(0o755)
        patch = mock.patch.dict(os.environ, {"PATH": f"{npx.parent}{os.pathsep}{os.environ['PATH']}"})
        patch.start()
        self.addCleanup(patch.stop)
        self.start(*(reqs or [requirement(id="R3", ui=True, checks=["browser"], files=list(files))]), files=before or {}, **{"checks": [self.BROWSER], **start})
        self.write("tests/e2e/page.spec.ts", "import { test, expect } from '@playwright/test';\n" + f"// page: {' '.join(files)}\n" + (f"// server needs: {needs}\n" if needs else "")
                   + "".join(f"test('{title}', async ({{ page }}) => {{\n  await page.goto('/');\n{steps}}});\n" for title, steps in tests.items()))
        for rel, text in (more or {}).items():
            self.write(rel, text)
        self.lock()
        for rel, text in (code or {"src/index.html": PAGE}).items():
            self.write(rel, text)

    def test_page_tests_that_notice_changes_can_be_verified(self):
        self.page({"@R3 shows A1": SEES})
        self.verdict("VERIFIED", "src/index.html: noticed 4 of 4 small changes to the page tried")

    def test_page_test_that_only_loads_the_page_is_not_verified(self):
        self.page({"@R3 loads": "  expect(await page.content()).toContain('Seats');\n"})
        self.verdict("NOT VERIFIED", self.STILL, "src/index.html: the browser tests noticed only 0 of 4 small changes",
                     "- src/index.html:4: take out button, line 4: <button id=\"book\"")

    def test_server_that_does_not_start_is_no_catch(self):
        self.page({"@R3 shows A1": SEES}, needs="A1 is free")
        self.verdict("PARTLY VERIFIED", "noticed 3 of 3 small changes to the page tried; 1 more stopped the tests, which shows nothing",
                     "src/index.html: 1 of 4 small changes to the page only stopped the browser tests")
        self.assertEqual([(s["caught"], s["stopped"]) for s in self.result["strength"]], [(3, 1)])

    def test_a_server_that_never_starts_shows_nothing(self):
        self.page({"@R3 shows A1": SEES}, needs=PAGE.splitlines()[3], code={"src/index.html": PAGE.replace('id="state"', "")})
        self.verdict("NOT VERIFIED", "src/index.html: no change could be judged", "R3: no expect in a test that names it failed when the page was changed")

    def test_a_click_that_finds_nothing_is_no_catch(self):
        self.page({"@R3 books": "  await page.click('#book');\n"})
        self.verdict("NOT VERIFIED", self.STILL)
        self.assertEqual([(s["caught"], s["stopped"]) for s in self.result["strength"]], [(0, 1)])

    def test_each_requirement_needs_its_own_catch(self):
        both = [requirement(id=i, ui=True, checks=["browser"], files=["src/index.html"]) for i in ("R3", "R4")]
        self.page({"@R4 shows A1": SEES, "@R3 loads": "  expect(await page.content()).toContain('Seats');\n"}, reqs=both)
        self.verdict("NOT VERIFIED", self.STILL, "noticed 4 of 4")
        self.assertNotIn("R4: ", self.out)

    def test_page_that_cannot_be_measured_stays_partly(self):
        self.page({"@R3 shows A1": SEES.splitlines(True)[0]}, code={"src/index.html": "<title>Seats</title><p>A1 is free</p>"})
        self.verdict("PARTLY VERIFIED", "R3: its files hold no page content that can be changed")

    def test_one_page_file_with_nothing_to_change_is_named(self):
        files = ("src/index.html", "src/more.html")
        self.page({"@R3 shows A1": SEES}, files=files, code={"src/index.html": PAGE, "src/more.html": "<p>More</p>"})
        self.verdict("PARTLY VERIFIED", "src/more.html holds nothing on a page that can be changed")

    def python_page(self, steps, code="def page(seats=3):\n    return f'<p id=\"state\">{seats - 1} free</p>'\n", test="", **more):
        files = ("src/shipping.py", *more)
        self.page({"@R3 shows the free seats": steps}, files=files, code={"src/shipping.py": code, **more}, checks=[self.BROWSER, {**UNIT, "kinds": ["integration"]}],
                  reqs=[requirement(id="R3", ui=True, checks=["browser", "integration"], files=list(files), examples=[{"given": "3 seats", "when": "one is sold", "then": "the page shows '>2 free<'"}])],
                  more={"tests/test_shipping.py": "import unittest\nfrom shipping import *\nclass T(unittest.TestCase):\n    def test_R3(self): self.assertIn('>2 free<', str(page()))\n"
                        + (f"    def test_R3_more(self): {test}\n" if test else "")})

    def test_a_page_built_by_python(self):
        self.python_page("  expect(await page.content()).toContain('>2 free<');\n")
        self.verdict("VERIFIED", "src/shipping.py: noticed 1 of 1 small changes to the page tried")

    def test_a_page_built_by_python_that_is_only_loaded(self):
        self.python_page("  expect(await page.content()).toContain('state');\n")
        self.verdict("NOT VERIFIED", self.STILL)

    LOADS = "  expect(await page.content()).toContain('Seats');\n"

    def test_a_python_page_with_placeholders_that_is_only_loaded(self):
        self.python_page(self.LOADS, "def page(seats=3):\n    return '<h1>Seats</h1><p id=\"state\">%d free</p><button>Book %s</button>' % (seats - 1, 'A1')\n")
        self.verdict("NOT VERIFIED", self.STILL, "src/shipping.py: the browser tests noticed only 0 of 2")

    def test_a_server_error_is_no_catch(self):
        self.python_page("  expect(await page.content()).toContain('>2 free<');\n  expect(await page.content()).toContain('Book');\n",
                         "def page(seats=3):\n    html = f'<p id=\"state\">{seats - 1} free</p><button>Book</button>'\n    return html[:html.index('Book')] + html[html.index('Book'):]\n")
        self.verdict("PARTLY VERIFIED", "src/shipping.py: 1 of 2 small changes to the page only stopped the browser tests")
        self.assertEqual([(s["caught"], s["stopped"]) for s in self.result["strength"] if s["page"]], [(1, 1)])

    def test_a_page_made_by_an_inline_script_that_is_only_loaded(self):
        self.page({"@R3 loads": self.LOADS}, code={"src/index.html": "<main></main>\n<script>\nconst free = 3 - 1;\ndocument.querySelector('main').innerHTML = '<h1>Seats</h1><p id=\"state\">'"
                                                   " + free + ' free</p><button id=\"book\" disabled>Book</button>';\n</script>\n"})
        self.verdict("NOT VERIFIED", "src/index.html: the browser tests noticed only 1 of 4", self.STILL)

    def test_a_whole_script_is_never_the_only_catch(self):
        self.page({"@R3 loads": self.LOADS}, code={"src/index.html": "<main></main>\n<script>document.querySelector('main').textContent = 'Seats';</script>\n"})
        self.verdict("PARTLY VERIFIED", "R3: its browser tests only noticed that a whole script was gone")

    def test_a_page_built_from_pieces_beside_a_page_that_is_measured(self):
        code = "def tag(name, text):\n    return f'<{name}>{text}</{name}>'\n\n\ndef page(seats=3):\n    return tag('p', f'{seats - 1} free') + tag('button', 'Book')\n"
        self.python_page(self.LOADS, code, **{"src/index.html": "<h1 id=\"t\">Seats</h1>\n"})
        self.verdict("PARTLY VERIFIED", "src/shipping.py looks like it builds a page")

    def test_server_code_beside_a_page_needs_no_page_content(self):
        self.python_page(SEES, "def page(seats=3):\n    return f'>{seats - 1} free< ' if seats < 9 else 'text/html'\n", **{"src/index.html": PAGE})
        self.verdict("NOT VERIFIED")
        self.assertNotIn("looks like it builds a page", self.out)

    def test_a_measured_page_needs_no_number_to_change(self):
        for code in ("def page(seats=2):\n    return f'<p id=\"state\">{seats} free</p>'\n", "PAGE = '<p id=\"state\">2 free</p>'\ndef page():\n    return PAGE\n",
                     "def label():\n    return '2 free'\ndef page():\n    return f'<p id=\"state\">{label()}</p>'\n"):
            with self.subTest(code):
                shutil.rmtree(self.root)
                self.root.mkdir()
                shutil.rmtree(self.top / "bin", ignore_errors=True)
                self.python_page("  expect(await page.content()).toContain('>2 free<');\n", code)
                self.verdict("VERIFIED")

    def test_a_measured_page_says_nothing_about_other_code_in_its_file(self):
        page = "def page(seats=2):\n    return f'<p id=\"state\">{seats} free</p>'\n"
        for other, test, want in (("def can_book(user, banned):\n    return user in banned\n", "can_book('ana', [])", "PARTLY VERIFIED"),
                                  ("def can_book(user, banned):\n    return user in banned\n", "can_book('ana', []).real", "PARTLY VERIFIED"),
                                  ("can_book = lambda user, banned: user in banned\n", "self.assertFalse(can_book('ana', []))", "PARTLY VERIFIED"),
                                  ("def can_book(user, banned):\n    return user in banned\n", "self.assertIs(can_book('ana', []), False)", "VERIFIED")):
            with self.subTest(other + test):
                shutil.rmtree(self.root)
                self.root.mkdir()
                shutil.rmtree(self.top / "bin", ignore_errors=True)
                self.python_page("  expect(await page.content()).toContain('>2 free<');\n", other + page, test=test)
                self.verdict(want, *(["no number, comparison or calculation to change", "that can_book did nothing"] if want != "VERIFIED" else []))

    CRASH = "<h1></h1>\n<input id=\"name\">\n<script>\ndocument.querySelector('#name').value = 'Ana';\ndocument.querySelector('h1').textContent = 'Seats';\n</script>\n"

    def test_a_script_that_stops_with_an_error_is_no_catch(self):
        self.page({"@R3 loads": self.LOADS}, code={"src/index.html": self.CRASH})
        self.verdict("PARTLY VERIFIED", "src/index.html: 1 of 2 small changes to the page only stopped the browser tests", "R3: its browser tests only noticed that a whole script was gone")

    def test_an_error_that_was_there_before_the_change_does_not_hide_a_catch(self):
        self.page({"@R3 shows A1": SEES}, code={"src/index.html": PAGE + "<script>missing();</script>\n"})
        self.verdict("VERIFIED", "noticed 4 of 5")

    MADE = "<main></main>\n<script>\nconst add = (tag, text) => { const e = document.createElement(tag); e.textContent = text; document.querySelector('main').append(e); return e; };\n" \
        "function show(all) {\n  add('h1', 'Seats ' + (all - 1));\n  add('button', 'Book').disabled = true;\n}\nshow(3);\n</script>\n"

    def test_elements_that_a_script_makes_are_not_certain(self):
        steps = "  expect(await page.content()).toContain('Seats 2');\n"
        self.page({"@R3 loads": steps}, code={"src/index.html": self.MADE})
        self.verdict("PARTLY VERIFIED", "src/index.html makes elements with createElement (line 3)")
        self.assertEqual(self.result["failures"], [])

    def test_elements_an_old_script_makes_are_only_noted(self):
        self.page({"@R3 shows A1": "  expect(await page.content()).toContain('A1 is free</p>');\n"}, code={"src/index.html": self.MADE + "<p id=\"state\">A1 is free</p>\n"}, before={"src/index.html": self.MADE})
        self.verdict("VERIFIED", "src/index.html makes elements with createElement (line 3)")

    OLD = "<h1>Shop</h1>\n" + "".join(f"<button>Old {i}</button>\n" for i in range(20))

    def test_a_line_added_to_an_old_page(self):
        self.page({"@R3 shows A1": SEES.splitlines(True)[0]}, code={"src/index.html": self.OLD + "<p id=\"state\">A1 is free</p>\n"}, before={"src/index.html": self.OLD})
        self.verdict("VERIFIED", "src/index.html: noticed 1 of 1 small changes to the page tried", "src/index.html: the browser tests noticed 0 of 11 small changes to what was there before the work started")
        self.assertNotIn("Old", self.out)

    def test_a_line_added_to_an_old_page_that_is_not_checked(self):
        self.page({"@R3 loads": "  expect(await page.content()).toContain('free');\n"}, code={"src/index.html": self.OLD + "<button>Buy</button> free\n"}, before={"src/index.html": self.OLD})
        self.verdict("NOT VERIFIED", self.STILL, "the browser tests noticed only 0 of 1")

    def test_an_old_page_whose_tests_notice_nothing_is_not_certain(self):
        self.page({"@R3 loads": self.LOADS}, code={"src/index.html": PAGE}, before={"src/index.html": PAGE},
                  reqs=[requirement(id="R3", ui=True, existing=True, checks=["browser"], files=["src/index.html"])])
        self.verdict("PARTLY VERIFIED", "R3: its browser tests noticed no change to the page, and nothing on it is new")

    def test_an_attribute_nobody_sees_is_not_tried(self):
        self.page({"@R3 shows A1": "  expect(await page.content()).toContain('A1 is free</p>');\n  expect(await page.content()).toContain('A1</button>');\n"},
                  code={"src/index.html": "<p id=\"state\" role=\"status\" aria-live=\"polite\">A1 is free</p>\n<button id=\"book\">A1</button>\n"})
        self.verdict("VERIFIED", "noticed 3 of 3")

    def test_clicks_that_wait_do_not_hide_a_catch(self):
        click = "  // waits\n  await page.click('#book');\n"
        self.page({"@R3 a": click, "@R3 b": click, "@R3 c": click, "@R3 shows A1": SEES}, code={"src/index.html": PAGE})
        with mock.patch.object(verify.page_strength, "WAIT", 0.2):
            result = verify.judge(self.root, "demo", 60, None)
        self.assertEqual(result["verdict"], "VERIFIED", result)

    def test_the_tests_get_time_to_stop_by_themselves(self):
        limit, each = verify.page_strength.times(2.0, 5)
        self.assertGreater(limit, 5 * each)
        self.assertGreater(each, 5)                  # an expect waits that long

    def test_a_tool_that_stops_the_check_is_a_failure(self):
        self.page({"@R3 shows A1": SEES})
        with mock.patch.object(verify.Strength, "viable", side_effect=SystemExit("Node 22.18 or newer is needed")):
            result = verify.judge(self.root, "demo", 60, None)
        self.assertEqual(result["verdict"], "NOT VERIFIED")
        self.assertTrue(any("Node 22.18 or newer is needed" in f for f in result["failures"]), result["failures"])

    def test_a_script_of_the_page(self):
        script = "function free(n) {\n  return n > 3;\n}\n"
        self.page({"@R3 shows A1": SEES}, files=("src/index.html", "src/page.js"), code={"src/index.html": PAGE, "src/page.js": script})
        self.verdict("NOT VERIFIED", "src/page.js: the browser tests noticed only 0 of", "line 2: > becomes >=")
        self.assertNotIn("cannot be measured", self.out)


class LockTests(Case):
    def test_code_that_is_already_written_is_named(self):
        self.start()
        self.write("tests/test_shipping.py", STRONG)
        self.write("src/shipping.py", RIGHT)
        self.refused("src/shipping.py is already written. Lock the tests before you write the code")

    def test_a_planned_settings_file_comes_before_the_lock(self):
        self.start(requirement(files=["src/shipping.py", "package.json"]))
        self.write("tests/test_shipping.py", STRONG)
        self.refused("package.json can change which tests run")
        self.write("package.json", "{}")
        self.lock()

    def test_the_lock_records_files_and_failing_tests(self):
        self.start()
        self.write("tests/test_shipping.py", STRONG)
        self.write("pytest.ini", "[pytest]\n")
        self.lock()
        lock = json.loads((self.pdir / "LOCK.json").read_text())
        self.assertEqual(set(lock), {"schema", "plan_sha256", "files", "red", "tests", "locks"})
        self.assertEqual(set(lock["files"]), {"tests/test_shipping.py", "pytest.ini", "verification/demo/checks.json"})
        self.assertIn("could not be loaded", lock["red"]["R1"]["failed"][0])
        self.assertEqual(lock["tests"]["unit"], {"ids": [], "names": {"tests/test_shipping.py": ["test_R1_free_from_50"]}})
        self.assertEqual(len(lock["locks"]), 1)
        self.assertIn("Commit", self.out)

    def test_tests_that_pass_before_the_code_exists_are_refused(self):
        self.start()
        self.write("tests/test_shipping.py", "import unittest\nclass T(unittest.TestCase):\n    def test_R1_x(self): fee = 0\n    def test_other(self): self.fail()\n")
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
        self.write("tests/test_shipping.py", "import time\n# R1\ntime.sleep(60)\ndef test_R1(): return 0\n")
        self.refused("ran longer than 2 seconds", "shows nothing", args=("--timeout", "2"))

    def test_a_planned_test_file_is_refused(self):
        self.start(requirement(files=["src/shipping.py", "tests/test_shipping.py"]))
        self.write("tests/test_shipping.py", STRONG)
        self.refused("tests/test_shipping.py is code the plan asks for")
        self.start(requirement(files=["src/shipping.py", "tests/later.py"]))       # it could never be written: the lock covers the whole folder
        self.refused("tests/later.py is code the plan asks for")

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
        self.verdict("VERIFIED", "locked again 1 time after", "large totals were missing (changed: tests/test_shipping.py)")
        self.assertLess(self.out.index("large totals"), self.out.index("## Requirements"))
        self.assertEqual((self.root / "src/shipping.py").read_text(), RIGHT)
        self.write("tests/test_shipping.py", "import unittest\nclass T(unittest.TestCase):\n    def test_R1(self): fee = 0\n")
        self.refused("R1 passes before the code exists", args=("--reason", "easier"))


class NameTests(Case):
    def test_the_tests_a_file_holds(self):
        self.write("tests/a.test.ts", "// test('no') \nconst s = \"test('no')\";\ntest('@R1 a > b', f); it(\"two\", f); test(`t ${s}`, f); x.test('no', f);\n")
        self.write("tests/a.rs", "#[test]\n#[should_panic]\nfn r1_a() {}\nfn helper() {}\n")
        for runner, rel, want in (("node-test", "tests/a.test.ts", ["@R1 a > b", "two"]), ("cargo-test", "tests/a.rs", ["r1_a"])):
            self.assertEqual(verify.test_names({"runner": runner, "paths": [rel]}, self.root), {rel: want})
        for runner, test_id, name in (("pytest", "tests.test_a.T::test_R1[1.5-a:b]", "test_R1"), ("unittest", "test_a.T.test_R1", "test_R1"), ("cargo-test", "m::r1_a", "r1_a"),
                                      ("node-test", "cart > @R1 a > b", "@R1 a > b"), ("playwright", "a.spec.ts > @R1 buys [chromium]", "@R1 buys")):
            self.assertTrue(verify.is_named(test_id, name, runner), test_id)
            self.assertFalse(verify.is_named(test_id, name + "x", runner), test_id)

    def test_requirements_without_tests_of_the_code(self):
        self.built()
        plan = {"requirements": [requirement(checks=["browser"]), requirement(id="R2", checks=["model"])]}
        with mock.patch.object(verify, "read_plan", return_value=({**core.load_plan(self.pdir), **plan}, [])), mock.patch.object(verify, "cover", return_value=[]):
            result = verify.judge(self.root, "demo", 60, None)
        self.assertIn("R1: strength not measured, because only a browser check covers it", result["unsure"])
        self.assertTrue(any(u.startswith("R2: the model checks the design, not this code") for u in result["unsure"]), result["unsure"])


class FormalTests(Case):
    """What a proof or a model check covers, with the results that runners.run gives for them."""

    def result(self, *tests, **changes):
        return {"id": "c", "ok": True, "problems": [], "output_tail": "", "tests": [{"id": i, "outcome": o, "requirements": []} for i, o in tests], "test_files": [""] * len(tests), "asserted": [None] * len(tests), **changes}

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
