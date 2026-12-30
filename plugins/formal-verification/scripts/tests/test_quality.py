"""quality.py: sizes, layers, cycles, exceptions, comparison with a commit, and history."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import quality  # noqa: E402
import ts_scan  # noqa: E402

TINY = {"limits": {"max-file-lines": 30, "max-function-lines": 6, "max-args": 2, "max-cyclomatic": 3}}


class QualityCase(unittest.TestCase):
    def project(self, files: dict, rules: dict | None = None) -> pathlib.Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name).resolve()
        self.write(root, files)
        if rules is not None:
            self.write(root, {quality.CONFIG: json.dumps(rules)})
        return root

    def write(self, root, files):
        for rel, text in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text)

    def commit(self, root):
        for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"]):
            subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

    def found(self, root, **kw):
        return [(f["rule"], f["file"], f["symbol"]) for f in quality.check(root, **kw)["findings"]]


class SizeTests(QualityCase):
    PY = "class A:\n    def busy(self, a, b, c):\n        if a and b:\n            return 1\n        for x in c:\n            if x:\n                return 2\n        return 3\n"
    TS = "export class A {\n  busy(a: Map<string, number>, b: () => void, c?: string): number {\n    if (a && b) {\n      return 1;\n    }\n" \
         "    for (const x of c ?? []) {\n      if (x) return 2;\n    }\n    return 3;\n  }\n}\n"

    def test_the_same_code_breaks_the_same_limits_in_both_languages(self):
        root = self.project({"a.py": self.PY, "a.ts": self.TS}, TINY)
        rules = ["max-function-lines", "max-args", "max-cyclomatic"]
        self.assertEqual(self.found(root), [(r, "a.py", "A.busy") for r in rules] + [(r, "a.ts", "A.busy") for r in rules])
        self.assertTrue(all(f["guidance"] for f in quality.check(root)["findings"]))

    def test_a_value_at_the_limit_passes(self):
        root = self.project({"a.py": "def f(a, b):\n    if a:\n        if b:\n            return 1\n    return 2\n"}, TINY)
        self.assertEqual(self.found(root), [])

    def test_file_length_and_null_limit(self):
        root = self.project({"a.py": "x = 1\n" * 31}, TINY)
        self.assertEqual(self.found(root), [("max-file-lines", "a.py", "")])
        self.write(root, {quality.CONFIG: json.dumps({"limits": {"max-file-lines": None}})})
        self.assertEqual(self.found(root), [])

    def test_a_byte_order_mark_is_fine_and_dependency_folders_are_mentioned(self):
        root = self.project({"a.py": "\N{ZERO WIDTH NO-BREAK SPACE}x = 1\n", "src/vendor/b.py": "def f(a, b, c):\n    return a\n"}, TINY)
        result = quality.check(root)
        self.assertEqual(result["status"], "pass")
        self.assertIn("1 files in dependency folders", " ".join(result["notes"]))

    def test_a_file_that_does_not_parse_is_a_finding(self):
        root = self.project({"a.py": "def (:\n", "b.ts": "function f() {\n"}, TINY)
        self.assertEqual(self.found(root), [("syntax-error", "a.py", ""), ("syntax-error", "b.ts", "")])


class ExceptionTests(QualityCase):
    def test_a_reason_is_needed_and_stays_visible(self):
        root = self.project({"a.py": "def f(a, b, c):  # sensor-suppress: max-args -- wire format\n    return a\n",
                             "b.ts": "// sensor-suppress: max-args\nfunction g(a: number, b: number, c: number) { return a; }\n"}, TINY)
        result = quality.check(root)
        self.assertEqual([(s["symbol"], s["reason"]) for s in result["suppressed"]], [("f", "wire format")])
        self.assertEqual({(f["rule"], f["file"]) for f in result["findings"]}, {("suppress-reason", "b.ts"), ("max-args", "b.ts")})

    def test_it_covers_one_function_only_and_text_in_a_string_is_no_exception(self):
        root = self.project({"a.py": "def f(a, b, c):  # sensor-suppress: max-args -- wire format\n    return a\n\n\ndef g(a, b, c):\n    return a\n",
                             "b.py": "X = '# sensor-suppress: max-args -- no'\ndef h(a, b, c):\n    return a\n"}, TINY)
        self.assertEqual(self.found(root), [("max-args", "a.py", "g"), ("max-args", "b.py", "h")])

    def test_it_does_not_reach_the_next_or_the_outer_function(self):
        note = "# sensor-suppress: max-args -- wire"
        root = self.project({"a.py": f"def f(a, b, c): return a  {note}\ndef g(a, b, c): return a\n",
                             "b.py": f"def outer(a, b, c):\n    x = 1\n    def inner(a, b, c):  {note}\n        return a\n    return x\n",
                             "c.ts": "const f = (a, b, c) => a; // sensor-suppress: max-args -- wire\nconst g = (a, b, c) => a;\n"}, TINY)
        self.assertEqual(self.found(root), [("max-args", "a.py", "g"), ("max-args", "b.py", "outer"), ("max-args", "c.ts", "g")])

    def test_one_that_is_not_needed_is_mentioned(self):
        root = self.project({"a.py": "def f(a):  # sensor-suppress: max-args -- old\n    return a\n"}, TINY)
        self.assertIn("a.py:1: sensor-suppress max-args is not needed", quality.check(root)["notes"])


class ImportTests(QualityCase):
    RULES = {"layers": [{"name": "core-pure", "from": ["src/core/*"], "forbid": ["src/web/*", "requests", "node:fs"], "why": "Core has no I/O."}]}

    def test_layers_follow_every_way_to_import(self):
        root = self.project({
            "src/core/a.py": "from ..web import page\nimport requests.sessions\nfrom src.web.page import x\nimport requestsish\n",
            "src/core/b.ts": 'import { p } from "../web/page.js";\nexport * from "../web/page";\nimport fs from "node:fs";\n'
                             'const q = await import("../web/page.ts");\nimport type { T } from "../web/page";\n',
            "src/web/__init__.py": "", "src/web/page.py": "x = 1\n", "src/web/page.ts": "export const p = 1;\n"}, self.RULES)
        found = quality.check(root)["findings"]
        self.assertEqual([(f["file"], f["line"], f["value"]) for f in found], [
            ("src/core/a.py", 1, "src/web/page.py"), ("src/core/a.py", 2, "requests.sessions"), ("src/core/a.py", 3, "src/web/page.py"),
            *(("src/core/b.ts", n, "node:fs" if n == 3 else "src/web/page.ts") for n in range(1, 6))])
        self.assertEqual({f["guidance"] for f in found}, {"Core has no I/O."})

    def test_importing_a_folder_counts_as_importing_what_is_in_it(self):
        root = self.project({"src/core/a.py": "import src.web\nfrom src import web\n", "src/core/b.ts": 'import { p } from "../web";\n',
                             "src/web/page.py": "x = 1\n", "src/web/index.tsx": "export const p = 1;\n"}, self.RULES)
        self.assertEqual([(f["file"], f["line"]) for f in quality.check(root)["findings"]], [("src/core/a.py", 1), ("src/core/a.py", 2), ("src/core/b.ts", 1)])

    def test_a_file_in_a_package_does_not_hide_the_library_it_is_named_after(self):
        root = self.project({"src/core/__init__.py": "", "src/core/requests.py": "", "src/core/a.py": "import requests\n",
                             "src/core/logging.py": "import logging\n"}, self.RULES)
        self.assertEqual(self.found(root), [("core-pure", "src/core/a.py", "requests")])

    def test_a_rule_that_matches_nothing_says_so(self):
        root = self.project({"a.py": "x = 1\n"}, self.RULES)
        self.assertIn("layer rule core-pure matches no file, so it checks nothing", quality.check(root)["notes"])

    def test_cycles(self):
        root = self.project({"p/a.py": "from p import b\n", "p/b.py": "from .c import x\n", "p/c.py": "import p.a\n",
                             "t/a.ts": 'import { b } from "./b";\n', "t/b.ts": 'import { a } from "./a";\n'})
        self.assertEqual([s for r, _, s in self.found(root) if r == "import-cycle"], ["p/a.py <-> p/b.py <-> p/c.py", "t/a.ts <-> t/b.ts"])

    def test_cycles_through_a_package_file_and_around_type_checking(self):
        root = self.project({"p/__init__.py": "import q\n", "p/a.py": "", "q.py": "import p.a\n", "r.py": "import s\n",
                             "s.py": "from typing import TYPE_CHECKING\nif not TYPE_CHECKING:\n    import r\n",
                             "t.py": "import u\n", "u.py": "import typing\nif typing.TYPE_CHECKING:\n    pass\nelse:\n    import t\n",
                             "n/__init__.py": "from .a import x\n", "n/a.py": "from n.b import y\n", "n/b.py": "y = 1\n"})
        self.assertEqual([s for _, _, s in self.found(root)], ["p/__init__.py <-> q.py", "r.py <-> s.py", "t.py <-> u.py"])

    def test_imports_that_do_not_run_at_load_make_no_cycle(self):
        root = self.project({"a.py": "import b\n", "b.py": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import a\ndef f():\n    import a\n",
                             "a.ts": 'import { b } from "./b";\n', "b.ts": 'import type { A } from "./a";\nimport { type A2 } from "./a";\n'})
        self.assertEqual(self.found(root), [])


class ScannerTests(unittest.TestCase):
    def names(self, text):
        return [(f["name"], f["args"], f["score"]) for f in ts_scan.read_typescript(text)["functions"]]

    def test_functions_are_found_in_every_form(self):
        text = """
