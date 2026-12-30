#!/usr/bin/env python3
"""Tests for changed tests: each one belongs to a requirement, and locking them again loses no catch."""
from __future__ import annotations

import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import lean  # noqa: E402
import plan as core  # noqa: E402
import test_verify  # noqa: E402
from test_verify import APPROVERS, RIGHT, SEES, STRONG, UNIT  # noqa: E402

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
        self.verdict("PARTLY VERIFIED", "git has no commit with the tests that were locked on")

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

    def test_ci_compares_from_the_history(self):
        self.built(files=APPROVERS)
        self.again(LESS)
        self.ci("today's do not", LOST)
        self.again(STRONG, "back")
        self.ci(want=0)

    def test_a_changed_model_is_not_certain(self):
        old = {"plan_sha256": "p", "files": {"tests/A.tla": "1", "setup.cfg": "1"}, "locks": [{"at": "then", "reason": "first lock"}]}
        new = {"plan_sha256": "p", "files": {"tests/A.tla": "2", "setup.cfg": "2"}, "locks": [*old["locks"], {"at": "now", "reason": "smaller"}]}
        self.assertEqual(lean.earlier([("c", old)], new)[0], [("c", old)])
        unsure = lean.earlier([("c", old)], new)[1]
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
