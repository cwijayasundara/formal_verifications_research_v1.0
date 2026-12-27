#!/usr/bin/env python3
import contextlib
import importlib.util
import io
import json
import pathlib
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent

CHECK = """
from code_under_test import limit
if limit(10) != 10:
    raise SystemExit("VIOLATION: limit is inclusive")
"""


def load_module():
    spec = importlib.util.spec_from_file_location("eval_scenarios", HERE / "eval-scenarios.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class EvalScenariosTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)

    def scenario(self, find="n <= 10", replace="n < 10", check=CHECK):
        path = self.root / "demo"
        path.mkdir()
        (path / "code_under_test.py").write_text(
            "def limit(n):\n    return n if n <= 10 else 0\n"
        )
        (path / "check.py").write_text(check)
        (path / "scenario.json").write_text(json.dumps({
            "layers": [{"id": "only", "command": ["{python}", "check.py"]}],
            "defects": [{"id": "D1", "file": "code_under_test.py",
                         "find": find, "replace": replace}],
        }))
        return path

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.mod.main(list(args), root=self.root)
        return code, out.getvalue() + err.getvalue()

    def test_defect_is_caught_and_source_is_untouched(self):
        path = self.scenario()
        before = (path / "code_under_test.py").read_text()
        result = self.mod.evaluate(path)
        self.assertEqual(result["caught"], {"only": 1})
        self.assertEqual(result["defects"]["D1"]["only"], "limit is inclusive")
        self.assertEqual((path / "code_under_test.py").read_text(), before)

    def test_missed_defect_is_reported_as_open_gap(self):
        self.scenario(find="else 0", replace="else 1")
        code, output = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn("open gap: no layer catches D1", output)

    def test_broken_defect_is_an_error_not_a_catch(self):
        self.scenario(replace="n <=")
        code, output = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("failed without a VIOLATION: line", output)

    def test_traceback_source_is_not_mistaken_for_a_violation(self):
        path = self.scenario(check=(
            "from code_under_test import limit\n"
            "assert limit(10) == 10, f'VIOLATION: got {limit(10)}'\n"
        ))
        result = self.mod.evaluate(path)
        self.assertEqual(result["defects"]["D1"]["only"], "got 0")

    def test_pattern_must_match_once(self):
        self.scenario(find="absent")
        code, output = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("matched 0 times", output)

    def test_failing_clean_code_is_an_error(self):
        self.scenario(check='raise SystemExit("VIOLATION: always")')
        code, output = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("clean code fails layer only", output)

    def test_check_detects_stale_results(self):
        path = self.scenario()
        self.assertEqual(self.run_main("--check")[0], 1)
        self.assertEqual(self.run_main()[0], 0)
        self.assertEqual(self.run_main("--check")[0], 0)
        (path / "results.json").write_text("{}")
        self.assertEqual(self.run_main("--check")[0], 1)


if __name__ == "__main__":
    unittest.main()
