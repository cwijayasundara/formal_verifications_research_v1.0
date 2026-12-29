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
        "thresholds": {
            "max-file-lines": 5,
            "max-function-lines": 3,
            "max-args": 2,
            "max-cyclomatic": 2,
        },
        "guidance": {
            "max-file-lines": "split file by responsibility",
            "max-function-lines": "extract a focused helper",
            "max-args": "group related parameters",
            "max-cyclomatic": "simplify branching",
            "suppress-reason": "suppression requires -- <reason>",
            "dependency-rules": "follow the layered module structure",
            "coverage-mutation-gap": "high coverage with surviving mutants means assertions are weak",
        },
        "dependency_rules": [
            {
                "name": "core-no-simulation",
                "from": ["auth.py", "boundary.py", "pricing.py", "pricing_legacy.py", "rng.py"],
                "forbid": ["prooflab.dst", "prooflab.fuzz", "prooflab.dst_replay", "prooflab.fuzz_boundary"],
                "guidance": "Core modules must not import simulation layers.",
            }
        ],
        "coverage_gap": {"min_statement_coverage": 0.8, "min_survivors": 1},
        "mutation_files": ["src/pricing.rs", "src/auth.rs"],
    }
    config.update(overrides)
    return config


class SensorsTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def make_root(self, files):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        pkg = root / "python" / "prooflab"
        pkg.mkdir(parents=True)
        (pkg / "__init__.py").write_text("")
        for name, text in files.items():
            (pkg / name).write_text(text)
        return root

    def test_baseline_lint_and_dependencies_pass(self):
        result = self.mod.run_sensors(REFERENCE_ROOT, self.mod.load_config())
        self.assertEqual(result["sensors"]["lint"]["status"], "pass")
        self.assertEqual(result["sensors"]["dependencies"]["status"], "pass")
        self.assertEqual(result["suppressions"], 0)
        self.assertEqual(result["sensors"]["lint"]["findings"], [])

    def test_lint_thresholds_report_guidance(self):
        root = self.make_root(
            {
                "bad.py": (
                    "def bad(a, b, c):\n"
                    "    x = 1\n"
                    "    if a:\n"
                    "        x = 2\n"
                    "    if b:\n"
                    "        x = 3\n"
                    "    return x\n"
                )
            }
        )
        lint = self.mod.check_lint(root, test_config())
        rules = {f["rule"] for f in lint["findings"]}
        self.assertEqual(
            rules,
            {"max-file-lines", "max-function-lines", "max-args", "max-cyclomatic"},
        )
        self.assertEqual(lint["status"], "fail")
        for finding in lint["findings"]:
            self.assertTrue(finding["guidance"])

    def test_reasoned_suppression_is_visible_and_invalid_suppression_fails(self):
        root = self.make_root(
            {
                "ok.py": (
                    "def suppressed(a, b, c):  # sensor-suppress: max-args -- documented exception\n"
                    "    return a\n"
                )
            }
        )
        lint = self.mod.check_lint(root, test_config())
        self.assertEqual(lint["status"], "pass")
        self.assertEqual(lint["findings"], [])
        self.assertEqual(len(lint["suppressed"]), 1)
        self.assertEqual(lint["suppressed"][0]["rule"], "max-args")
        self.assertEqual(lint["suppressed"][0]["reason"], "documented exception")

        bad_root = self.make_root(
            {
                "bad.py": (
                    "def invalid(a, b, c):  # sensor-suppress: max-args\n"
                    "    return a\n"
                )
            }
        )
        bad_lint = self.mod.check_lint(bad_root, test_config())
        rules = {f["rule"] for f in bad_lint["findings"]}
        self.assertIn("suppress-reason", rules)
        self.assertIn("max-args", rules)
        self.assertEqual(bad_lint["status"], "fail")

    def test_dependency_rule_catches_forbidden_import(self):
        bad_root = self.make_root(
            {"auth.py": "from prooflab.dst import run_seed\n\ndef f():\n    return 1\n"}
        )
        deps = self.mod.check_dependencies(bad_root, test_config())
        self.assertEqual(deps["status"], "fail")
        self.assertEqual(len(deps["findings"]), 1)
        finding = deps["findings"][0]
        self.assertEqual(finding["rule"], "core-no-simulation")
        self.assertEqual(finding["imported"], "prooflab.dst")
        self.assertTrue(finding["guidance"])

        clean_root = self.make_root({"auth.py": "from enum import Enum\n"})
        self.assertEqual(
            self.mod.check_dependencies(clean_root, test_config())["status"], "pass"
        )

    def test_history_and_trends(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        history = pathlib.Path(tmp.name) / "history.jsonl"
        first = self.mod.append_history(
            history, {"lint": "pass", "dependencies": "pass"}
        )
        self.assertEqual(first["run"], 1)
        self.assertEqual(first["delta"], "none")
        second = self.mod.append_history(
            history, {"lint": "fail", "dependencies": "pass"}
        )
        self.assertEqual(second["run"], 2)
        self.assertEqual(second["delta"], "worse")
        third = self.mod.append_history(
            history, {"lint": "pass", "dependencies": "pass"}
        )
        self.assertEqual(third["delta"], "better")
        # Re-add a fail so lint is frequently failing across 4 runs.
        self.mod.append_history(history, {"lint": "fail", "dependencies": "pass"})
        summary = self.mod.trends(history)
        self.assertEqual(summary["runs"], 4)
        self.assertIn(
            "frequently failing: improve guide or rule",
            summary["sensors"]["lint"]["flags"],
        )
        self.assertIn(
            "never failed: candidate to prune",
            summary["sensors"]["dependencies"]["flags"],
        )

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

    def test_cli_run_json_exit_code(self):
        proc = subprocess.run(
            [sys.executable, str(HERE / "sensors.py"), "run", "--json"],
            cwd=REPO,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["sensors"]["lint"]["status"], "pass")
        self.assertEqual(data["sensors"]["dependencies"]["status"], "pass")


if __name__ == "__main__":
    unittest.main()
