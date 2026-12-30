#!/usr/bin/env python3
"""Tests for checks that run on a changed copy: they must test the copy, never the project it was made from."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import common  # noqa: E402
import test_gap  # noqa: E402
import verify_skill  # noqa: E402
from test_scripts import run  # noqa: E402

FINDER = '''import sys, importlib.util
class Finder:
    def find_spec(name, path=None, target=None):
        if name == "shop": return importlib.util.spec_from_file_location(name, %r)
sys.meta_path.insert(0, Finder)
'''


class CopyCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve() / "project"
        self.root.mkdir()

    def put(self, rel, text="") -> str:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text)
        return rel

    def editable(self, line, extra=None):
        """A .venv where the project is installed as pip install -e does it."""
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(self.root / ".venv")], check=True)
        site = next((self.root / ".venv/lib").glob("python*/site-packages"))
        (site / "shop.pth").write_text(line + "\n")
        if extra:
            (site / "shop_editable.py").write_text(extra)

    def mutate(self, rel, find, new, *command):
        plan, out = self.root.parent / "plan.json", self.root.parent / "out.json"
        plan.write_text(json.dumps({"command": list(command), "mutants": [{"id": "M", "file": rel, "find": find, "replace": new}]}))
        run("spec_mutate.py", "--workspace", str(self.root), "--plan", str(plan), "--out", str(out), check=True)
        return json.loads(out.read_text())["mutants"][0]


class PythonCopyTests(CopyCase):
    TEST = "import unittest, shop\nclass T(unittest.TestCase):\n    def test_a(self): self.assertEqual(shop.fee(10), 9)\n"
    COMMAND = (".venv/bin/python", "-m", "unittest", "tests/test_shop.py")

    def shop(self, folder):
        self.put("tests/test_shop.py", self.TEST)
        return self.put(f"{folder}/shop.py", "def fee(n):\n    return n - 1\n")

    def test_an_editable_install_tests_the_changed_copy(self):
        for folder in ("src", "python lib"):
            rel = self.shop(folder)
            self.editable(str(self.root / folder))
            self.assertEqual(self.mutate(rel, "n - 1", "n + 1", *self.COMMAND)["status"], "killed", folder)
            (self.root / rel).unlink()

    def test_code_still_taken_from_the_original_is_refused(self):
        rel = self.shop("src")
        self.editable("import shop_editable", FINDER % str(self.root / rel))
        got = self.mutate(rel, "n - 1", "n + 1", *self.COMMAND)
        self.assertEqual(got["status"], "unviable", got)
        self.assertIn("src/shop.py was loaded from the original project", got["reason"])
        with self.assertRaisesRegex(SystemExit, "original project"):
            test_gap.measure(self.root, [rel], [".venv/bin/python -m unittest tests/test_shop.py"])
        report = verify_skill.trial(self.root, ".venv/bin/python -m unittest tests/test_shop.py", [rel], 1, 60, 1)
        self.assertIn("original project", " ".join(report["problems"]))

    def test_python_that_ignores_the_settings_is_refused(self):
        rel = self.shop("src")
        self.editable(str(self.root / "src"))
        got = self.mutate(rel, "n - 1", "n + 1", ".venv/bin/python", "-E", *self.COMMAND[1:])
        self.assertEqual(got["status"], "unviable", got)
        self.assertIn("-E", got["reason"])

    def test_gap_measures_the_copy_and_keeps_its_tracer(self):
        rel = self.shop("src")
        self.editable(str(self.root / "src"))
        got = test_gap.measure(self.root, [rel], [".venv/bin/python -m unittest tests/test_shop.py"])
        self.assertEqual((got["files"][0]["statement_coverage"], got["survivors"]), (1.0, []))
        self.assertGreater(got["files"][0]["mutants_total"], 0)

    def test_settings_that_name_the_project_move_to_the_copy(self):
        self.put("lib/a.py"), self.put("src/b.py")
        with common.workspace_copy(self.root) as work:
            env = common.copy_env(self.root, work, {"PYTHONPATH": os.pathsep.join([str(self.root / "lib"), "/elsewhere"])})
            paths = env["PYTHONPATH"].split(os.pathsep)
            work = work.resolve()
            self.assertEqual(paths[1:], [str(work), str(work / "src"), str(work / "lib"), "/elsewhere"])
            self.assertEqual(common.escaped(work), "")

    def test_the_own_start_file_of_the_project_still_runs(self):
        self.put("sitecustomize.py", "import sys\nsys.started = True\n")
        with common.workspace_copy(self.root) as work:
            out = subprocess.run([sys.executable, "-c", "import sys; print(sys.started)"], cwd=work, env=common.copy_env(self.root, work),
                                 capture_output=True, text=True)
            self.assertEqual(out.stdout, "True\n", out.stderr)


    def test_an_environment_with_another_name_is_not_the_project(self):
        rel = self.shop("src")
        self.put(".gitignore", "env/\n.tox/\n")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        for place in ("env", ".tox/py3"):
            subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(self.root / place)], check=True)
            site = next((self.root / place / "lib").glob("python*/site-packages"))
            (site / "installed.py").write_text("")
            (site / "shop.pth").write_text(f"{self.root / 'src'}\n")
            self.put("tests/test_shop.py", "import installed\n" + self.TEST)
            command = f"'{self.root / place}/bin/python' -m unittest tests/test_shop.py"
            got = test_gap.measure(self.root, [rel], [command])
            self.assertEqual((got["files"][0]["statement_coverage"], got["survivors"]), (1.0, []), place)
            report = verify_skill.trial(self.root, command, [rel], 1, 60, 1)
            self.assertEqual((report["problems"], [c["status"] for c in report["changes"]]), ([], ["caught"]), place)
        # the project's own code is still noticed when it is loaded by such an environment
        self.put("tests/test_shop.py", f"import sys\nsys.path.insert(0, {str(self.root / 'src')!r})\n" + self.TEST)
        self.assertIn("original project", " ".join(verify_skill.trial(self.root, command, [rel], 1, 60, 1)["problems"]))

    def test_a_project_below_the_prefix_of_python_is_still_watched(self):
        rel = self.shop("src")                       # as in /usr/src/app with Python in /usr
        self.put("../pyvenv.cfg")
        with common.workspace_copy(self.root) as work:
            code = f"import sys\nsys.prefix = {str(self.root.parent)!r}\nsys.path.insert(0, {str(self.root / 'src')!r})\nimport shop\n"
            subprocess.run([sys.executable, "-c", code], cwd=work, env=common.copy_env(self.root, work), check=True)
            self.assertIn(rel, common.escaped(work))

    def test_a_file_named_like_a_standard_module_is_explained(self):
        rel, words = self.shop("src"), ("src/random.py", "Only the run on a copy is affected", "Rename")
        self.put("src/random.py", "")
        self.put("tests/check.py", "import random, sys\nrandom.randint(1, 2)\nsys.path.append('src')\nimport shop\nassert shop.fee(10) == 9\n")
        subprocess.run([sys.executable, "tests/check.py"], cwd=self.root, check=True)              # fine in the project itself
        with self.assertRaises(SystemExit) as raised:
            test_gap.measure(self.root, [rel], ["python3 tests/check.py"])
        report = verify_skill.trial(self.root, "python3 tests/check.py", [rel], 1, 60, 1)
        got = self.mutate(rel, "n - 1", "n + 1", sys.executable, "-m", "unittest", "tests/test_shop.py")
        self.assertEqual(got["status"], "unviable")
        for said in (str(raised.exception), " ".join(report["problems"]), got["reason"]):
            for word in words:
                self.assertIn(word, said)


class NodeCopyTests(CopyCase):
    def package(self, target, link="node_modules/dep"):
        self.put(f"{target}/index.js", "module.exports = 1;\n")
        self.put("node_modules/real/index.js", "module.exports = 7;\n")
        self.put("node_modules/@org/other/index.js", "module.exports = 5;\n")
        (self.root / link).parent.mkdir(parents=True, exist_ok=True)
        (self.root / link).symlink_to(os.path.relpath(self.root / target, (self.root / link).parent))
        name = link.removeprefix("node_modules/")
        self.put("a.test.js", "const test = require('node:test'), assert = require('node:assert');\n"
                              f"test('a', () => assert.deepEqual([require('{name}'), require('real'), require('@org/other')], [1, 7, 5]));\n")

    def test_a_workspace_package_comes_from_the_changed_copy(self):
        for link in ("node_modules/dep", "node_modules/@org/dep"):
            self.package("packages/dep", link)
            self.assertEqual(self.mutate("packages/dep/index.js", "= 1", "= 2", "node", "--test", "a.test.js")["status"], "killed", link)
            self.assertTrue((self.root / link).is_symlink())

    def test_a_link_that_is_broken_in_the_project_too_is_ignored(self):
        self.package("packages/dep")
        (self.root / "node_modules/gone").symlink_to("../packages/gone")
        self.assertEqual(self.mutate("packages/dep/index.js", "= 1", "= 2", "node", "--test", "a.test.js")["status"], "killed")

    def test_a_package_that_is_not_in_the_copy_is_refused(self):
        self.package("plugins/dep")
        got = self.mutate("a.test.js", "[1, 7, 5]", "[2, 7, 5]", "node", "--test", "a.test.js")
        self.assertEqual(got["status"], "unviable", got)
        self.assertIn("node_modules/dep", got["reason"])


if __name__ == "__main__":
    unittest.main()
