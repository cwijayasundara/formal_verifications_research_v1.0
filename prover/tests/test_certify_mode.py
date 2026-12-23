"""The opt-in --certify mode: checker results, cache behaviour and CLI."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from proverlib import checker, py_frontend
from proverlib.certificate import CertificateError
from proverlib.checker import check_functions

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "prover" / "examples"


def run_cli(*args):
    cmd = [sys.executable, str(ROOT / "prover" / "proofcheck.py"), *map(str, args), "--json"]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return proc.returncode, json.loads(proc.stdout)


def check_source(source, **kwargs):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "m.py"
        path.write_text("from proverlib.contracts import ensures, requires\n\n" + source, encoding="utf-8")
        functions, diags = py_frontend.parse_file(str(path), "m.py")
        results, more = check_functions(functions, diags, **kwargs)
    return {r["name"]: r for r in results}, more


SIMPLE = '@ensures("result == x + 1")\ndef inc(x: int) -> int:\n    return 1 + x\n'


class PricingTests(unittest.TestCase):
    def test_pricing_is_certificate_checked_in_both_languages(self):
        for path in (EXAMPLES / "python" / "pricing.py", EXAMPLES / "ts" / "pricing.ts"):
            with self.subTest(path=path.name):
                code, report = run_cli(path, "--certify")
                self.assertEqual(code, 0, report)
                self.assertEqual([r["status"] for r in report["results"]], ["proved"] * 3)
                self.assertTrue(all(r["certificate_checked"] is True for r in report["results"]))
                certificates = [r["certificate"] for r in report["results"]]
                self.assertEqual([c["obligations"] for c in certificates], [1, 1, 3])
                for c in certificates:
                    self.assertEqual((c["solver"], c["checker"]), ("cvc5 1.5.0", "ethos 0.3.0"))

    def test_seeded_bugs_keep_their_counterexamples(self):
        for path in (EXAMPLES / "python" / "buggy_pricing.py", EXAMPLES / "ts" / "buggy_pricing.ts"):
            with self.subTest(path=path.name):
                code, certified = run_cli(path, "--certify")
                self.assertEqual(code, 1)
                self.assertEqual(certified, run_cli(path, "--no-cache")[1])
                self.assertEqual(certified["summary"]["counterexample"], 3)
                self.assertFalse(any(r["certificate_checked"] for r in certified["results"]))


class CertifyTests(unittest.TestCase):
    def test_default_mode_is_not_certificate_checked(self):
        with mock.patch.object(checker, "certify_query", side_effect=AssertionError("must not run")):
            results, _ = check_source(SIMPLE)
        self.assertEqual(results["inc"]["status"], "proved")
        self.assertIs(results["inc"]["certificate_checked"], False)
        self.assertNotIn("certificate", results["inc"])

    def test_cache_is_neither_read_nor_written(self):
        with tempfile.TemporaryDirectory() as cache:
            options = {"use_cache": True, "cache_dir": cache}
            results, _ = check_source(SIMPLE, certify=True, **options)
            self.assertIs(results["inc"]["certificate_checked"], True)
            self.assertEqual(list(Path(cache).iterdir()), [])

            check_source(SIMPLE, **options)
            self.assertEqual(check_source(SIMPLE, **options)[0]["inc"]["cache"], "hit")
            error = CertificateError("certificate_rejected", "error", "no")
            with mock.patch.object(checker, "certify_query", side_effect=error):
                results, _ = check_source(SIMPLE, certify=True, **options)
            self.assertEqual((results["inc"]["status"], results["inc"]["cache"]), ("error", "miss"))

    def test_every_failure_kind_blocks_proved(self):
        for code, status in (
            ("certificate_missing", "unknown"),
            ("certificate_incomplete", "unknown"),
            ("certificate_rejected", "error"),
            ("certificate_tool_error", "error"),
        ):
            with self.subTest(code=code):
                error = CertificateError(code, status, "why")
                with mock.patch.object(checker, "certify_query", side_effect=error):
                    results, _ = check_source(SIMPLE, certify=True)
                result = results["inc"]
                self.assertEqual(result["status"], status)
                self.assertIs(result["certificate_checked"], False)
                self.assertEqual([d["code"] for d in result["diagnostics"]], [code])

    def test_one_uncertified_obligation_blocks_the_function(self):
        real = checker.certify_query
        calls = []

        def fail_last(*args):
            calls.append(args)
            if len(calls) == 3:
                raise CertificateError("certificate_missing", "unknown", "why")
            return real(*args)

        functions, _ = py_frontend.parse_file(str(EXAMPLES / "python" / "pricing.py"), "pricing.py")
        order_total = [f for f in functions if f["name"] == "order_total"]
        others = [f for f in functions if f["name"] != "order_total"]
        with mock.patch.object(checker, "certify_query", side_effect=fail_last):
            for f in others:
                f["line"] += 1000  # check order_total first
            results, _ = check_functions(order_total + others, certify=True)
        self.assertEqual(results[0]["name"], "order_total")
        self.assertEqual((results[0]["status"], results[0]["certificate_checked"]), ("unknown", False))

    def test_missing_tools_exit_one(self):
        with tempfile.TemporaryDirectory() as empty:
            code, report = run_cli(EXAMPLES / "python" / "pricing.py", "--certify", "--cert-tools", empty)
        self.assertEqual(code, 1)
        self.assertEqual(report["summary"]["proved"], 0)
        self.assertEqual({d["code"] for r in report["results"] for d in r["diagnostics"]}, {"certificate_tool_error"})


class CoverageTests(unittest.TestCase):
    """Language features beyond the pricing examples."""

    CASES = {
        "div_bound": '@requires("x >= 0")\n@ensures("result <= x and 7 * result <= x")\ndef f(x: int) -> int:\n    return x // 7\n',
        "mod_range": '@ensures("result >= 0 and result < 7")\ndef f(x: int) -> int:\n    return x % 7\n',
        "div_mod": '@ensures("result == x")\ndef f(x: int) -> int:\n    return 7 * (x // 7) + x % 7\n',
        "negative_literal": '@requires("x <= -3")\n@ensures("result >= 3")\ndef f(x: int) -> int:\n    return -x\n',
        "boolean": '@ensures("result == (not (a and b))")\ndef f(a: bool, b: bool) -> bool:\n    return (not a) or (not b)\n',
        "if_then_else": '@ensures("result >= x and result >= y and (result == x or result == y)")\ndef f(x: int, y: int) -> int:\n    return x if x >= y else y\n',
        "square": '@ensures("result >= 0")\ndef f(x: int) -> int:\n    return x * x\n',
        "local_binding": '@requires("x > 1")\n@ensures("result > 4")\ndef f(x: int) -> int:\n    y = x + 1\n    return y + y\n',
    }

    def test_features_are_certificate_checked(self):
        for name, source in self.CASES.items():
            with self.subTest(case=name):
                results, diags = check_source(source, certify=True)
                self.assertEqual(diags, [])
                self.assertEqual((results["f"]["status"], results["f"]["certificate_checked"]), ("proved", True), results)

    def test_name_of_a_solver_function_is_unknown_not_proved(self):
        # Z3 accepts a parameter called `div`; cvc5 refuses it, so there is no proof.
        source = '@requires("div >= 0")\n@ensures("result <= div")\ndef f(div: int, abs: int, pi: int) -> int:\n    return div // 2\n'
        first, _ = check_source(source, certify=True)
        second, _ = check_source(source, certify=True)
        self.assertEqual(first, second)  # no temporary paths in messages
        self.assertEqual((first["f"]["status"], first["f"]["certificate_checked"]), ("unknown", False))
        self.assertEqual([d["code"] for d in first["f"]["diagnostics"]], ["certificate_missing"])

    def test_opaque_and_unfolded_calls(self):
        source = (
            '@ensures("result >= 0")\ndef callee(x: int) -> int:\n    return 5\n\n'
            '@ensures("result == 5")\ndef caller(x: int) -> int:\n    return callee(x)\n'
        )
        results, _ = check_source(source, certify=True)
        self.assertEqual((results["caller"]["status"], results["caller"]["certificate_checked"]), ("counterexample", False))
        results, _ = check_source(source, certify=True, unfold=["callee"])
        self.assertEqual((results["caller"]["status"], results["caller"]["certificate_checked"]), ("proved", True))


if __name__ == "__main__":
    unittest.main()
