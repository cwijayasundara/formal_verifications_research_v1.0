#!/usr/bin/env python3
"""Tests for input limits in PLAN.json and the boundary cases generated from them."""
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import plan as core
from plan_inputs import cases, findings, warnings
from test_scripts import run as run_script


def requirement(rid="R1", inputs=None, **extra) -> dict:
    out = {"id": rid, "statement": "s", "disposition": "prove",
           "entrypoint": {"file": "src/a.py", "symbol": "f"}, "files": ["src/a.py"], **extra}
    if inputs is not None:
        out["inputs"] = inputs
    return out


def plan(**inputs) -> dict:
    return {"schema": "plan/v1", "name": "demo", "requirements": [requirement(inputs=inputs)], "approvals": []}


class CaseTests(unittest.TestCase):
    def test_values_are_limits_thresholds_and_neighbours(self):
        got = cases(plan(total={"min": 0, "at": [5000]}))["requirements"][0]
        self.assertEqual([c["total"] for c in got["accept"]], [0, 1, 4999, 5000, 5001])
        self.assertEqual(got["refuse"], [{"total": -1}])          # no max, so nothing above is refused

    def test_inputs_are_crossed(self):
        got = cases(plan(a={"min": 0, "max": 9}, b={"min": 0, "max": 1}))["requirements"][0]
        self.assertEqual(len(got["accept"]), 4 * 2)                # 0,1,8,9 by 0,1

    def test_the_last_input_varies_fastest_in_declared_order(self):
        got = cases(plan(b={"min": 0, "max": 1}, a={"min": 5, "max": 6}))["requirements"][0]
        self.assertEqual([list(c.items()) for c in got["accept"]],
                         [[("b", 0), ("a", 5)], [("b", 0), ("a", 6)], [("b", 1), ("a", 5)], [("b", 1), ("a", 6)]])

    def test_neighbours_outside_the_range_are_dropped(self):
        got = cases(plan(a={"min": 0, "max": 9, "at": [0, 9, 9]}))["requirements"][0]
        self.assertEqual([c["a"] for c in got["accept"]], [0, 1, 8, 9])
        self.assertEqual(got["refuse"], [{"a": -1}, {"a": 10}])

    def test_a_refused_case_holds_the_other_inputs_at_their_lowest_value(self):
        got = cases(plan(a={"max": 9}, b={"min": 3}, c={"at": [7]}))["requirements"][0]
        self.assertEqual(got["refuse"], [{"a": 10, "b": 3, "c": 6}, {"a": 8, "b": 2, "c": 6}])

    def test_large_integers_stay_exact(self):
        got = cases(plan(a={"max": 2 ** 64}))["requirements"][0]
        self.assertEqual(got["refuse"], [{"a": 2 ** 64 + 1}])

    def test_only_requirements_with_inputs_appear(self):
        data = plan(a={"min": 0})
        data["requirements"].append(requirement("R2"))
        got = cases(data)
        self.assertEqual((got["schema"], got["plan"]), ("boundaries/v1", "demo"))
        self.assertEqual([(r["id"], r["symbol"]) for r in got["requirements"]], [("R1", "f")])


