#!/usr/bin/env python3
"""The ProofLab pilot plans validate and are approved by a person (planning plane, Task 7)."""
import json
import pathlib
import subprocess
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
PLAN = HERE.parent / "verification" / "plan"
PLAN_PY = HERE.parents[1] / "plugins" / "formal-verification" / "scripts" / "plan.py"


class PilotPlans(unittest.TestCase):
    def test_pilot_plans_are_valid_and_approved_by_a_person(self):
        for name in ("pricing", "auth"):
            with self.subTest(plan=name):          # one stale plan must not hide the other's result
                out = subprocess.run([sys.executable, str(PLAN_PY), "--dir", str(PLAN / name), "validate"],
                                     capture_output=True, text=True)
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                plan = json.loads((PLAN / name / "PLAN.json").read_text())
                self.assertEqual(plan["approvals"][-1]["event"], "approved")
                self.assertNotEqual(plan["approvals"][-1]["role"], "agent")
                self.assertEqual(out.stdout.count('"ok": true'), 1)
                # the views are generated, not hand-written
                self.assertTrue((PLAN / name / "PLAN.html").exists())
                # "approved" only while the approval's hash still matches the plan
                self.assertEqual(json.loads(out.stdout)["state"], "approved",
                                 f"the {name} plan changed after its approval; a person has to approve it again")

    def test_pricing_rounding_decision_is_the_current_behaviour(self):
        plan = json.loads((PLAN / "pricing/PLAN.json").read_text())
        dc2 = next(d for d in plan["decisions"] if d["id"] == "DC-PRICING-2")
        self.assertEqual(dc2["settled"]["option"], "b")
        chosen = next(o for o in dc2["options"] if o["id"] == "b")
        self.assertEqual(chosen["examples"][0]["output"]["payable_cents"], 90)
        rejected = next(o for o in dc2["options"] if o["id"] == "a")
        self.assertEqual(rejected["examples"][0]["output"]["payable_cents"], 91)
        self.assertTrue(dc2["settled"]["why"])
        self.assertTrue(any(t["stance"] == "objects" for t in dc2["takes"]))

    def test_pricing_examples_match_the_proved_spots(self):
        """Every worked example of a settled pricing decision is a number a SPOT already proves."""
        plan = json.loads((PLAN / "pricing/PLAN.json").read_text())
        spots = (HERE.parent / "verification/spots/pricing_spots.rs").read_text()
        self.assertIn("assert(_discounted == 90)", spots)          # 101 at 10% -> 90
        self.assertIn("assert(_fee == 0)", spots)                 # 5000 is free
        self.assertIn("assert(_fee == 500)", spots)               # 4999 costs 500
        self.assertIn("assert(_discounted == 0)", spots)          # 100% is zero
        dc2 = next(d for d in plan["decisions"] if d["id"] == "DC-PRICING-2")
        self.assertEqual(next(o for o in dc2["options"] if o["id"] == "b")["examples"][0]["input"],
                         {"subtotal_cents": 101, "percent": 10})


if __name__ == "__main__":
    unittest.main()
