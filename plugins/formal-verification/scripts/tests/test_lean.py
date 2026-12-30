#!/usr/bin/env python3
"""Tests for changed tests: each one belongs to a requirement, and locking them again loses no catch."""
from __future__ import annotations

import pathlib
import sys
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import approve  # noqa: E402
import lean  # noqa: E402
import plan as core  # noqa: E402
import test_verify  # noqa: E402
from test_verify import APPROVERS, RIGHT, SEES, STRONG, UNIT, requirement  # noqa: E402

LESS = STRONG.replace("(5000, 0), ", "")
MORE = STRONG + "    def test_R1_again(self): self.assertEqual(shipping_fee(5000), 0)\n"
LOST = "line 2: >= becomes >"


class LostTests(unittest.TestCase):
    def test_changes_only_the_old_tests_noticed(self):
        a, b = {"file": "a.py", "line": 2, "change": "line 2: 1 becomes 2"}, {"file": "a.py", "line": 3, "change": "line 3: < becomes <="}
        self.assertEqual(lean.lost([a, b], [b]), [a])
        self.assertEqual(lean.lost([a], [a, b]), [])
        self.assertEqual(lean.lost([], [a]), [])

    def test_two_places_on_one_line_are_two_changes(self):
        first, second = ({"file": "a.py", "line": 2, "change": "line 2: 1 becomes 2", "at": at} for at in (10, 20))
        self.assertEqual(lean.lost([second], [first]), [second])

    def test_tests_that_name_no_requirement_of_the_plan(self):
        tests = [{"id": i, "requirements": r} for i, r in (("test_R1_a", ["R1"]), ("test_b", []), ("test_R9_c", ["R9"]))]
        results = [{"runner": "unittest", "tests": tests}, {"runner": "tlc", "tests": [{"id": "Cart.tla", "requirements": []}]}]
        self.assertEqual(lean.untraced({"requirements": [{"id": "R1"}]}, results), ["test_b", "test_R9_c"])