function plain(a: number, { b, c }: { b: string; c: (x: number) => void }) { return a; }
const arrow = async <T,>(x: T, y = [1, 2]): Promise<T> => x;
const short = z => z ? 1 : 2;
class A extends mix(B) {
  field: (a: number) => void = () => {};
  constructor(private x: number) { super(); }
  get size(): number { return 1; }
  async return() { for (const x of y) { if (x) continue; } }
}
switch (k) { case f(1): { break; } }
"""
        self.assertEqual(self.names(text), [("plain", 2, 1), ("arrow", 2, 1), ("short", 1, 2), ("A.field", 0, 1), ("A.constructor", 1, 1),
                                            ("A.size", 0, 1), ("A.return", 0, 3)])

    def test_unusual_names(self):
        self.assertEqual(self.names("const o = { 'user.created'(a, b) { return a; } };\nconst run = function* (a, b) { yield a; };\n"
                                    "class A { catch(a, b) { try { f(); } catch (e) { g(); } } with(a) { return a; } }\n"),
                         [("(quoted)", 2, 1), ("run", 2, 1), ("A.catch", 2, 2), ("A.with", 1, 1)])

    def test_a_pattern_after_a_condition_and_division_after_a_value(self):
        self.assertEqual(self.names("function f(x) { if (x) /[{]/.test(x); return o.w! / g({ n: 1 / 2 }) / 3; }\n"), [("f", 1, 2)])

    def test_broken_and_long_files_do_not_hang(self):
        with self.assertRaises(SyntaxError):
            ts_scan.read_typescript("function f(): 'a {}")
        long = "".join(f"export function f{i}(a: number, b?: string): number {{\n  return a ? 1 : 2;\n}}\n" for i in range(5000))
        start = time.monotonic()
        self.assertEqual(len(ts_scan.read_typescript(long)["functions"]), 5000)
        self.assertLess(time.monotonic() - start, 10)

    def test_types_are_no_functions_and_no_branches(self):
        self.assertEqual(self.names("type F = (a: number) => void;\ninterface G { (x: string): void; h?(y: number): void }\n"
                                    "function f(a?: number): a is T extends U ? X : Y { return a?.b; }\n"), [("f", 1, 1)])

    def test_text_that_only_looks_like_code_is_skipped(self):
        text = "const s = 'function a() {';\nconst t = `if (x) { ${() => { return `}`; }} && `;\nconst r = /[/{]&&\"/;\nconst d = a / b / c;\n// if (x) {\n"
        self.assertEqual(self.names(text), [("(anonymous)", 0, 1)])


class CompareTests(QualityCase):
    BIG = "def f(a, b, c):\n    return a\n"

    def test_only_new_or_worse_findings_fail(self):
        root = self.project({"a.py": self.BIG}, TINY)
        self.commit(root)
        same = quality.check(root, since="HEAD")
        self.assertEqual((same["status"], len(same["existing"])), ("pass", 1))
        self.write(root, {"a.py": self.BIG.replace("a, b, c", "a, b, c, d"), "b.py": self.BIG.replace("f(", "g(")})
        self.assertEqual(self.found(root, since="HEAD"), [("max-args", "a.py", "f"), ("max-args", "b.py", "g")])

    def git(self, root, *args):
        subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True, capture_output=True)

    def test_methods_of_two_classes_are_told_apart(self):
        text = "class A { save(a, b, c) {} }\nclass B { save(a) {} }\n"
        root = self.project({"a.ts": text}, TINY)
        self.commit(root)
        self.write(root, {"a.ts": "class A { save(a) {} }\nclass B { save(a, b, c) {} }\n"})
        self.assertEqual(self.found(root, since="HEAD"), [("max-args", "a.ts", "B.save")])

    def test_moving_a_file_or_shrinking_a_cycle_is_not_new(self):
        root = self.project({"a.py": self.BIG, "broken.py": "x = 1\ndef (:\n", "c1.py": "import c2\n", "c2.py": "import c3\nimport c1\n", "c3.py": "import c1\n"}, TINY)
        self.commit(root)
        (root / "a.py").rename(root / "moved.py")
        self.write(root, {"c2.py": "import c1\n", "broken.py": "x = 1\ny = 2\ndef (:\n"})
        (root / "link.py").symlink_to("moved.py")
        self.assertEqual(self.found(root, since="HEAD"), [])
        self.git(root, "add", "-A")
        self.assertEqual(self.found(root, since="HEAD"), [])

    def test_it_compares_with_where_the_branch_started(self):
        root = self.project({"a.py": self.BIG}, TINY)
        self.commit(root)
        self.git(root, "branch", "work")
        self.write(root, {"a.py": "x = 1\n"})
        self.git(root, "commit", "-qam", "fixed on the base branch")
        self.git(root, "tag", "base")
        self.git(root, "checkout", "-q", "work")
        self.assertEqual(self.found(root, since="base"), [])

    def test_a_change_cannot_loosen_the_rules_that_judge_it(self):
        root = self.project({"a.py": "x = 1\n"}, TINY)
        self.commit(root)
        self.write(root, {"a.py": self.BIG, quality.CONFIG: json.dumps({"limits": {"max-args": 99}})})
        self.assertEqual(self.found(root, since="HEAD"), [("max-args", "a.py", "f")])
        self.assertEqual(self.found(root), [])


class CommandTests(QualityCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / "quality.py"), *map(str, args)], capture_output=True, text=True)

    def test_exit_codes_tell_a_finding_from_a_check_that_could_not_run(self):
        root = self.project({"a.py": "def f(a, b, c):\n    return a\n"}, TINY)
        self.assertEqual(self.run_cli("check", "--root", root).returncode, 1)
        self.assertEqual(self.run_cli("check", "--root", root, "--since", "nope").returncode, 2)
        self.write(root, {quality.CONFIG: '{"limits": {"max-arg": 2}}'})
        done = self.run_cli("check", "--root", root)
        self.assertEqual(done.returncode, 2)
        self.assertIn("limits.max-arg", done.stderr)
        self.write(root, {quality.CONFIG: '{"include": ["lib/*"]}'})
        self.assertEqual(self.run_cli("check", "--root", root).returncode, 2)
        self.write(root, {quality.CONFIG: "{}"})
        self.assertEqual(self.run_cli("check", "--root", root).returncode, 0)

    def test_history_shows_what_fails_often_and_what_grows(self):
        root = self.project({"a.py": "def f(a, b, c):\n    return a\n"}, TINY)
        log = root / "log.jsonl"
        for body in ("a", "a, b, c", "a, b, c, d"):
            self.write(root, {"a.py": f"def f({body}):\n    return a\n"})
            self.run_cli("check", "--root", root, "--history", log)
        rules = quality.trends(log)["rules"]
        self.assertEqual(rules["max-args"], {"runs": 3, "failures": 2, "first": 1, "last": 4,
                                             "flags": ["fails often: improve the instructions, or the rule", "growing"]})
        self.assertEqual(rules["max-file-lines"]["flags"], [])
        log.write_text("{}\n")
        self.assertEqual(self.run_cli("trends", "--history", log).returncode, 2)


if __name__ == "__main__":
    unittest.main()
