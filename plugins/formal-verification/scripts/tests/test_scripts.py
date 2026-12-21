#!/usr/bin/env python3
"""Unit and CLI tests for the formal-verification plugin scripts."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1]


def run(script: str, *args: str, cwd: pathlib.Path | None = None, check: bool = False):
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / script), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if check and proc.returncode != 0:
        raise AssertionError(f"{script} failed ({proc.returncode}): {proc.stderr}\n{proc.stdout}")
    return proc


def sha(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ScriptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_scan_repo_ranks_risk_candidates(self):
        (self.root / "src/auth").mkdir(parents=True)
        (self.root / "src/auth/token.rs").write_text("fn issue() {}\n" * 10)
        (self.root / "src/billing").mkdir(parents=True)
        (self.root / "src/billing/pricing.rs").write_text("fn total() {}\n" * 6)
        (self.root / "docs").mkdir()
        (self.root / "docs/readme.md").write_text("# docs\n")
        (self.root / "tests").mkdir()
        (self.root / "tests/auth_test.rs").write_text("fn test() {}\n")
        out = self.root / "verification" / "demo"
        res = run("scan_repo.py", "--root", str(self.root), "--name", "demo", "--out", str(out), check=True)
        self.assertIn("ASSESSMENT", res.stdout.upper())
        data = json.loads((out / "assessment.json").read_text())
        self.assertEqual(data["name"], "demo")
        tiers = {c["path"]: c["tier"] for c in data["candidates"]}
        self.assertTrue(any("auth" in p for p in tiers))
        auth_candidates = [c for c in data["candidates"] if "auth" in c["path"]]
        self.assertGreaterEqual(max(c["tier"] for c in auth_candidates), 2)
        pricing = [c for c in data["candidates"] if "pricing" in c["path"]][0]
        self.assertIn("Verus", pricing["suggested_backend"])
        self.assertTrue((out / "ASSESSMENT.md").exists())

    def test_check_preflight_reports_toolchains(self):
        (self.root / "Cargo.toml").write_text("[package]\nname='x'\nversion='0.1.0'\n")
        out = self.root / "verification" / "demo"
        run("check_preflight.py", "--root", str(self.root), "--name", "demo", "--out", str(out), check=True)
        data = json.loads((out / "preflight.json").read_text())
        self.assertIn("python3", data["tools"])
        self.assertTrue(data["tools"]["python3"]["available"])
        self.assertIn("Cargo.toml", data["manifests"])
        self.assertTrue((out / "PREFLIGHT.md").exists())

    def test_capture_evidence_records_exit_output_and_hashes(self):
        (self.root / "src").mkdir()
        source = self.root / "src/a.py"
        source.write_text("x = 1\n")
        out = self.root / "verification/demo/evidence/oracles.json"
        res = run(
            "capture_evidence.py",
            "--root", str(self.root),
            "--kind", "oracles",
            "--out", str(out),
            "--track", "src/a.py",
            "--", sys.executable, "-c", "print('ok evidence')",
            check=True,
        )
        data = json.loads(out.read_text())
        self.assertEqual(data["kind"], "oracles")
        self.assertEqual(data["exit_code"], 0)
        self.assertIn("ok evidence", data["stdout_tail"])
        self.assertEqual(data["source_hashes"]["src/a.py"], sha(source))
        self.assertIn("duration_sec", data)
        # A failing command is recorded, not hidden; the capture tool itself exits 0.
        out2 = self.root / "verification/demo/evidence/proof.json"
        res2 = run(
            "capture_evidence.py",
            "--root", str(self.root),
            "--kind", "proof",
            "--out", str(out2),
            "--track", "src/a.py",
            "--", sys.executable, "-c", "import sys; print('bad'); sys.exit(3)",
            check=True,
        )
        data2 = json.loads(out2.read_text())
        self.assertEqual(data2["exit_code"], 3)
        self.assertIn("bad", data2["stdout_tail"])

    def test_spec_mutate_classifies_killed_survived_unviable(self):
        work = self.root / "workspace"
        work.mkdir()
        (work / "a.txt").write_text("x>=y\n")
        command = [
            sys.executable,
            "-c",
            "import sys; sys.exit(0 if open('a.txt').read()=='x>=y\\n' else 1)",
        ]
        plan = {
            "command": command,
            "mutants": [
                {"id": "M1-killed", "file": "a.txt", "find": ">=", "replace": ">", "description": "flip operator"},
                {"id": "M2-survived", "file": "a.txt", "find": "x", "replace": "x", "description": "no-op edit"},
                {"id": "M3-unviable", "file": "a.txt", "find": "missing", "replace": "z", "description": "missing pattern"},
            ],
        }
        plan_path = self.root / "plan.json"
        plan_path.write_text(json.dumps(plan))
        out = self.root / "spec_mutation.json"
        run("spec_mutate.py", "--workspace", str(work), "--plan", str(plan_path), "--out", str(out), check=True)
        data = json.loads(out.read_text())
        statuses = {m["id"]: m["status"] for m in data["mutants"]}
        self.assertEqual(statuses["M1-killed"], "killed")
        self.assertEqual(statuses["M2-survived"], "survived")
        self.assertEqual(statuses["M3-unviable"], "unviable")
        self.assertEqual(data["summary"]["killed"], 1)
        self.assertEqual(data["summary"]["survived"], 1)
        self.assertEqual(data["summary"]["unviable"], 1)

    def test_trust_gate_pass_and_seeded_failures(self):
        (self.root / "src").mkdir()
        (self.root / "tests").mkdir()
        pricing = self.root / "src/pricing.rs"
        pricing.write_text("pub fn ok() {}\n")
        (self.root / "src/boundary.rs").write_text(
            "// TRUSTED: external text parsing sits outside the verified arithmetic core\n"
            "// TRUSTED-TEST: tests/boundary.rs::test_parse\n"
            "pub fn parse() {}\n"
        )
        (self.root / "tests/boundary.rs").write_text("#[test]\nfn test_parse() {}\n")
        config = {
            "verified_sources": [{"path": "src/pricing.rs", "sha256": sha(pricing)}],
            "scan_files": ["src/pricing.rs"],
            "trusted_roots": ["src"],
        }
        config_path = self.root / "trust-config.json"
        config_path.write_text(json.dumps(config))
        out = self.root / "trust.json"
        res = run("trust_gate.py", "--root", str(self.root), "--config", str(config_path), "--out", str(out))
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(out.read_text())
        self.assertTrue(data["ok"])
        self.assertEqual(data["escapes"], [])
        self.assertEqual(len(data["trusted_boundaries"]), 1)
        self.assertTrue(data["trusted_boundaries"][0]["test_exists"])

        # stale hash
        pricing.write_text("pub fn changed() {}\n")
        res = run("trust_gate.py", "--root", str(self.root), "--config", str(config_path), "--out", str(out))
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("hash mismatch", res.stderr.lower())
        # record current hash and add an escape
        run("trust_gate.py", "--root", str(self.root), "--config", str(config_path), "--out", str(out), "--update-hashes", check=True)
        pricing.write_text("pub fn changed() {}\nfn bad() { admit(); }\n")
        # manifest now stale again unless updated; update then escape should fail
        run("trust_gate.py", "--root", str(self.root), "--config", str(config_path), "--out", str(out), "--update-hashes", check=True)
        res = run("trust_gate.py", "--root", str(self.root), "--config", str(config_path), "--out", str(out))
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("escape", (res.stderr + res.stdout).lower())
        # missing justification / test
        (self.root / "src/boundary.rs").write_text("// TRUSTED:\npub fn parse() {}\n")
        res = run("trust_gate.py", "--root", str(self.root), "--config", str(config_path), "--out", str(out))
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("trusted", (res.stderr + res.stdout).lower())

    def _write_proof_fixture(self, *, trust_ok=True, survivor=False, critical_status="proven"):
        src = self.root / "src"
        src.mkdir(exist_ok=True)
        source = src / "pricing.rs"
        source.write_text("pub fn ok() {}\n")
        ev = self.root / "verification/demo/evidence"
        ev.mkdir(parents=True, exist_ok=True)
        requirements = [
            {"id": "R1", "module": "pricing", "statement": "Coupon formula", "critical": True, "status": critical_status, "evidence": "Verus"},
            {"id": "R2", "module": "pricing", "statement": "Shipping biconditional", "critical": True, "status": "proven", "evidence": "SPOTs"},
            {"id": "R3", "module": "pricing", "statement": "Boundary parser", "critical": False, "status": "tested", "evidence": "tests"},
            {"id": "R4", "module": "pricing", "statement": "Clock input", "critical": False, "status": "trusted", "evidence": "boundary"},
        ]
        (ev / "requirements.json").write_text(json.dumps(requirements))
        (ev / "proof.json").write_text(json.dumps({
            "kind": "proof", "command": "cargo verus verify", "exit_code": 0,
            "verified": 14, "errors": 0, "source_hashes": {"src/pricing.rs": sha(source)},
        }))
        mutants = [{"id": "M1", "status": "killed", "killer": "proof", "description": "clause flip"}]
        if survivor:
            mutants.append({"id": "M2", "status": "survived", "killer": "none", "description": "weak clause"})
        (ev / "spec_mutation.json").write_text(json.dumps({
            "mutants": mutants,
            "summary": {
                "total": len(mutants),
                "killed": sum(1 for m in mutants if m["status"] == "killed"),
                "survived": sum(1 for m in mutants if m["status"] == "survived"),
                "unviable": 0, "timeout": 0,
            },
        }))
        (ev / "trust.json").write_text(json.dumps({
            "ok": trust_ok,
            "escapes": [] if trust_ok else ["src/pricing.rs:1 admit("],
            "trusted_boundaries": [
                {"file": "src/boundary.rs", "line": 1, "justification": "external parsing", "test": "tests/boundary.rs::test_parse", "test_exists": True}
            ],
            "verified_sources": [{"path": "src/pricing.rs", "current_sha256": sha(source)}],
            "findings": [] if trust_ok else ["proof escape"],
        }))
        return ev

    def test_proof_pack_computes_verdicts_and_reports(self):
        self._write_proof_fixture()
        res = run("proof_pack.py", "--root", str(self.root), "--name", "demo", check=True)
        verdict = json.loads((self.root / "verification/demo/VERDICT.json").read_text())
        self.assertEqual(verdict["overall"], "PROVEN")
        self.assertEqual(verdict["verdicts"][0]["module"], "pricing")
        self.assertTrue((self.root / "verification/demo/VERIFICATION.md").exists())
        report = (self.root / "verification/demo/REPORT.html").read_text()
        self.assertIn("PROVEN", report)
        self.assertNotIn("http://", report.replace("http://www.w3.org", ""))

    def test_proof_pack_refuses_stale_failed_or_unapproved_evidence(self):
        ev = self._write_proof_fixture()
        # critical requirement only tested -> PARTLY
        reqs = json.loads((ev / "requirements.json").read_text())
        reqs[0]["status"] = "tested"
        (ev / "requirements.json").write_text(json.dumps(reqs))
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", check=True)
        self.assertEqual(json.loads((self.root / "verification/demo/VERDICT.json").read_text())["overall"], "PARTLY PROVEN")
        # stale source hash -> NOT PROVEN
        reqs[0]["status"] = "proven"
        (ev / "requirements.json").write_text(json.dumps(reqs))
        (self.root / "src/pricing.rs").write_text("pub fn changed() {}\n")
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", check=True)
        self.assertEqual(json.loads((self.root / "verification/demo/VERDICT.json").read_text())["overall"], "NOT PROVEN")
        # restore fixture, failed trust gate -> NOT PROVEN
        self.tmp.cleanup()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self._write_proof_fixture(trust_ok=False)
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", check=True)
        self.assertEqual(json.loads((self.root / "verification/demo/VERDICT.json").read_text())["overall"], "NOT PROVEN")
        # unapproved survivor -> NOT PROVEN; approved equivalent -> PARTLY PROVEN
        self.tmp.cleanup()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        ev = self._write_proof_fixture(survivor=True)
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", check=True)
        self.assertEqual(json.loads((self.root / "verification/demo/VERDICT.json").read_text())["overall"], "NOT PROVEN")
        (self.root / "verification/demo/approved_equivalents.json").write_text(json.dumps([
            {"id": "M2", "approved_by": "Chaminda", "reviewer_model_family": "different-family", "reason": "observer-equivalent"}
        ]))
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", check=True)
        self.assertEqual(json.loads((self.root / "verification/demo/VERDICT.json").read_text())["overall"], "PARTLY PROVEN")

    def test_receipt_generation_and_validation(self):
        self._write_proof_fixture()
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", check=True)
        run("receipt.py", "--root", str(self.root), "--name", "demo", check=True)
        receipt = self.root / "verification/demo/RECEIPT.md"
        self.assertTrue(receipt.exists())
        text = receipt.read_text()
        self.assertIn("## Verification Receipt", text)
        self.assertIn("PROVEN", text)
        self.assertIn("Proven", text)
        run("receipt.py", "--check", str(receipt), check=True)
        bad = self.root / "bad.md"
        bad.write_text("## Receipt\nno table\n")
        res = run("receipt.py", "--check", str(bad))
        self.assertNotEqual(res.returncode, 0)

    def test_status_next_command(self):
        out = self.root / "verification/demo"
        out.mkdir(parents=True)
        (out / "INTENT.md").write_text("# Intent\n")
        res = run("status.py", "--root", str(self.root), "--name", "demo", check=True)
        self.assertIn("/formal-verification:formalize-preflight demo", res.stdout)
        (out / "PREFLIGHT.md").write_text("# Preflight\n")
        res = run("status.py", "--root", str(self.root), "--name", "demo", check=True)
        self.assertIn("/formal-verification:formalize-assess demo", res.stdout)


if __name__ == "__main__":
    unittest.main()
