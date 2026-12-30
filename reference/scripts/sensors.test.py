#!/usr/bin/env python3
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent
REFERENCE_ROOT = REPO / "reference"


def load_module():
    spec = importlib.util.spec_from_file_location("sensors", HERE / "sensors.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_config(**overrides):
    config = {
        "guidance": {"coverage-mutation-gap": "high coverage with surviving mutants means assertions are weak"},
        "coverage_gap": {"min_statement_coverage": 0.8, "min_survivors": 1},
        "mutation_files": ["src/pricing.rs", "src/auth.rs"],
    }
    config.update(overrides)
    return config


class SensorsTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_default_gap_report_uses_measured_data(self):
        report = self.mod.gap_report()
        self.assertFalse(report["synthetic"])
        self.assertEqual(len(report["files"]), 6)
        self.assertEqual(
            sum(row["mutantsSurvived"] for row in report["files"]), len(report["survivors"])
        )

    def test_gap_report_names_files_changed_since_measurement(self):
        data = json.loads(self.mod.DEFAULT_GAP_DATA.read_text())
        name = data["files"][0]["file"]
        data["source_hashes"][name] = "0" * 64
        data["files"][0]["statement_coverage"] = None
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = pathlib.Path(tmp.name) / "gap.json"
        path.write_text(json.dumps(data))
        report = self.mod.gap_report(path)
        self.assertIn(name, report["stale"])
        self.assertFalse(report["files"][0]["gap"])

    def test_gap_report_flags_high_coverage_with_survivors(self):
        report = self.mod.gap_report(
            self.mod.DEFAULT_GAP_FIXTURE, self.mod.load_config()
        )
        self.assertTrue(report["synthetic"])
        self.assertEqual(report["flagged"], ["src/mappers.ts"])
        self.assertTrue(report["guidance"])
        by_file = {entry["file"]: entry for entry in report["files"]}
        self.assertTrue(by_file["src/mappers.ts"]["gap"])
        self.assertFalse(by_file["src/routes.ts"]["gap"])
        self.assertFalse(by_file["src/legacy.ts"]["gap"])

    def test_mutation_report_parses_cargo_mutants_outcomes(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        outcomes = pathlib.Path(tmp.name) / "outcomes.json"
        outcomes.write_text(
            json.dumps(
                {
                    "outcomes": [
                        {"scenario": "Baseline", "summary": "Success"},
                        {
                            "scenario": {"Mutant": {
                                "name": "replace == with !=",
                                "file": "src/auth.rs",
                                "function": {"function_name": "Token::issue"},
                                "span": {"start": {"line": 38, "column": 16}},
                            }},
                            "summary": "CaughtMutant",
                        },
                        {
                            "scenario": {"Mutant": {
                                "name": "replace true with false",
                                "file": "src/auth.rs",
                                "function": {"function_name": "Token::is_usable"},
                                "span": {"start": {"line": 105, "column": 9}},
                            }},
                            "summary": "MissedMutant",
                        },
                        {
                            "scenario": {"Mutant": {
                                "name": "unviable replacement",
                                "file": "src/auth.rs",
                                "function": {"function_name": "Token::activate"},
                                "span": {"start": {"line": 52, "column": 9}},
                            }},
                            "summary": "Unviable",
                        },
                    ]
                }
            )
        )
        report = self.mod.mutation_report(outcomes, test_config())
        self.assertEqual(report["files"]["src/auth.rs"],
                         {"tested": 3, "caught": 1, "missed": 1, "timeout": 0, "unviable": 1})
        self.assertEqual(report["missedHotspots"], [{
            "file": "src/auth.rs",
            "line": 105,
            "function": "Token::is_usable",
            "name": "replace true with false",
        }])
        self.assertEqual(report["zeroMutantFiles"], ["src/pricing.rs"])

    def test_cli_gap_json_exits_zero_and_mutation_report_missing_exits_one(self):
        proc = subprocess.run(
            [sys.executable, str(HERE / "sensors.py"), "gap", "--json"],
            cwd=REPO, text=True, capture_output=True, check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertFalse(data["synthetic"])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        missing = subprocess.run(
            [sys.executable, str(HERE / "sensors.py"), "mutation-report",
             "--outcomes", str(pathlib.Path(tmp.name) / "missing.json")],
            cwd=REPO, text=True, capture_output=True, check=False,
        )
        self.assertEqual(missing.returncode, 1)

    def cli(self, *args):
        return subprocess.run([sys.executable, str(HERE / "sensors.py"), *map(str, args)], cwd=REPO, text=True, capture_output=True, check=False)

    def test_run_checks_both_languages_and_passes(self):
        proc = self.cli("run", "--json")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual((data["status"], data["rules_from"], data["suppressed"], data["notes"]), ("pass", "verification/quality.json", [], []))
        self.assertGreater(data["files"], 20)

    def test_the_layer_rules_catch_a_core_file_that_imports_the_simulation(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            for rel, text in {
                "verification/quality.json": (REFERENCE_ROOT / "verification/quality.json").read_text(),
                "python/prooflab/auth.py": "from prooflab.dst import run_seed\n", "python/prooflab/dst.py": "",
                "ts/src/auth.ts": 'import { runSeed } from "./dst.ts";\n', "ts/src/dst.ts": "",
            }.items():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(text)
            proc = self.cli("run", "--root", root, "--json")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual([(f["rule"], f["file"]) for f in json.loads(proc.stdout)["findings"]],
                         [("core-no-simulation", "python/prooflab/auth.py"), ("core-no-simulation", "ts/src/auth.ts")])

    def test_trends_reads_the_history_that_run_writes(self):
        with tempfile.TemporaryDirectory() as td:
            log = pathlib.Path(td) / "history.jsonl"
            for _ in range(2):
                self.assertEqual(self.cli("run", "--history", log).returncode, 0)
            self.assertIn("2 runs", self.cli("trends", "--history", log).stdout)


if __name__ == "__main__":
    unittest.main()
