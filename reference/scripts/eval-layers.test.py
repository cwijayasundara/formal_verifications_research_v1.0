#!/usr/bin/env python3
import contextlib
import importlib.util
import io
import json
import os
import pathlib
import signal
import sys
import tempfile
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent


def load_module():
    spec = importlib.util.spec_from_file_location("eval_layers", HERE / "eval-layers.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# A made-up crate and made-up defects. None of them comes from a real defect set.
LIB = """pub fn double(n: u64) -> u64 {
    n * 2
}

pub fn limit() -> u64 {
    10
}
"""
BOUNDARIES = """const CASES: &str = include_str!("../verification/plan/pricing/boundaries.json");

#[test]
fn limit_matches_the_plan() {
    assert_eq!(CASES.trim().parse(), Ok(mini::limit()));
}
"""
CAUGHT_BY_V1 = {
    "id": "SECRET-one", "module": "pricing", "file": "src/lib.rs", "find": "n * 2", "replace": "n * 3",
    "description": "SECRET doubles too much", "origin": "SECRET origin",
}
CAUGHT_BY_BOUNDARIES = dict(CAUGHT_BY_V1, id="SECRET-two", find="    10", replace="    11")
DOES_NOT_COMPILE = dict(CAUGHT_BY_V1, id="SECRET-three", replace="n * nothing")
DOES_NOT_APPLY = dict(CAUGHT_BY_V1, id="SECRET-four", find="SECRET pattern")
DEFECTS = [CAUGHT_BY_V1, CAUGHT_BY_BOUNDARIES, DOES_NOT_COMPILE, DOES_NOT_APPLY]


def make_crate(root: pathlib.Path) -> pathlib.Path:
    files = {
        "Cargo.toml": '[package]\nname = "mini"\nversion = "0.1.0"\nedition = "2021"\n',
        "Cargo.lock": 'version = 3\n\n[[package]]\nname = "mini"\nversion = "0.1.0"\n',
        "src/lib.rs": LIB,
        "tests/property.rs": "#[test]\nfn doubles() {\n    assert_eq!(mini::double(4), 8);\n}\n",
        "tests/differential.rs": "",
        "tests/auth_tests.rs": "",
        "tests/trusted_boundary.rs": "",
        "tests/boundaries.rs": BOUNDARIES,
        "verification/plan/pricing/boundaries.json": "10\n",
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


def fake_cargo(cmd, cwd, target):
    """The answers cargo gives for the made-up crate, without starting it."""
    lib = (cwd / "src/lib.rs").read_text()
    if cmd == ["cargo", "build"]:
        return int("nothing" in lib)
    if "boundaries" in cmd:
        return int("    11" in lib)
    return int("property" in cmd and "n * 3" in lib)


class EvalLayersTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_apply_replacement_requires_exactly_one_match(self):
        self.assertEqual(self.mod.apply_replacement("a >= b", ">=", ">"), "a > b")
        with self.assertRaises(ValueError):
            self.mod.apply_replacement("abc", "x", "y")
        with self.assertRaises(ValueError):
            self.mod.apply_replacement("x x", "x", "y")

    def test_defect_schema_has_twelve_entries(self):
        defects = self.mod.load_defects()
        self.assertEqual(len(defects), 12)
        ids = [d["id"] for d in defects]
        self.assertEqual(len(set(ids)), 12)
        for defect in defects:
            for key in ("id", "module", "file", "find", "replace", "description", "origin"):
                self.assertIn(key, defect)
            self.assertIn(defect["module"], ("pricing", "auth"))

    def test_summarize_counts_each_layer(self):
        def row(viable=True, v1=False, boundaries=False, examples=False, formal=False, timeouts=0):
            return {"viable": viable, "v1_detected": v1, "boundaries_detected": boundaries,
                    "examples_detected": examples, "formal_detected": formal, "v2_detected": v1 or formal,
                    "timeouts": timeouts}

        summary = self.mod.summarize([
            row(v1=True, boundaries=True, timeouts=2),
            row(boundaries=True),
            row(examples=True, formal=True),
            row(),
            row(viable=False, timeouts=1),
        ])
        self.assertEqual(summary, {
            "total": 4, "viable": 4, "unviable": 1, "v1": 1, "boundaries": 2, "empirical": 2,
            "v1_with_examples": 2, "formal": 1, "v2": 2, "v2_missed": 2,
            "timeouts": 3,
        })

    def test_results_recorded_before_viable_and_boundaries_existed_still_read(self):
        old = [
            {"id": "d1", "v1_detected": True, "examples_detected": False, "formal_detected": False, "v2_detected": True},
            {"id": "d2", "v1_detected": False, "examples_detected": True, "formal_detected": True, "v2_detected": True},
            {"id": "d3", "v1_detected": False, "examples_detected": False, "formal_detected": False, "v2_detected": False},
        ]
        summary = self.mod.summarize(old)
        for key, count in {"total": 3, "viable": 3, "v1": 1, "boundaries": 0, "empirical": 1,
                           "v1_with_examples": 2, "formal": 1, "v2": 2, "v2_missed": 1, "timeouts": 0}.items():
            self.assertEqual(summary[key], count, key)

    def test_a_command_that_never_ends_is_stopped_and_counts_as_failed(self):
        # the shell starts a child, as cargo starts a test binary
        loop = f"'{sys.executable}' -c 'while True: pass'; true"
        started = time.monotonic()
        with tempfile.TemporaryDirectory() as tmp:
            code = self.mod.run_cmd(["sh", "-c", loop], pathlib.Path(tmp), pathlib.Path(tmp), 0.5)
        self.assertEqual(code, self.mod.TIMED_OUT)
        self.assertNotEqual(code, 0)
        self.assertLess(time.monotonic() - started, 20)


class MadeUpCrateTests(unittest.TestCase):
    """The made-up crate, with every path of the script pointed away from the repository."""

    def setUp(self):
        self.mod = load_module()
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = pathlib.Path(holder.name).resolve()
        self.crate = make_crate(self.root / "crate")
        self.work = self.root / "work"
        self.work.mkdir()
        previous = tempfile.tempdir
        self.addCleanup(setattr, tempfile, "tempdir", previous)
        tempfile.tempdir = str(self.work)
        self.mod.EXAMPLES_RS = self.root / "pruned_examples.rs"
        self.mod.EXAMPLES_RS.write_text("")
        self.mod.SCRATCH_ROOT = self.root / "repository-scratch"
        self.mod.RESULTS_JSON = self.root / "layer-results.json"


def times_out_in(mod, name):
    """The fake cargo, except that the named command times out once a defect is in place."""
    def cargo(cmd, cwd, target):
        if name in cmd and (cwd / "src/lib.rs").read_text() != LIB:
            return mod.TIMED_OUT
        return fake_cargo(cmd, cwd, target)
    return cargo


class DefaultModeTests(MadeUpCrateTests):
    """No --defects, --crate or --counts-only: the known defects, and the results file."""

    def setUp(self):
        super().setUp()
        self.mod.REFERENCE = self.crate
        self.mod.DEFECTS_JSON = self.root / "known.json"
        self.mod.run_cmd = fake_cargo

    def run_main(self, defects):
        self.mod.DEFECTS_JSON.write_text(json.dumps({"defects": defects}))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.mod.main([])
        return code, out.getvalue()

    def test_a_complete_run_writes_the_results(self):
        code, _ = self.run_main([CAUGHT_BY_V1])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(self.mod.RESULTS_JSON.read_text())["summary"]["v2"], 1)

    def test_a_timeout_fails_the_run_and_writes_nothing(self):
        self.mod.RESULTS_JSON.write_text("earlier results")
        for name in ("build", "property", "boundaries", "pruned_examples", "verus"):
            with self.subTest(name):
                self.mod.run_cmd = times_out_in(self.mod, name)
                code, text = self.run_main([CAUGHT_BY_V1])
                self.assertIn("score not reliable: 1 timeouts", text)
                self.assertEqual(code, 1)
                self.assertEqual(self.mod.RESULTS_JSON.read_text(), "earlier results")

    def test_a_known_defect_that_does_not_compile_fails_the_run_and_writes_nothing(self):
        code, text = self.run_main([CAUGHT_BY_V1, DOES_NOT_COMPILE])
        self.assertIn("score not complete: 1 known defects do not compile", text)
        self.assertEqual(code, 1)
        self.assertFalse(self.mod.RESULTS_JSON.exists())


class SeparateDefectFileTests(MadeUpCrateTests):
    """--defects, --crate and --counts-only, on the made-up crate."""

    def run_main(self, *extra, defects=DEFECTS):
        path = self.root / "made-up.json"
        path.write_text(defects if isinstance(defects, str) else json.dumps({"defects": defects}))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                code = self.mod.main(["--stage", "v1", "--defects", str(path), "--crate", str(self.crate), *extra])
            except SystemExit as stop:
                code = stop.code
                print(stop.code)
        self.assertEqual(list(self.work.iterdir()), [], "the temporary directory must be removed")
        self.assertFalse(self.mod.SCRATCH_ROOT.exists(), "a separate defect must not reach the repository's scratch")
        self.assertFalse(self.mod.RESULTS_JSON.exists(), "a separate run must not write the results file")
        return code, out.getvalue()

    def assert_nothing_shown(self, text):
        for secret in ("SECRET", "lib.rs", "n * ", "nothing", "error[", "panicked", "Traceback"):
            self.assertNotIn(secret, text)

    def test_counts_only_with_real_cargo(self):
        code, text = self.run_main("--counts-only")
        self.assertIn("2 viable, 1 unviable, 1 errors, 0 timeouts", text)
        self.assertIn("1/2 detected by v1 empirical", text)
        self.assertIn("1/2 by the plan's boundary cases", text)
        self.assertIn("2/2 by either", text)
        self.assert_nothing_shown(text)
        self.assertEqual(code, 1, "a defect that does not apply is an error")

    def test_misses_are_a_result_and_not_an_error(self):
        self.mod.run_cmd = fake_cargo
        harmless = dict(CAUGHT_BY_V1, find="n * 2", replace="2 * n")
        code, text = self.run_main("--counts-only", defects=[harmless])
        self.assertIn("0/1 by either", text)
        self.assertEqual(code, 0)

    def test_a_crate_without_boundary_tests_detects_nothing_there(self):
        (self.crate / "tests/boundaries.rs").unlink()

        def cargo(cmd, cwd, target):
            self.assertNotIn("boundaries", cmd)
            return fake_cargo(cmd, cwd, target)

        self.mod.run_cmd = cargo
        code, text = self.run_main("--counts-only", defects=[CAUGHT_BY_V1, CAUGHT_BY_BOUNDARIES])
        self.assertIn("0/2 by the plan's boundary cases", text)
        self.assertIn("1/2 by either", text)
        self.assertEqual(code, 0)

    def test_a_broken_suite_stops_the_run_before_any_defect_is_scored(self):
        seen = []

        def cargo(cmd, cwd, target):
            seen.append((cwd / "src/lib.rs").read_text())
            return int("boundaries" in cmd)

        self.mod.run_cmd = cargo
        code, text = self.run_main("--counts-only")
        self.assertIn("the unchanged crate fails: boundaries", text)
        self.assertNotEqual(code, 0)
        self.assertEqual(set(seen), {LIB})

    def test_a_timeout_makes_the_score_unreliable(self):
        for name, counts in (("property", "1 viable, 0 unviable"), ("build", "0 viable, 1 unviable")):
            for extra in (["--counts-only"], []):
                with self.subTest(name, extra=extra):
                    self.mod.run_cmd = times_out_in(self.mod, name)
                    code, text = self.run_main(*extra, defects=[CAUGHT_BY_V1])
                    self.assertIn(f"{counts}, 0 errors, 1 timeouts", text)
                    self.assertIn("score not reliable: 1 timeouts", text)
                    self.assertEqual(code, 1)
                    if extra:
                        self.assert_nothing_shown(text)

    def test_a_clean_suite_that_times_out_says_so(self):
        self.mod.run_cmd = lambda cmd, cwd, target: self.mod.TIMED_OUT if "boundaries" in cmd else 0
        code, text = self.run_main("--counts-only")
        self.assertIn("the unchanged crate fails: boundaries (timed out after 300 s)", text)
        self.assertNotIn("v1 (timed out", text)
        self.assertNotEqual(code, 0)

    def test_an_exception_shows_no_defect(self):
        def cargo(cmd, cwd, target):
            if (cwd / "src/lib.rs").read_text() != LIB:
                raise RuntimeError("SECRET n * 3 in lib.rs")
            return 0

        self.mod.run_cmd = cargo
        code, text = self.run_main("--counts-only")
        self.assertIn("RuntimeError", text)
        self.assert_nothing_shown(text)
        self.assertEqual(code, 1)

    def test_a_terminated_run_leaves_nothing_behind(self):
        def cargo(cmd, cwd, target):
            os.kill(os.getpid(), signal.SIGTERM)
            return 0

        self.mod.run_cmd = cargo
        code, text = self.run_main("--counts-only")
        self.assertEqual(code, 128 + signal.SIGTERM)

    def test_an_unreadable_defect_file_shows_nothing_of_it(self):
        self.mod.run_cmd = fake_cargo
        for text_in in ("SECRET is not JSON", '{"SECRET": []}', '{"defects": ["SECRET"]}'):
            with self.subTest(text_in):
                code, text = self.run_main("--counts-only", defects=text_in)
                self.assert_nothing_shown(text)
                self.assertEqual(code, 1)

    def test_a_defect_cannot_name_a_file_outside_the_crate(self):
        self.mod.run_cmd = fake_cargo
        outside = self.root / "outside.rs"
        outside.write_text("n * 2")
        for name in (str(outside), "../outside.rs"):
            with self.subTest(name):
                code, text = self.run_main("--counts-only", defects=[dict(CAUGHT_BY_V1, file=name)])
                self.assertIn("0 viable, 0 unviable, 1 errors, 0 timeouts", text)
                self.assertEqual(outside.read_text(), "n * 2")

    def test_a_temporary_directory_inside_the_repository_is_refused(self):
        self.mod.run_cmd = fake_cargo
        self.mod.ROOT = self.root
        code, text = self.run_main("--counts-only")
        self.assertIn("inside the repository", text)
        self.assertNotEqual(code, 0)

    def test_without_counts_only_each_defect_is_listed(self):
        self.mod.run_cmd = fake_cargo
        code, text = self.run_main(defects=DEFECTS[:3])
        self.assertIn("SECRET-one | pricing | viable=True | v1=True", text)
        self.assertIn("SECRET-three | pricing | viable=False | v1=False", text)
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
