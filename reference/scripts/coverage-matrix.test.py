#!/usr/bin/env python3
"""Tests for coverage-matrix.py: one defect x layer table from the benchmark results."""
import importlib.util
import pathlib
import unittest

HERE = pathlib.Path(__file__).resolve().parent


def load():
    spec = importlib.util.spec_from_file_location("coverage_matrix", HERE / "coverage-matrix.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def review(case, verdict, important=True):
    findings = [{"severity": "important", "function": "f", "summary": "s"}] if important else []
    return {"case": case, "model": "m", "run": 1, "review": {"verdict": verdict, "findings": findings}}


FIXTURE = {
    "layers": {"defects": [
        {"id": "P1", "module": "pricing", "v1_detected": False, "formal_detected": True, "v2_detected": True},
        {"id": "P2", "module": "pricing", "v1_detected": True, "formal_detected": True, "v2_detected": True},
        {"id": "P3", "module": "pricing", "v1_detected": False, "formal_detected": False, "v2_detected": False},
    ]},
    "scenario": {"defects": {
        "X1": {"local": None, "simulation": "violation", "exhaustive": "violation"},
        "X2": {"local": "violation", "simulation": None, "exhaustive": None},
    }},
    "reviewer": [
        review("P1", "request_changes"), review("P1", "request_changes"),
        review("P2", "approve", important=False), review("P2", "request_changes"),
        review("P3", "approve", important=False), review("P3", "approve", important=False),
    ],
}


class CoverageMatrix(unittest.TestCase):
    def test_layer_mapping_and_unique(self):
        m = load().coverage_matrix(FIXTURE)
        rows = {r["id"]: r for r in m["rows"]}
        # module defect: v1 -> property, formal_detected -> formal; evaluator from the raw reviews
        self.assertEqual(rows["P1"]["layers"], {"local": None, "property": False, "boundaries": None, "formal": True,
                                                "simulation": None, "evaluator": True})
        self.assertIsNone(rows["P1"]["unique_layer"])                 # formal and evaluator both catch it
        self.assertEqual(rows["P2"]["layers"]["evaluator"], False)   # one approve among the runs -> not caught
        self.assertEqual(rows["P3"]["layers"], {"local": None, "property": False, "boundaries": None, "formal": False,
                                                "simulation": None, "evaluator": False})
        # scenario defect: local vs simulation (simulation OR exhaustive)
        self.assertEqual(rows["X1"]["layers"], {"local": False, "property": None, "boundaries": None, "formal": None,
                                                "simulation": True, "evaluator": None})
        self.assertEqual(rows["X1"]["unique_layer"], "simulation")
        self.assertEqual(rows["X2"]["unique_layer"], "local")
        self.assertEqual(m["summary"]["defects"], 5)
        self.assertEqual(sorted(m["summary"]["single_layer_catchers"]), ["X1", "X2"])
        self.assertEqual(m["summary"]["uncaught"], ["P3"])

    def test_boundary_cases_are_their_own_layer_and_unviable_defects_are_left_out(self):
        row = {"module": "pricing", "viable": True, "v1_detected": False, "boundaries_detected": True,
               "formal_detected": True, "v2_detected": True}
        layers = {"defects": [
            dict(row, id="N1"),
            dict(row, id="N2", boundaries_detected=False),
            dict(row, id="N3", viable=False, boundaries_detected=False, formal_detected=False),
        ]}
        m = load().coverage_matrix({"layers": layers})
        rows = {r["id"]: r for r in m["rows"]}
        self.assertEqual(sorted(rows), ["N1", "N2"])
        self.assertIsNone(rows["N1"]["unique_layer"])               # boundary cases and proof both catch it
        self.assertEqual(rows["N2"]["unique_layer"], "formal")
        self.assertEqual(m["summary"]["uncaught"], [])

    def test_failed_run_is_not_a_catch(self):
        fixture = dict(FIXTURE, scenario={"defects": {"X3": {"local": 0, "simulation": None, "exhaustive": None}}})
        m = load().coverage_matrix(fixture)
        self.assertEqual({r["id"]: r for r in m["rows"]}["X3"]["layers"]["local"], False)

    def test_markdown_table_names_every_layer_once(self):
        md = load().render_markdown(load().coverage_matrix(FIXTURE))
        header = md.splitlines()[0]
        for name in ("local", "property", "boundaries", "formal", "simulation", "evaluator"):
            self.assertIn(name, header)
        self.assertIn("| P1 |", md)
        self.assertIn("caught by exactly one layer", md)


if __name__ == "__main__":
    unittest.main()
