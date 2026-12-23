"""Certificate screening, tampering and tool-failure tests."""

import re
import shutil
import stat
import tempfile
import unittest
from pathlib import Path

from proverlib import certificate, py_frontend
from proverlib.certificate import (
    CertificateError,
    CertTools,
    certify_query,
    check_proof,
    load_tools,
    produce_proof,
    screen_proof,
)
from proverlib.smt import build_query, call_obligations

PRICING = Path(__file__).resolve().parents[1] / "examples" / "python" / "pricing.py"


def pricing_query(name: str, index: int | None = None) -> str:
    functions, _ = py_frontend.parse_file(str(PRICING), "pricing.py")
    by_name = {f["name"]: f for f in functions}
    fn = by_name[name]
    obligation = None if index is None else call_obligations(fn, by_name)[index]
    return build_query(fn, by_name, set(), obligation).script


class CertificateCase(unittest.TestCase):
    def assert_code(self, code, status, call, *args):
        with self.assertRaises(CertificateError) as caught:
            call(*args)
        self.assertEqual((caught.exception.code, caught.exception.status), (code, status), str(caught.exception))
        return str(caught.exception)


class TamperTests(CertificateCase):
    """Each test changes the genuine proof of the nonlinear obligation."""

    @classmethod
    def setUpClass(cls):
        cls.tools = load_tools(None)
        cls.query = pricing_query("order_total", 1)
        cls.proof = produce_proof(cls.query, cls.tools, 10)
        cls.lines = cls.proof.splitlines()

    def rejected(self, proof, query=None):
        self.assertNotEqual((proof, query or self.query), (self.proof, self.query))
        return self.assert_code(
            "certificate_rejected", "error", check_proof, query or self.query, proof, self.tools, 10
        )

    def step_index(self, rule):
        return next(i for i, line in enumerate(self.lines) if f":rule {rule} " in line)

    def test_genuine_nonlinear_proof_is_accepted(self):
        self.assertIn(":rule arith_mult_", self.proof)
        check_proof(self.query, self.proof, self.tools, 10)

    def test_changed_rule(self):
        i = self.step_index("trans")
        lines = [*self.lines]
        lines[i] = lines[i].replace(":rule trans ", ":rule symm ")
        self.rejected("\n".join(lines))

    def test_changed_constant(self):
        self.assertIn("(<= percent 100)", self.proof)
        self.rejected(self.proof.replace("(<= percent 100)", "(<= percent 101)"))

    def test_changed_premise(self):
        i = max(i for i, line in enumerate(self.lines) if ":premises (" in line)
        lines = [*self.lines]
        lines[i] = re.sub(r":premises \(@p\d+", ":premises (@p1", lines[i])
        self.rejected("\n".join(lines))

    def test_deleted_step(self):
        i = self.step_index("arith_reduction")
        self.rejected("\n".join(self.lines[:i] + self.lines[i + 1 :]))

    def test_deleted_final_step(self):
        self.rejected("\n".join(self.lines[:-1]))

    def test_truncated_file(self):
        self.rejected(self.proof[: len(self.proof) // 2])

    def test_empty_file(self):
        self.rejected("")

    def test_added_false_assumption(self):
        self.rejected("(assume @p1 false)\n(step @p2 false :rule and_elim :premises (@p1) :args (0))\n")

    def test_valid_proof_of_another_query(self):
        other = pricing_query("shipping_fee")
        proof = produce_proof(other, self.tools, 10)
        check_proof(other, proof, self.tools, 10)
        self.rejected(proof)

    def test_genuine_proof_against_weakened_query(self):
        self.assertIn("(<= percent 100)", self.query)
        self.rejected(self.proof, self.query.replace("(<= percent 100)", "(<= percent 200)"))

    def test_trusted_step_is_incomplete(self):
        proof = "(step @p1 false :rule trust :args (false))\n"
        self.assert_code("certificate_incomplete", "unknown", check_proof, self.query, proof, self.tools, 10)

    def test_injected_include_of_unsound_rule(self):
        with tempfile.TemporaryDirectory() as tmp:
            evil = Path(tmp) / "evil.eo"
            evil.write_text("(declare-rule bad () :conclusion false)\n", encoding="utf-8")
            proof = f'(include "{evil}")\n(step @p1 false :rule bad)\n'
            query = Path(tmp) / "query.smt2"
            query.write_text(self.query, encoding="utf-8")
            path = Path(tmp) / "proof.cpc"
            path.write_text(proof, encoding="utf-8")
            # Ethos alone accepts this file, which is why screening exists.
            self.assertEqual(certificate.run_ethos(self.tools, query, path, 10), (0, "correct"))
            self.rejected(proof)

    def test_injected_reset(self):
        self.assertIn("reset", self.rejected("(reset)\n" + self.proof))

    def test_injected_declaration(self):
        self.assertIn("declare-const", self.rejected("(declare-const subtotal Int)\n" + self.proof))


class ScreeningTests(CertificateCase):
    def test_comment_lines_are_dropped(self):
        self.assertEqual(screen_proof("; note\n(step @p1 false :rule r)\n"), "(step @p1 false :rule r)\n")

    def test_bad_syntax_is_rejected(self):
        for text in (
            "(step @p1 false :rule r",
            "(step @p1 false :rule r))",
            "step",
            "()",
            "((step @p1))",
            "(step false :rule r)",
            "(define true () false)\n(step @p1 true :rule r)",
            "(define @t1 () false)",
            "(step @p1 false :rule r) ; (reset)",
            '(step @p1 "x" :rule r)',
            "(step @p1 |x| :rule r)",
            "(step @p1 f\u00e4lse :rule r)",
            "(step @p1 false :rule r)\x00",
            "(include evil.eo)\n(step @p1 false :rule bad)",
            "(set-option :x y)\n(step @p1 false :rule r)",
        ):
            with self.subTest(text=text):
                self.assert_code("certificate_rejected", "error", screen_proof, text)


class ToolTests(CertificateCase):
    QUERY = "(assert false)\n(check-sat)\n"
    GOOD = "printf 'unsat\\n(\\n(step @p1 false :rule r)\\n)\\n'"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def script(self, name, body):
        path = self.dir / name
        path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return str(path)

    def fake(self, cvc5=GOOD, ethos="echo correct"):
        return CertTools(self.script("cvc5", cvc5), self.script("ethos", ethos), str(self.dir / "cpc"))

    def test_fake_success_shape(self):
        self.assertEqual(certify_query(self.QUERY, self.fake(), 5), "(step @p1 false :rule r)\n")

    def test_solver_without_proof(self):
        for body in ("echo unknown", "echo sat", "true", "echo unsat", "printf 'unsat\\n(\\n'", "echo boom >&2; exit 1", "echo unsat; kill -9 $$"):
            with self.subTest(body=body):
                self.assert_code("certificate_missing", "unknown", certify_query, self.QUERY, self.fake(cvc5=body), 5)

    def test_solver_timeout(self):
        self.assert_code("certificate_missing", "unknown", certify_query, self.QUERY, self.fake(cvc5="exec sleep 30"), 0.2)

    def test_checker_must_say_exactly_correct(self):
        for body in ("echo incorrect", "echo 'not correct'", "echo 'correct maybe'", "echo correct; echo error", "true", "echo correct; exit 1", "echo correct; kill -9 $$"):
            with self.subTest(body=body):
                self.assert_code("certificate_rejected", "error", certify_query, self.QUERY, self.fake(ethos=body), 5)

    def test_checker_timeout_and_missing_binary(self):
        self.assert_code("certificate_tool_error", "error", check_proof, self.QUERY, "(step @p1 false :rule r)", self.fake(ethos="exec sleep 30"), 0.2)
        gone = CertTools(self.script("cvc5", self.GOOD), str(self.dir / "absent"), "x")
        self.assert_code("certificate_tool_error", "error", certify_query, self.QUERY, gone, 5)

    def test_missing_tools_directory(self):
        self.assert_code("certificate_tool_error", "error", load_tools, str(self.dir / "absent"))

    def test_wrong_version_and_altered_rules(self):
        real = Path(load_tools(None).cvc5).parent
        for name in ("cvc5", "ethos"):
            (self.dir / name).symlink_to(real / name)
        shutil.copytree(real / "cpc", self.dir / "cpc")
        load_tools(str(self.dir))
        with open(self.dir / "cpc" / "rules" / "Arith.eo", "a", encoding="utf-8") as handle:
            handle.write("(declare-rule bad () :conclusion false)\n")
        self.assertIn("rule files", self.assert_code("certificate_tool_error", "error", load_tools, str(self.dir)))
        (self.dir / "ethos").unlink()
        self.script("ethos", "echo 'This is ethos version 0.2.5.'")
        self.assertIn("version", self.assert_code("certificate_tool_error", "error", load_tools, str(self.dir)))


if __name__ == "__main__":
    unittest.main()