class FindingTests(unittest.TestCase):
    def test_bad_limits_are_findings(self):
        self.assertIn("R1: input a has min above max", findings(plan(a={"min": 5, "max": 1})))
        self.assertIn("R1: input a has a threshold outside its range",
                      findings(plan(a={"min": 0, "max": 9, "at": [10]})))
        self.assertIn("R1: more than 1000 boundary cases",
                      findings(plan(**{k: {"min": 0, "max": 9} for k in "abcdef"})))

    def test_a_malformed_declaration_is_a_finding(self):
        for spec, message in (
                ({}, "R1: input a needs min, max or at"),
                ({"at": []}, "R1: input a needs min, max or at"),
                ({"min": 0, "step": 1}, "R1: input a has an unknown key step"),
                ({"min": True}, "R1: input a has a min that is not an integer"),
                ({"max": 1.5}, "R1: input a has a max that is not an integer"),
                ({"min": None}, "R1: input a has a min that is not an integer"),
                ({"at": 5}, "R1: input a has an at that is not a list of integers"),
                ({"at": [False]}, "R1: input a has an at that is not a list of integers"),
                (5, "R1: input a is not an object")):
            with self.subTest(spec=spec):
                self.assertEqual(findings(plan(a=spec)), [message])

    def test_an_empty_or_non_object_inputs_is_a_finding(self):
        self.assertEqual(findings(plan()), ["R1: inputs is empty"])
        for value in ([], "a", 3, False):
            with self.subTest(value=value):
                self.assertEqual(findings({"requirements": [requirement(inputs=value)]}),
                                 ["R1: inputs is not an object"])

    def test_a_malformed_plan_never_raises(self):
        for data in ({}, {"requirements": 5}, {"requirements": [1, None]},
                     {"requirements": [{"inputs": {"a": {"min": "x", "at": {}}}, "entrypoint": 4}]}):
            with self.subTest(data=data):
                findings(data), warnings(data), cases(data)

    def test_validate_reports_the_findings(self):
        self.assertIn("R1: input a has min above max", core.validate(plan(a={"min": 5, "max": 1})))


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pdir = pathlib.Path(self.tmp.name)
        self.file = self.pdir / "boundaries.json"
        self.write_plan(plan(a={"min": 0, "max": 9}))

    def tearDown(self):
        self.tmp.cleanup()

    def write_plan(self, data: dict) -> None:
        core.save_plan(self.pdir, data)

    def run_plan(self, *args: str):
        return run_script("plan.py", "--dir", str(self.pdir), *args)

    def test_the_written_file_passes_the_check_and_is_stable(self):
        self.assertEqual(self.run_plan("boundaries").returncode, 0)
        first = self.file.read_bytes()
        self.assertEqual(json.loads(first), cases(core.load_plan(self.pdir)))
        self.assertEqual(self.run_plan("boundaries", "--check").returncode, 0)
        self.run_plan("boundaries")
        self.assertEqual(self.file.read_bytes(), first)

    def test_a_missing_file_fails_the_check(self):
        res = self.run_plan("boundaries", "--check")
        self.assertEqual(res.returncode, 1)
        self.assertIn("boundaries.json", res.stdout)
        self.assertFalse(self.file.exists())

    def test_a_stale_file_fails_the_check(self):          # change PLAN.json after writing
        self.run_plan("boundaries")
        self.write_plan(plan(a={"min": 0, "max": 10}))
        res = self.run_plan("boundaries", "--check")
        self.assertEqual(res.returncode, 1)
        self.assertIn("boundaries.json", res.stdout)

    def test_findings_stop_the_write(self):
        self.write_plan(plan(a={"min": 5, "max": 1}))
        res = self.run_plan("boundaries")
        self.assertEqual(res.returncode, 1)
        self.assertIn("R1: input a has min above max", res.stdout)
        self.assertFalse(self.file.exists())

    def test_a_plan_without_inputs_needs_no_file(self):
        self.write_plan({**plan(), "requirements": [requirement()]})
        self.assertEqual(self.run_plan("boundaries", "--check").returncode, 0)
        self.assertEqual(self.run_plan("boundaries").returncode, 0)
        self.assertFalse(self.file.exists())

    def test_removing_every_input_makes_an_old_file_stale_until_rewritten(self):
        self.run_plan("boundaries")
        self.write_plan({**plan(), "requirements": [requirement()]})
        self.assertEqual(self.run_plan("boundaries", "--check").returncode, 1)
        self.assertEqual(self.run_plan("boundaries").returncode, 0)
        self.assertEqual(json.loads(self.file.read_text())["requirements"], [])
        self.assertEqual(self.run_plan("boundaries", "--check").returncode, 0)

    def test_a_prove_requirement_without_inputs_is_only_a_warning(self):
        self.write_plan({**plan(), "requirements": [requirement(), requirement("R2", disposition="test")]})
        res = self.run_plan("validate")
        self.assertEqual(res.returncode, 0, res.stdout)
        out = json.loads(res.stdout)
        self.assertEqual(out["findings"], [])
        self.assertEqual(len(out["warnings"]), 1)
        self.assertTrue(out["warnings"][0].startswith("R1: "))


class HashTests(unittest.TestCase):
    def test_a_plan_without_inputs_keeps_its_hash(self):
        data = {**plan(), "requirements": [requirement()]}
        # recorded with plan.py as it was before inputs existed
        self.assertEqual(core.plan_hash(data), "d37287ff234b5739672f9e16c2338b94f70bc24722c13c71a163bffe876be6fa")
        self.assertEqual(core.validate(data), [])
        self.assertNotEqual(core.plan_hash(plan(a={"min": 0})), core.plan_hash(data))


if __name__ == "__main__":
    unittest.main()