class RelockTests(test_verify.Case):
    ci = test_verify.RunTests.ci

    def again(self, tests, reason="tidy", rel="tests/test_shipping.py"):
        self.write(rel, tests)
        self.lock("--reason", reason)

    def test_test_without_a_requirement_is_named(self):
        self.built(STRONG + "    def test_other(self): self.assertEqual(shipping_fee(1), 500)\n")
        self.verdict("VERIFIED", "test_shipping.Fee.test_other names no requirement of the plan")

    def test_relock_that_drops_a_catch_is_not_verified(self):
        self.built()
        self.again(LESS)
        self.verdict("NOT VERIFIED", "the tests locked on", "noticed 2 small changes that today's do not", "- src/shipping.py:2: shipping_fee, " + LOST)
        self.assertEqual([x["change"] for x in self.result["lost"]], ["shipping_fee, " + LOST, "shipping_fee, line 2: 5000 becomes 5001"])
        self.assertEqual(set(self.result["lost"][0]), {"file", "line", "change", "source"})

    def test_a_lost_catch_counts_when_enough_others_are_left(self):
        code = "def shipping_fee(total):\n    if total < 0 or total > 90000:\n        return 7\n    if total > 70000:\n        return 9\n    return 0 if total >= 5000 else 500\n"
        cases = "((-1, 7), (90001, 7), (90000, 9), (70001, 9), (70000, 0), (0, 500), (4999, 500), (5000, 0), (5001, 0))"
        whole = STRONG.replace("((0, 500), (4999, 500), (5000, 0), (5001, 0))", cases)
        self.built(whole, code)
        self.verdict("VERIFIED")
        self.again(whole.replace("(90000, 9), ", ""))
        self.verdict("NOT VERIFIED", "line 2: > becomes >=")
        self.assertEqual([f for f in self.result["failures"] if "today's do not" not in f], [])

    def test_relock_that_keeps_every_catch_is_verified(self):
        self.built(MORE)
        self.again(STRONG)
        self.verdict("VERIFIED", "locked again 1 time")
        self.assertEqual(self.result["lost"], [])

    def test_small_steps_do_not_hide_a_loss(self):
        self.built()
        self.again(LESS)
        self.again(LESS + "\n", "a line")
        self.verdict("NOT VERIFIED", LOST, "today's do not")
        self.again(STRONG, "back")
        self.verdict("VERIFIED")

    def test_a_check_taken_out_of_the_list(self):
        exact = STRONG.replace("test_R1_free_from_50", "test_R1_exact")
        both = {**UNIT, "paths": ["tests/test_shipping.py", "tests/test_exact.py"]}
        self.start(checks=[both])
        self.write("tests/test_shipping.py", LESS)
        self.write("tests/test_exact.py", exact)
        self.lock()
        self.write("src/shipping.py", RIGHT)
        self.checks(UNIT)
        self.lock("--reason", "fewer")
        self.verdict("NOT VERIFIED", LOST, "today's do not")

    def test_a_branch_no_test_runs_any_more(self):
        code = "def shipping_fee(total):\n    if total == 7000:\n        return 999\n    return 0 if total >= 5000 else 500\n"
        self.built(STRONG.replace("(5001, 0)", "(5001, 0), (7000, 999)"), code)
        self.again(STRONG)
        self.verdict("NOT VERIFIED", "no test runs line 3", "line 3: 999 becomes 1000")

    def test_text_that_is_not_checked_any_more(self):
        tests = STRONG.replace("import shipping_fee", "import label, shipping_fee") + "    def test_R1_label(self): self.assertEqual(label(), 'Free')\n"
        self.built(tests, RIGHT + "\ndef label():\n    return 'Free'\n")
        self.verdict("VERIFIED")
        self.again(tests.replace("self.assertEqual(label(), 'Free')", "label()"))
        self.verdict("NOT VERIFIED", "src/shipping.py: line 4: take out what label does")

    def test_relock_after_a_new_plan_is_not_compared(self):
        self.built()
        data = core.load_plan(self.pdir)
        data["requirements"][0]["statement"] = "Orders over 50 ship free"
        core.save_plan(self.pdir, data)
        self.approve()
        self.again(MORE.replace("shipping_fee(5000), 0", "shipping_fee(6000), 0"), "a new plan")
        self.verdict("VERIFIED", "for another version of the plan, so they were not compared")
        self.assertIn("another version", " ".join(self.result["notes"]))

    def test_old_tests_that_fail_on_the_code_are_not_compared(self):
        self.built(STRONG.replace("(5000, 0)", "(5000, 500)"))
        self.again(STRONG, "50 itself ships free")
        self.verdict("PARTLY VERIFIED", "test_R1_free_from_50", "A person must read the reason", "50 itself ships free")
        self.assertEqual(self.result["lost"], [])

    def test_the_other_old_tests_are_still_compared(self):
        self.built(MORE + "    def test_R1_wrong(self): self.assertEqual(shipping_fee(1), 0)\n")
        self.again(LESS, "one was wrong")
        self.verdict("NOT VERIFIED", "test_R1_wrong", "A person must read the reason", LOST)

    def test_a_lock_that_was_never_committed_is_not_certain(self):
        self.start()
        self.write("tests/test_shipping.py", STRONG)
        self.assertEqual(self.verify("lock"), 0, self.out)
        self.again(LESS)
        self.write("src/shipping.py", RIGHT)
        self.again(STRONG, "back")
        self.verdict("PARTLY VERIFIED", "Git has no commit with the tests that were locked on")

    def test_old_tests_git_cannot_give_are_not_certain(self):
        self.start()
        self.write("tests/test_shipping.py", STRONG)
        self.assertEqual(self.verify("lock"), 0, self.out)
        self.git("add", "verification")
        self.git("commit", "-q", "-m", "only the lock")
        self.again(MORE)
        self.write("src/shipping.py", RIGHT)
        self.verdict("PARTLY VERIFIED", "tests/test_shipping.py cannot be read from git")

    def test_a_new_helper_does_not_reach_the_old_tests(self):
        self.built()
        self.write("tests/shipping.py", "from importlib import util\nimport pathlib\nspec = util.spec_from_file_location('real', pathlib.Path(__file__).parents[1] / 'src/shipping.py')\n"
                   "real = util.module_from_spec(spec)\nspec.loader.exec_module(real)\nshipping_fee = lambda t: 0 if t == 5000 else real.shipping_fee(t)\n")
        self.lock("--reason", "a helper")
        self.verdict("NOT VERIFIED", LOST, "today's do not")

    def judge(self, **limits):
        with mock.patch.multiple(test_verify.verify, **limits):
            return test_verify.verify.judge(self.root, "demo", 60, None)

    def test_a_lost_catch_over_the_limit_is_named(self):
        self.built()
        self.again(LESS)
        result = self.judge(MOST=1)
        self.assertEqual([(s["tried"], s["caught"]) for s in result["strength"]], [(1, 1)])
        self.assertIn("shipping_fee, " + LOST, [x["change"] for x in result["lost"]])
        self.assertEqual(result["verdict"], "NOT VERIFIED")

    def test_changes_that_are_still_untried_are_not_certain(self):
        self.built(MORE)
        self.again(STRONG)
        self.assertEqual(self.judge(MOST=1)["verdict"], "VERIFIED")
        result = self.judge(MOST=1, MOST_AGAIN=1)
        self.assertEqual(result["verdict"], "PARTLY VERIFIED")
        self.assertTrue(any("3 more small changes were not tried" in u for u in result["unsure"]), result["unsure"])

    def test_a_dropped_check_of_a_text_beside_a_number(self):
        code = "def shipping_fee(total):\n    if total >= 5000:\n        return 0, 'Free delivery'\n    return 500, 'Standard delivery'\n"
        tests = STRONG.replace("(0, 500), (4999, 500), (5000, 0), (5001, 0)", "(0, S), (4999, S), (5000, F), (5001, F)").replace("class Fee", "S, F = (500, 'Standard delivery'), (0, 'Free delivery')\nclass Fee")
        self.built(tests, code)
        self.again(tests + "\n", "a line")
        self.verdict("VERIFIED")
        self.again(tests.replace("shipping_fee(total), fee)", "shipping_fee(total)[0], fee[0])"))
        self.verdict("NOT VERIFIED", "line 3: 'Free delivery' becomes \"\"", "line 4: 'Standard delivery' becomes \"\"")
        self.assertEqual(len(self.result["lost"]), 2)

    def test_a_dropped_check_of_a_text_in_typescript(self):
        test = "import test from 'node:test';\nimport assert from 'node:assert/strict';\nimport { fee } from '../src/fee.ts';\n" \
               "test('@R1', () => { for (const [t, f, s] of [[0, 500, 'Paid'], [4999, 500, 'Paid'], [5000, 0, 'Free'], [5001, 0, 'Free']]) assert.deepEqual(fee(t), [f, s]); });\n"
        self.start(requirement(files=["src/fee.ts", "src/limit.ts"]), checks=[{"id": "ts", "runner": "node-test", "kinds": ["example"], "paths": ["tests/fee.test.ts"]}])
        self.write("tests/fee.test.ts", test)
        self.lock()
        self.write("src/limit.ts", "export const limit = 5000;\n")
        self.write("src/fee.ts", "import { limit } from './limit.ts';\nexport function fee(t: number) {\n  return t >= limit ? [0, 'Free'] : [500, 'Paid'];\n}\n")
        self.again(test + "\n", rel="tests/fee.test.ts")
        self.verdict("VERIFIED")
        self.again(test.replace("fee(t), [f, s]", "fee(t)[0], f"), rel="tests/fee.test.ts")
        self.verdict("NOT VERIFIED", "line 3: 'Free' becomes \"\"", "line 3: 'Paid' becomes \"\"")
        self.assertEqual(len(self.result["lost"]), 2)

    def renamed(self, tests):
        """The plan folder gets another name, its lock is taken away, and other tests are locked as if they were the first."""
        self.commit()
        (self.root / "src/shipping.py").rename(self.top / "kept.py")
        self.git("mv", "verification/demo", "verification/other")
        (self.root / "verification/other/LOCK.json").unlink()
        self.write("tests/test_shipping.py", tests)
        self.pdir, self.name = self.root / "verification/other", "other"
        self.lock()
        (self.root / "src").mkdir(exist_ok=True)
        (self.top / "kept.py").rename(self.root / "src/shipping.py")

    def test_a_renamed_plan_folder_does_not_hide_a_loss(self):
        self.built(files=APPROVERS)
        self.renamed(LESS)
        self.verdict("NOT VERIFIED", LOST, "today's do not", "was locked before in verification/demo")
        self.ci(LOST, "today's do not")

    def test_a_renamed_plan_folder_with_the_same_tests(self):
        self.built()
        self.renamed(STRONG)
        self.verdict("VERIFIED")

    def test_a_merge_does_not_hide_a_stronger_lock(self):
        self.built(LESS)
        self.commit()
        self.git("checkout", "-q", "-b", "strong")
        self.again(STRONG)
        self.git("checkout", "-q", "-b", "weak", "HEAD~1")
        self.again(LESS + "\n")
        self.git("merge", "-q", "-s", "ours", "-m", "merge", "strong")
        self.verdict("NOT VERIFIED", LOST, "today's do not")

    def two(self, r1, r2):
        both = "import unittest\nfrom shipping import shipping_fee, refund\nclass T(unittest.TestCase):\n    def test_R1(self): self.assertEqual([shipping_fee(t) for t in %s], %s)\n" \
               "    def test_R2(self): self.assertEqual([refund(t) for t in %s], %s)\n"
        return both % (r1, [0 if t >= 5000 else 500 for t in r1], r2, [0 if t > 30 else 9 for t in r2])

    def test_a_new_plan_still_compares_what_it_did_not_change(self):
        whole = [0, 4999, 5000, 5001], [0, 30, 31]
        self.built(self.two(*whole), RIGHT + "\ndef refund(days):\n    return 0 if days > 30 else 9\n", requirement(), requirement(id="R2", statement="No refund after 30 days"))
        data = core.load_plan(self.pdir)
        data["requirements"][0]["statement"] = "Orders of 50 or more ship free."
        core.save_plan(self.pdir, data)
        self.approve()
        self.again(self.two([0, 4999, 5001], whole[1]), "R1 changed")
        self.verdict("VERIFIED", "not compared with today's for R1, which changed")
        self.assertEqual(self.result["lost"], [])
        self.again(self.two(whole[0], [0, 31]), "R2 did not")
        self.verdict("NOT VERIFIED", "line 5: > becomes >=", "today's do not")
        self.assertEqual({x["line"] for x in self.result["lost"]}, {5})
        self.again(self.two(*whole), "back")
        self.verdict("VERIFIED")

    def accept(self, code=None):
        return approve.accept({"cwd": str(self.root), "command_args": f"demo {code or self.result['accept']['code']}"})

    def test_a_person_can_accept_a_corrected_test(self):
        self.built(STRONG.replace("(5000, 0)", "(5000, 500)"), files=APPROVERS)
        self.again(STRONG, "50 itself ships free")
        self.verdict("PARTLY VERIFIED", "## What a person can accept", "/formal-verification:formalize-accept demo ")
        self.assertIn(self.result["accept"]["code"], self.out)
        with self.assertRaises(approve.Refused):
            self.accept("00000000")
        self.verdict("PARTLY VERIFIED")
        self.assertIn("Ana accepted", self.accept())
        self.verdict("VERIFIED", "Ana accepted this on 20", "50 itself ships free")
        self.assertNotIn("What a person can accept", self.out)
        self.ci("did not pass both times")                             # CI does not see what was typed on this computer
        self.again(STRONG + "\n", "a line")
        self.verdict("PARTLY VERIFIED", "## What a person can accept")

    def test_the_list_shows_what_was_taken_out_of_an_old_test(self):
        code = "def shipping_fee(total):\n    if total > 90000:\n        return 9\n    return 0 if total >= 5000 else 500\n"
        def tests(cases, extra=""):
            return f"import unittest\nfrom shipping import shipping_fee\n{extra}class Fee(unittest.TestCase):\n    def test_R1_fees(self):\n        for total, fee in (\n{cases}        ):\n            self.assertEqual(shipping_fee(total), fee)\n" \
                   "    def test_R1_other(self): self.assertEqual(shipping_fee(1), 500)\n"
        good = "            (0, 500), (4999, 500), (5001, 0),\n"
        good += "            (90001, 9),\n"
        self.built(tests(good + "            (5000, 500),\n            (90000, 0), (89999, 0),\n", "BIG = 7\n"), code, files=APPROVERS)
        self.again(tests(good + "            (5000, 0),\n"), "50 itself ships free")
        self.verdict("PARTLY VERIFIED", "50 itself ships free", "test_shipping.Fee.test_R1_fees (tests/test_shipping.py):", "\n      -             (5000, 500),\n", "\n      -             (90000, 0), (89999, 0),\n",
                     "\n      +             (5000, 0),\n", "tests/test_shipping.py, outside its tests:", "\n      - BIG = 7\n")
        self.assertNotIn("(4999, 500)", self.out)
        point = self.result["accept"]["list"][0]
        self.assertIn("(90000, 0), (89999, 0)", point)
        self.accept()
        self.verdict("VERIFIED", "Ana accepted this on 20")
        self.assertNotIn("(90000, 0)", self.out)

    def test_the_list_shows_an_old_test_that_is_gone_and_data_that_changed(self):
        cases = "[[0, 500],\n [4999, 500],\n [5000, 500],\n [90000, 0]]\n"
        test = "import json, unittest\nfrom shipping import shipping_fee\nclass T(unittest.TestCase):\n    def test_R1_%s(self):\n        self.assertEqual(shipping_fee(6000), 0)\n" \
               "        for t, f in json.load(open('verification/demo/cases.json')): self.assertEqual(shipping_fee(t), f)\n"
        self.start()
        self.write("verification/demo/cases.json", cases)
        self.write("tests/test_shipping.py", test % "a")
        self.lock()
        self.write("src/shipping.py", RIGHT)
        self.write("verification/demo/cases.json", "[[0, 500],\n [4999, 500],\n [5000, 0]]\n")
        self.again(test % "b", "50 itself ships free")
        self.verdict("PARTLY VERIFIED", "\n      -     def test_R1_a(self):\n", "\n      -         self.assertEqual(shipping_fee(6000), 0)\n", "verification/demo/cases.json:", "\n      -  [90000, 0]]\n")

    def test_the_lines_of_a_test_in_typescript(self):
        old = "import test from 'node:test';\ntest('@R1 a', () => {\n  eq(fee(1), 2);\n  eq(fee(9), 3);\n});\ntest('@R1 b', () => {\n  eq(fee(5), 5);\n});\n"
        new = "import test from 'node:test';\ntest('@R1 a', () => {\n  eq(fee(1), 1);\n});\n"
        said = lean.taken_out({"t.test.ts": old.encode()}, {"t.test.ts": new}.get, [("@R1 a", "t.test.ts")], "c0")
        self.assertEqual(said, ["@R1 a (t.test.ts):", "-   eq(fee(1), 2);", "-   eq(fee(9), 3);", "+   eq(fee(1), 1);"])
        whole = lean.taken_out({"t.test.ts": old.encode()}, {"t.test.ts": new}.get, [("a name made while it runs", "t.test.ts")], "c0")
        self.assertIn("-   eq(fee(5), 5);", whole)

    def test_a_long_or_odd_change_stays_readable(self):
        old = "def test_R1_a():\n" + "".join(f"    assert f({i}) == {i}\n" for i in range(200)) + "    assert '\x1b[2J'\n"
        said = lean.taken_out({"t.py": old.encode()}, {"t.py": ""}.get, [("t::test_R1_a", "t.py")], "c0")
        self.assertEqual(len(said), 1 + lean.SHOWN + 1)
        self.assertIn("git diff c0 -- t.py", said[-1])
        wide = lean.taken_out({"c.json": b"[" + b"[1, 2], " * 200 + b"]"}, {"c.json": "[]"}.get, [("", "c.json")], "c0")
        self.assertTrue(len(wide[1]) < 600 and "git diff c0 -- c.json" in wide[-1], wide)
        self.assertNotIn("\x1b", "".join(lean.taken_out({"t.py": b"def test_a():\n    '\x1b[2J'\n"}, {}.get, [("t::test_a", "t.py")], "c0")))
        self.assertEqual(lean.taken_out({"t.py": b"def test_a(): pass\n"}, {"t.py": "def test_a(): pass\n"}.get, [("t::test_a", "t.py")], "c0"), ["t::test_a (t.py): the same as today"])

    def test_a_renamed_plan_folder_with_a_changed_requirement_is_noted(self):
        self.built()
        self.commit()
        data = core.load_plan(self.pdir)
        data["requirements"][0]["statement"] += "."
        core.save_plan(self.pdir, data)
        self.approve()
        self.renamed(LESS + "    def test_R1_five(self): self.assertEqual(shipping_fee(5000), 0)\n")
        self.verdict("VERIFIED", "locked in verification/demo", "not compared with today's")

    def test_a_plan_that_is_still_there_is_not_noted(self):
        old = {"plan_sha256": "q", "files": {"tests/a.py": "1"}, "locks": [{"at": "then", "reason": "first lock"}]}
        new = {"plan_sha256": "p", "files": {"tests/b.py": "1"}, "locks": [{"at": "now", "reason": "first lock"}]}
        for here, n in (({"other"}, 0), (set(), 1)):
            for plan in (None, {"requirements": []}):
                pick, look, notes = lean.earlier([("c", "other", old), ("d", "other", {**old, "files": {}})], new, "demo", {"requirements": [{"id": "R1"}]}, lambda *_: plan, here)
                self.assertEqual((pick, look, len(notes)), ([], [], n))

    def test_an_accepted_loss_does_not_cover_the_next_one(self):
        code = "def shipping_fee(total):\n    if total > 90000:\n        return 7\n    if total > 70000:\n        return 9\n    return 0 if total >= 5000 else 500\n"
        whole = STRONG.replace("(5001, 0))", "(5001, 0), (70000, 0), (70001, 9), (90000, 9), (90001, 7))")
        self.built(whole, code)
        self.again(whole.replace("(90000, 9), ", ""), "the plan does not say it")
        self.verdict("NOT VERIFIED", "line 2: > becomes >=", "the plan does not say it")
        first = self.result["accept"]["code"]
        self.accept()
        self.verdict("VERIFIED", "Ana accepted this on")
        self.assertTrue(self.result["lost"])
        self.write("src/shipping.py", code.replace("    if total > 90000", "\n    if total > 90000"))
        self.verdict("NOT VERIFIED", "today's do not")                 # the list is another one
        self.assertNotEqual(self.result["accept"]["code"], first)

    def test_data_beside_the_plan_comes_from_the_old_lock_too(self):
        cases = "[[0, 500], [4999, 500], [5000, 0], [5001, 0]]"
        test = "import json, unittest\nfrom shipping import shipping_fee\nclass T(unittest.TestCase):\n    def test_R1(self):\n        self.assertEqual(shipping_fee(6000), 0)\n" \
               "        for t, f in json.load(open('verification/demo/cases.json')): self.assertEqual(shipping_fee(t), f)\n"
        self.start()
        self.write("verification/demo/cases.json", cases)
        self.write("tests/test_shipping.py", test)
        self.lock()
        self.write("src/shipping.py", RIGHT)
        self.again(cases.replace("[5000, 0], ", ""), rel="verification/demo/cases.json")
        self.verdict("NOT VERIFIED", LOST, "today's do not")

    def test_ci_compares_from_the_history(self):
        self.built(files=APPROVERS)
        self.again(LESS)
        self.ci("today's do not", LOST)
        self.again(STRONG, "back")
        self.ci(want=0)

    def test_a_changed_model_is_not_certain(self):
        old = {"plan_sha256": "p", "files": {"tests/A.tla": "1", "setup.cfg": "1"}, "locks": [{"at": "then", "reason": "first lock"}]}
        new = {"plan_sha256": "p", "files": {"tests/A.tla": "2", "setup.cfg": "2"}, "locks": [*old["locks"], {"at": "now", "reason": "smaller"}]}
        pick, unsure, _ = lean.earlier([("c", "demo", old)], new, "demo", {"requirements": []}, None)
        self.assertEqual(pick, [("c", "demo", old, None)])
        self.assertEqual(len(unsure), 1)
        self.assertIn("tests/A.tla changed", unsure[0])
        self.assertNotIn("setup.cfg", unsure[0])

    page, BROWSER = test_verify.PageTests.page, test_verify.PageTests.BROWSER

    def test_a_page_catch_that_is_dropped(self):
        self.page({"@R3 shows A1": SEES})
        spec = (self.root / "tests/e2e/page.spec.ts").read_text()
        self.again(spec.replace(SEES, SEES.splitlines(True)[1]), rel="tests/e2e/page.spec.ts")
        self.verdict("NOT VERIFIED", "today's do not", "empty the text of p, line 3: A1 is free")
        self.assertEqual([x["line"] for x in self.result["lost"]], [3])

    def test_a_script_error_is_no_catch_of_the_old_tests_either(self):
        crash = test_verify.PageTests.CRASH
        self.page({"@R3 loads": "  expect(await page.content()).toContain('Seats');\n"}, code={"src/index.html": crash})
        self.again((self.root / "tests/e2e/page.spec.ts").read_text().replace("toContain('Seats')", "toContain('<h1>')"), rel="tests/e2e/page.spec.ts")
        self.verdict("NOT VERIFIED")
        self.assertEqual([x["change"][:15] for x in self.result["lost"]], ["take out script"])
        self.assertIn("only stopped at 1 small change", self.out)

    def test_a_server_error_is_no_catch_of_the_old_tests_either(self):
        code = "def page(seats=3):\n    html = f'<p id=\"state\">{seats - 1} free</p><button>Book</button>'\n    return html[:html.index('Book')] + html[html.index('Book'):]\n"
        seen = "  expect(await page.content()).toContain('>2 free<');\n"
        test_verify.PageTests.python_page(self, seen + "  expect(await page.content()).toContain('Book');\n", code)
        self.again((self.root / "tests/e2e/page.spec.ts").read_text().replace("toContain('Book')", "toContain('free')"), rel="tests/e2e/page.spec.ts")
        self.verdict("PARTLY VERIFIED")
        self.assertEqual(self.result["lost"], [])

    def test_old_tests_that_only_stop_are_not_certain(self):
        self.page({"@R3 shows A1": "  await page.click('#book');\n" + SEES.splitlines(True)[0]})
        self.again((self.root / "tests/e2e/page.spec.ts").read_text().replace("  await page.click('#book');\n", ""), rel="tests/e2e/page.spec.ts")
        self.verdict("NOT VERIFIED", "only stopped at 1 small change that today's do not notice")
        self.assertEqual(self.result["lost"], [])


if __name__ == "__main__":
    unittest.main()
