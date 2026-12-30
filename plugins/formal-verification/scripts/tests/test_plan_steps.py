#!/usr/bin/env python3
"""Tests for the clickable diagram steps in PLAN.html and the proof status they show."""
import json
import pathlib
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import plan
import plan_steps
import test_scripts
from test_scripts import attested, run


class PlanStepTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        helper = test_scripts.ScriptTests("test_proof_pack_computes_verdicts_and_reports")
        helper.root = self.root
        helper._write_proof_fixture()
        self.pdir = self.root / "verification/demo"
        run("plan.py", "--dir", str(self.pdir), "html", check=True)

    def tearDown(self):
        self.tmp.cleanup()

    def _judge(self) -> str:
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", *attested(self.root), check=True)
        return json.loads((self.pdir / "VERDICT.json").read_text())["overall"]

    def _page(self) -> str:
        run("plan.py", "--dir", str(self.pdir), "html", check=True)
        return (self.pdir / "PLAN.html").read_text()

    def _status(self) -> dict:
        return plan_steps.load_status(plan.load_plan(self.pdir), self.pdir)

    def test_nothing_is_proven_before_a_verdict(self):
        self.assertEqual(set(self._status()["rows"].values()), {"not checked yet"})
        self.assertNotIn(">proven<", self._page())

    def test_a_verdict_updates_the_page_by_itself(self):
        self.assertEqual(self._judge(), "PROVEN")
        page = (self.pdir / "PLAN.html").read_text()       # not rendered again by hand
        self.assertIn(">proven<", page)
        self.assertEqual(page, self._page())

    def test_every_step_link_has_a_panel(self):
        self._judge()
        page = self._page()
        links = re.findall(r'class="go" href="#([^"]+)"', page)
        self.assertTrue(links)
        for target in re.findall(r'href="#([^"]+)"', page):
            self.assertEqual(page.count(f'id="{target}"'), 1, target)

    def test_an_edited_source_file_makes_the_status_out_of_date(self):
        self._judge()
        hashes = json.loads((self.pdir / "VERDICT.json").read_text())["verdicts"][0]["source_hashes"]
        target = self.root / next(iter(hashes))
        target.write_text(target.read_text() + "\n")
        self.assertEqual(set(self._status()["rows"].values()), {"out of date"})
        self.assertNotIn(">proven<", self._page())

    def test_a_file_changed_after_the_tests_makes_the_status_out_of_date(self):
        self._judge()
        (self.root / "t.py").write_text("one")
        (self.pdir / "evidence/oracles.json").write_text(json.dumps({"exit_code": 0, "source_hashes": {"t.py": "0" * 64}}))
        self.assertIn("t.py", self._status()["note"])

    def test_an_edited_plan_makes_the_status_out_of_date(self):
        self._judge()
        data = plan.load_plan(self.pdir)
        data["requirements"][0]["statement"] += " Changed."
        plan.save_plan(self.pdir, data)
        self.assertEqual(set(self._status()["rows"].values()), {"out of date"})

    def test_a_failed_verdict_never_shows_proven(self):
        data = plan.load_plan(self.pdir)
        data["approvals"] = []
        plan.save_plan(self.pdir, data)
        self.assertEqual(self._judge(), "NOT PROVEN")
        self.assertEqual(set(self._status()["rows"].values()), {"not confirmed"})

    def test_a_verdict_from_an_older_plugin_is_out_of_date(self):
        self._judge()
        path = self.pdir / "VERDICT.json"
        verdict = json.loads(path.read_text())
        del verdict["plan_sha256"]
        path.write_text(json.dumps(verdict))
        self.assertEqual(set(self._status()["rows"].values()), {"out of date"})

    def test_a_broken_verdict_file_counts_as_none(self):
        (self.pdir / "VERDICT.json").write_text("{")
        self.assertEqual(set(self._status()["rows"].values()), {"not checked yet"})

    def test_steps_use_named_links_and_fall_back_to_decisions(self):
        data = plan.load_plan(self.pdir)
        rid = data["requirements"][0]["id"]
        data["flow"]["nodes"].append({"id": "bare", "kind": "output", "label": "Bare"})
        data["diagrams"] = [{"id": "seq", "kind": "sequence", "title": "S", "edges": [],
                             "nodes": [{"id": "a", "label": "A", "requirements": [rid]}, {"id": "b", "label": "B"}]}]
        self.assertEqual(plan_steps.findings(data), [])
        status = {"note": "", "rows": {rid: "proven"}}
        flow = plan_steps.steps(data, {"id": "flow", **data["flow"]}, 0, status)
        self.assertEqual(flow["bare"]["requirements"], [])          # a gap on the flow map stays visible
        self.assertIn("links no decision", plan_steps.panels(flow, "", "x"))
        seq = plan_steps.steps(data, data["diagrams"][0], 1, status)
        self.assertEqual(list(seq), ["a"])
        self.assertEqual(seq["a"]["line"], "1 proven")
        self.assertIn('href="#step-1-0"', plan.render_html(data))

    def test_unknown_links_are_findings(self):
        data = plan.load_plan(self.pdir)
        data["flow"]["nodes"][0].update(requirements=["R99"], trust="js-number")
        found = plan.validate(data)
        self.assertTrue(any("R99" in f for f in found), found)
        self.assertTrue(any("trust must be a list" in f for f in found), found)

    def test_labels_are_escaped(self):
        data = plan.load_plan(self.pdir)
        data["flow"]["nodes"][0]["label"] = '"><img src=x>'
        self.assertNotIn("<img", plan.render_html(data))


if __name__ == "__main__":
    unittest.main()
