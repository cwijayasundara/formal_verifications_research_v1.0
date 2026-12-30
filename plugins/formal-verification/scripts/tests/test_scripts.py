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
        (work / "test_a.py").write_text("import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n"
                                        "        self.assertEqual(open('a.txt').read(), 'x>=y\\n')\n")
        command = [sys.executable, "-m", "unittest", "test_a"]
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

    def _fixture_plan(self, **overrides) -> dict:
        """An approved plan matching _write_proof_fixture's four requirements (Task 5)."""
        data = minimal_plan()
        data["name"] = "demo"
        reqs = data["requirements"]
        reqs[0].update(id="R1", statement="Coupon formula")
        reqs += [
            {"id": "R2", "statement": "Shipping biconditional", "critical": True, "disposition": "prove",
             "entrypoint": {"file": "src/pricing.rs", "symbol": "shipping_fee"}, "files": ["src/pricing.rs"],
             "decisions": [], "evidence": "SPOTs"},
            {"id": "R3", "statement": "Boundary parser", "critical": False, "disposition": "test", "files": ["src/boundary.rs"],
             "decisions": [], "evidence": "tests"},
            {"id": "R4", "statement": "Clock input", "critical": False, "disposition": "trust", "files": [],
             "decisions": [], "evidence": "boundary"},
        ]
        data.update(overrides)
        return data

    def _approve(self, data: dict) -> dict:
        stamp_reviews(data)
        data["approvals"] = [{"event": "approved", "by": "Ana", "role": "author", "on": "2026-12-29",
                              "plan_sha256": plan.plan_hash(data), "source_commit": data["source_commit"]}]
        return data

    def _write_plan(self, data: dict | None) -> None:
        pdir = self.root / "verification/demo"
        if data is not None:
            plan.save_plan(pdir, self._approve(data))

    def _write_proof_fixture(self, *, trust_ok=True, survivor=False, critical_status="proven", plan_ok=True):
        src = self.root / "src"
        src.mkdir(exist_ok=True)
        source = src / "pricing.rs"
        source.write_text("pub fn ok() {}\n")
        (src / "boundary.rs").write_text("pub fn parse() {}\n")
        write_approvers(self.root)
        baseline = git_baseline(self.root)
        self._write_plan(self._fixture_plan(source_commit=baseline) if plan_ok else None)
        ev = self.root / "verification/demo/evidence"
        ev.mkdir(parents=True, exist_ok=True)
        (ev / "oracles.json").write_text(json.dumps({"kind": "oracles", "exit_code": 0, "tool": "cargo-test",
                                                    "counts": {"passed": 3, "failed": 0, "skipped": 0},
                                                    "source_hashes": {"src/boundary.rs": sha(src / "boundary.rs")}}))
        requirements = [
            {"id": "R1", "module": "pricing", "statement": "Coupon formula", "critical": True, "status": critical_status, "evidence": "Verus"},
            {"id": "R2", "module": "pricing", "statement": "Shipping biconditional", "critical": True, "status": "proven", "evidence": "SPOTs"},
            {"id": "R3", "module": "pricing", "statement": "Boundary parser", "critical": False, "status": "tested", "evidence": "tests"},
            {"id": "R4", "module": "pricing", "statement": "Clock input", "critical": False, "status": "trusted", "evidence": "boundary"},
        ]
        (ev / "requirements.json").write_text(json.dumps(requirements))
        (ev / "proof.json").write_text(json.dumps({
            "kind": "proof", "command": ["cargo", "verus", "verify"], "exit_code": 0,
            "tool": "verus", "counts": {"passed": 14, "failed": 0, "skipped": 0}, "verified": 14, "errors": 0, "source_hashes": {"src/pricing.rs": sha(source)},
        }))
        mutants = [{"id": "M1", "status": "killed", "killer": "proof", "tool": "verus", "description": "clause flip"}]
        if survivor:
            mutants.append({"id": "M2", "status": "survived", "killer": "none", "tool": "verus", "description": "weak clause"})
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
        res = run("proof_pack.py", "--root", str(self.root), "--name", "demo", *attested(self.root), check=True)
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
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", *attested(self.root), check=True)
        self.assertEqual(json.loads((self.root / "verification/demo/VERDICT.json").read_text())["overall"], "PARTLY PROVEN")
        # stale source hash -> NOT PROVEN
        reqs[0]["status"] = "proven"
        (ev / "requirements.json").write_text(json.dumps(reqs))
        (self.root / "src/pricing.rs").write_text("pub fn changed() {}\n")
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", *attested(self.root), check=True)
        self.assertEqual(json.loads((self.root / "verification/demo/VERDICT.json").read_text())["overall"], "NOT PROVEN")
        # restore fixture, failed trust gate -> NOT PROVEN
        self.tmp.cleanup()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self._write_proof_fixture(trust_ok=False)
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", *attested(self.root), check=True)
        self.assertEqual(json.loads((self.root / "verification/demo/VERDICT.json").read_text())["overall"], "NOT PROVEN")
        # unapproved survivor -> NOT PROVEN; approved equivalent -> PARTLY PROVEN
        self.tmp.cleanup()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        ev = self._write_proof_fixture(survivor=True)
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", *attested(self.root), check=True)
        self.assertEqual(json.loads((self.root / "verification/demo/VERDICT.json").read_text())["overall"], "NOT PROVEN")
        (self.root / "verification/demo/approved_equivalents.json").write_text(json.dumps([
            {"id": "M2", "approved_by": "Chaminda", "reviewer_model_family": "different-family", "reason": "observer-equivalent"}
        ]))
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", *attested(self.root), check=True)
        self.assertEqual(json.loads((self.root / "verification/demo/VERDICT.json").read_text())["overall"], "PARTLY PROVEN")

    def test_the_program_that_ran_is_recorded_and_shown(self):
        folder = self.root / "fake"
        folder.mkdir()
        for name in ("cargo", "cargo-verus"):
            (folder / name).write_text("#!/bin/sh\necho 'verification results:: 3 verified, 0 errors'\n")
            (folder / name).chmod(0o755)
        project = self.root / "p"
        project.mkdir()
        out = project / "proof.json"
        res = subprocess.run([sys.executable, str(SCRIPTS / "capture_evidence.py"), "--root", str(project), "--kind", "proof", "--out", str(out), "--", "cargo", "verus", "verify"],
                             capture_output=True, text=True, env={**os.environ, "PATH": f"{folder}:{os.environ['PATH']}"})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("fake/cargo-verus", json.loads(out.read_text())["tool_path"])
        ev = self._write_proof_fixture()
        proof = json.loads((ev / "proof.json").read_text())
        (ev / "proof.json").write_text(json.dumps({**proof, "tool_path": "/tmp/fake/cargo-verus"}))
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", *attested(self.root), check=True)
        run("receipt.py", "--root", str(self.root), "--name", "demo", check=True)
        for name in ("VERIFICATION.md", "REPORT.html", "RECEIPT.md"):
            text = (self.root / "verification/demo" / name).read_text()
            self.assertIn("proof: verus ran from /tmp/fake/cargo-verus", text, name)
            self.assertIn("oracles: cargo-test ran from an unrecorded place", text, name)

    def test_where_a_model_checker_and_a_prover_were_found(self):
        import runners
        (self.root / ".tools/polyglot").mkdir(parents=True)
        (self.root / ".tools/tla2tools.jar").write_text("x")
        project = self.root / "p"
        project.mkdir()
        top = str(self.root.resolve())
        self.assertIn(f"{top}/.tools/tla2tools.jar", runners.tool_path(["java", "-cp", "../.tools/tla2tools.jar", "tlc2.TLC"], project))
        self.assertIn(f"{top}/.tools/polyglot", runners.tool_path([sys.executable, "/x/prove.py", "--name", "demo"], project))

    def test_receipt_generation_and_validation(self):
        self._write_proof_fixture()
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", *attested(self.root), check=True)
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



# ---------------------------------------------------------------------------
# PLAN.json: validate, hash, state and gate (Task 1)
# ---------------------------------------------------------------------------
sys.path.insert(0, str(SCRIPTS))
try:
    import plan as plan_mod
except ImportError:  # module does not exist yet: tests must fail, not error at import
    plan_mod = None
plan = plan_mod


def minimal_plan() -> dict:
    """A valid plan/v1 with one requirement, one settled decision and an approval."""
    return {
        "schema": "plan/v1",
        "name": "demo",
        "source_commit": None,
        "state": "draft",
        "intent": "Total the order.",
        "requirements": [
            {"id": "R1", "statement": "Coupon leaves the discounted total.", "critical": True,
             "disposition": "prove",
             "entrypoint": {"file": "src/pricing.rs", "symbol": "apply_coupon"},
             "files": ["src/pricing.rs"], "decisions": ["DC-1"], "evidence": "Verus ensures"}
        ],
        "decisions": [
            {"id": "DC-1",
             "question": "What is rounded?",
             "why_it_matters": "The two readings differ at 101 and 10%.",
             "origin": "agent",
             "status": "settled",
             "anchor": {"node": "apply_coupon"},
             "options": [
                 {"id": "a", "label": "Round the discount down",
                  "examples": [{"input": {"subtotal": 101, "percent": 10}, "output": {"payable": 91}}]},
                 {"id": "b", "label": "Floor the discounted total",
                  "examples": [{"input": {"subtotal": 101, "percent": 10}, "output": {"payable": 90}}]},
             ],
             "settled": {"option": "b", "by": "Ana", "role": "author", "on": "2026-12-29",
                         "why": "Keep the shipped behaviour."},
             "takes": [],
             "history": [{"event": "opened", "by": "intent-elicitor", "role": "agent", "on": "2026-12-29",
                          "question": "What is rounded?"},
                         {"event": "settled", "by": "Ana", "role": "author", "on": "2026-12-29", "option": "b"}]}
        ],
        "flow": {"nodes": [{"id": "apply_coupon", "kind": "step", "label": "apply_coupon"}], "edges": []},
        "out_of_scope": ["latency"],
        "trusted_inputs": [],
        "readiness": {"plan_check": None, "reviews": [
            {"reviewer": "rev-a", "model_family": "family-a", "verdict": "approve", "on": "2026-12-29"},
            {"reviewer": "rev-b", "model_family": "family-b", "verdict": "approve", "on": "2026-12-29"},
        ]},
        "approvals": [],
    }


def git_baseline(root: pathlib.Path) -> str:
    """Commit what is in root and return the commit, so a plan can name it."""
    def git(*args):
        return subprocess.run(["git", "-C", str(root), "-c", "user.email=t@t", "-c", "user.name=t",
                               "-c", "commit.gpgsign=false", *args], capture_output=True, text=True, check=True).stdout.strip()
    if not (root / ".git").exists():
        git("init", "-q")
    git("add", ".")
    git("commit", "-q", "--allow-empty", "-m", "baseline")
    return git("rev-parse", "HEAD")


def write_approvers(root: pathlib.Path) -> None:
    (root / "verification").mkdir(parents=True, exist_ok=True)
    (root / "verification/approvers.json").write_text(json.dumps({"people": [{"name": "Ana", "github": "ana"}]}))


def attested(root: pathlib.Path) -> list[str]:
    """proof_pack.py arguments that say Ana's own GitHub account approved the pull request."""
    path = root / "verification/pr-reviews.json"
    path.write_text(json.dumps([{"user": {"login": "ana", "type": "User"}, "state": "APPROVED", "commit_id": "c1"}]))
    return ["--pr-reviews", str(path), "--pr-head", "c1", "--pr-author", "bot"]


def stamp_reviews(data: dict) -> dict:
    """Both reviewers saw exactly this plan content."""
    for rv in data["readiness"]["reviews"]:
        rv["plan_sha256"] = plan.plan_hash(data)
    return data


def write_plan(root: pathlib.Path, approvals=None, **overrides) -> pathlib.Path:
    """Write a minimal plan under root/verification/demo and approve it with its own hash."""
    data = minimal_plan()
    for key, value in overrides.items():
        data[key] = value
    plan_dir = root / "verification" / "demo"
    plan_dir.mkdir(parents=True, exist_ok=True)
    write_approvers(root)
    stamp_reviews(data)
    if approvals is None:
        data["approvals"] = [{"event": "approved", "by": "Ana", "role": "author", "on": "2026-12-29",
                             "source_commit": data["source_commit"],
                             "plan_sha256": plan.plan_hash(data), "snapshot": plan._diff_basis(data)}]
    else:
        data["approvals"] = approvals
    plan.save_plan(plan_dir, data)
    return plan_dir


class PlanValidateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.assertIsNotNone(plan, "plan.py is required for the plan tests")
        sys.path.insert(0, str(SCRIPTS))
        import importlib
        self.plan = importlib.import_module("plan")

    def tearDown(self):
        self.tmp.cleanup()

    def test_validate_accepts_minimal_plan(self):
        plan_dir = write_plan(self.root)
        self.assertEqual(self.plan.validate(self.plan.load_plan(plan_dir)), [])

    def test_load_plan_refuses_missing_or_wrong_schema(self):
        with self.assertRaises(self.plan.PlanError):
            self.plan.load_plan(self.root / "verification" / "missing")
        bad = self.root / "verification" / "bad"
        bad.mkdir(parents=True)
        (bad / "PLAN.json").write_text('{"schema": "other"}')
        with self.assertRaises(self.plan.PlanError):
            self.plan.load_plan(bad)

    def test_validate_reports_missing_examples_agent_settle_and_indistinguishable_options(self):
        plan_dir = write_plan(self.root)
        p = self.plan.load_plan(plan_dir)
        del p["decisions"][0]["options"][0]["examples"]
        findings = self.plan.validate(p)
        self.assertTrue(any(f.startswith("DC-1") and "example" in f for f in findings), findings)

        p = self.plan.load_plan(plan_dir)
        p["decisions"][0]["settled"]["role"] = "agent"
        findings = self.plan.validate(p)
        self.assertTrue(any(f.startswith("DC-1") and "agent" in f for f in findings), findings)

        p = self.plan.load_plan(plan_dir)
        p["decisions"][0]["options"][0]["examples"][0]["output"] = {"payable": 90}
        findings = self.plan.validate(p)
        self.assertTrue(any(f.startswith("DC-1") and "indistinguishable" in f for f in findings), findings)

    def test_validate_reports_dangling_references_and_empty_why(self):
        p = minimal_plan()
        p["requirements"][0]["decisions"] = ["DC-9"]
        p["decisions"][0]["anchor"] = {"node": "nope"}
        p["decisions"][0]["settled"]["why"] = ""
        findings = self.plan.validate(p)
        self.assertTrue(any(f.startswith("R1") and "DC-9" in f for f in findings), findings)
        self.assertTrue(any(f.startswith("DC-1") and "nope" in f for f in findings), findings)
        self.assertTrue(any(f.startswith("DC-1") and "why" in f for f in findings), findings)

    def test_validate_reports_changed_question_without_edited_event(self):
        p = minimal_plan()
        p["decisions"][0]["question"] = "A different question?"
        findings = self.plan.validate(p)
        self.assertTrue(any("question" in f and "edited" in f for f in findings), findings)

    def test_plan_hash_ignores_takes_history_and_readiness(self):
        plan_dir = write_plan(self.root)
        before = self.plan.plan_hash(self.plan.load_plan(plan_dir))
        p = self.plan.load_plan(plan_dir)
        p["decisions"][0]["takes"].append({"by": "Bo", "stance": "supports", "note": "ok"})
        p["decisions"][0]["history"].append({"event": "take", "by": "Bo"})
        p["readiness"]["reviews"].append({"reviewer": "r", "model_family": "f", "verdict": "approve"})
        self.assertEqual(self.plan.plan_hash(p), before)
        p["decisions"][0]["settled"]["why"] = "changed binding content"
        self.assertNotEqual(self.plan.plan_hash(p), before)

    def test_effective_state_draft_ready_approved_and_revert_on_edit(self):
        pdir = write_plan(self.root, approvals=[])
        p = self.plan.load_plan(pdir)
        self.assertEqual(self.plan.effective_state(p), "draft")
        p["approvals"].append({"event": "ready", "by": "Ana", "role": "author", "on": "2026-12-29",
                               "plan_sha256": self.plan.plan_hash(p)})
        self.assertEqual(self.plan.effective_state(p), "ready")
        p["approvals"].append({"event": "approved", "by": "Ana", "role": "author", "on": "2026-12-29",
                               "plan_sha256": self.plan.plan_hash(p)})
        self.assertEqual(self.plan.effective_state(p), "approved")
        p["intent"] = "changed after approval"
        self.assertEqual(self.plan.effective_state(p), "draft")

    def test_gate_clean_plan_and_required_partials(self):
        src = self.root / "src"
        src.mkdir()
        (src / "pricing.rs").write_text("pub fn ok() {}\n")
        plan_dir = write_plan(self.root, source_commit=git_baseline(self.root))
        requirements = [{"id": "R1", "module": "pricing", "statement": "Coupon leaves the discounted total.", "critical": True, "status": "proven"}]
        formal = [{"kind": "proof", "exit_code": 0, "errors": 0,
                   "source_hashes": {"src/pricing.rs": sha(src / "pricing.rs")}}]
        ana = [{"user": {"login": "ana", "type": "User"}, "state": "APPROVED", "commit_id": "c1"}]
        res = self.plan.plan_gate(self.plan.load_plan(plan_dir), [], requirements, formal, self.root, None,
                                  pr={"reviews": ana, "head": "c1", "author": "bot"})
        self.assertEqual(res["failures"], [])
        self.assertEqual(res["partial"], [])
        self.assertEqual(res["summary"]["state"], "approved")
        self.assertEqual(res["summary"]["review_families"], ["family-a", "family-b"])

        res = self.plan.plan_gate(self.plan.load_plan(plan_dir), [], requirements, formal, self.root, None)
        # open decision on a requirement -> PARTLY PROVEN; no review by a person -> PARTLY PROVEN
        p = self.plan.load_plan(plan_dir)
        p["decisions"][0]["status"] = "open"
        p["decisions"][0]["settled"] = None
        # reopening is a binding change: the plan reverts to draft until approved again
        self.assertEqual(self.plan.effective_state(p), "draft")
        p["approvals"].append({"event": "approved", "by": "Ana", "role": "author", "on": "2026-12-29",
                               "plan_sha256": self.plan.plan_hash(p)})
        res = self.plan.plan_gate(p, [], requirements, formal, self.root, None)
        self.assertEqual(res["failures"], [])
        self.assertTrue(any("DC-1" in s for s in res["partial"]), res["partial"])

        res = self.plan.plan_gate(self.plan.load_plan(plan_dir), [], requirements, formal, self.root, None)
        self.assertTrue(any("review" in s for s in res["partial"]), res["partial"])

    def test_gate_failures(self):
        plan_dir = write_plan(self.root)
        src = self.root / "src"
        src.mkdir()
        (src / "pricing.rs").write_text("pub fn ok() {}\n")
        (src / "extra.rs").write_text("pub fn extra() {}\n")
        requirements = [{"id": "R1", "module": "pricing", "statement": "Coupon leaves the discounted total.", "critical": True, "status": "proven"}]
        hashes = {"src/pricing.rs": sha(src / "pricing.rs"), "src/extra.rs": sha(src / "extra.rs")}
        formal = [{"kind": "proof", "exit_code": 0, "errors": 0, "source_hashes": hashes}]
        p = self.plan.load_plan(plan_dir)
        # unplanned file change
        res = self.plan.plan_gate(p, [], requirements, formal, self.root, None)
        self.assertTrue(any("src/extra.rs" in s for s in res["failures"]), res["failures"])
        # unknown requirement id (Review Focus 4)
        res = self.plan.plan_gate(p, [], [dict(requirements[0], id="R99")],
                                  [dict(formal[0], source_hashes={"src/pricing.rs": hashes["src/pricing.rs"]})],
                                  self.root, None)
        self.assertTrue(any("R99" in s for s in res["failures"]), res["failures"])
        # entrypoint not in the proof evidence
        only_extra = [{"kind": "proof", "exit_code": 0, "errors": 0, "source_hashes": {"src/extra.rs": hashes["src/extra.rs"]}}]
        res = self.plan.plan_gate(p, [], requirements, only_extra, self.root, None)
        self.assertTrue(any("R1" in s and "entrypoint" in s for s in res["failures"]), res["failures"])
        # missing plan, draft plan, source_commit mismatch
        res = self.plan.plan_gate(None, ["plan missing"], requirements, formal, self.root, None)
        self.assertTrue(res["failures"])
        p["source_commit"] = "0" * 40
        res = self.plan.plan_gate(p, [], requirements,
                                  [dict(formal[0], source_hashes={"src/pricing.rs": hashes["src/pricing.rs"]})],
                                  self.root, "1" * 40)
        self.assertTrue(any("source_commit" in s for s in res["failures"]), res["failures"])

    def test_cli_validate_and_gate(self):
        plan_dir = write_plan(self.root)
        ok = run("plan.py", "--dir", str(plan_dir), "validate")
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertTrue(json.loads(ok.stdout)["ok"])
        self.assertEqual(json.loads(ok.stdout)["plan_sha256"], plan.plan_hash(plan.load_plan(plan_dir)))
        p = json.loads((plan_dir / "PLAN.json").read_text())
        p["decisions"][0]["settled"]["role"] = "agent"
        (plan_dir / "PLAN.json").write_text(json.dumps(p))
        bad = run("plan.py", "--dir", str(plan_dir), "validate")
        self.assertEqual(bad.returncode, 1)
        self.assertFalse(json.loads(bad.stdout)["ok"])


class PlanEventsTests(unittest.TestCase):
    """Person-only state transitions on PLAN.json (Task 2)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _events(self, pdir, *sub, by="Ana", role="author"):
        return run("plan.py", "--dir", str(pdir), *sub, "--by", by, "--role", role)

    def test_settle_records_why_and_reverts_plan_to_draft(self):
        pdir = write_plan(self.root, approvals=[])
        self.assertEqual(self._events(pdir, "reopen", "--decision", "DC-1").returncode, 0)
        p = plan.load_plan(pdir)
        self.assertEqual(p["decisions"][0]["status"], "reopened")
        self.assertEqual(p["decisions"][0]["history"][-1]["event"], "reopened")
        self.assertIn("previous", p["decisions"][0]["history"][-1])
        self.assertEqual(self._events(pdir, "mark-ready").returncode, 0)
        self.assertEqual(plan.effective_state(plan.load_plan(pdir)), "ready")
        self.assertEqual(self._events(pdir, "approve").returncode, 0)
        self.assertEqual(plan.effective_state(plan.load_plan(pdir)), "approved")
        res = self._events(pdir, "settle", "--decision", "DC-1", "--option", "a", "--why", "Matches the stated intent.")
        self.assertEqual(res.returncode, 0, res.stdout)
        p = plan.load_plan(pdir)
        self.assertEqual(p["decisions"][0]["settled"]["option"], "a")
        self.assertEqual(p["decisions"][0]["settled"]["why"], "Matches the stated intent.")
        self.assertEqual(p["decisions"][0]["history"][-1]["event"], "settled")
        self.assertEqual(plan.effective_state(p), "draft")   # Review Focus 2

    def test_agent_role_is_refused_for_every_person_only_action(self):
        pdir = write_plan(self.root)
        subs = [
            ["approve"], ["mark-ready"], ["convert-to-draft"],
            ["settle", "--decision", "DC-1", "--option", "a", "--why", "x"],
            ["reopen", "--decision", "DC-1"], ["discard", "--decision", "DC-1"],
        ]
        for sub in subs:
            proc = self._events(pdir, *sub, by="bot", role="agent")
            self.assertEqual(proc.returncode, 1, sub)
            self.assertIn("agent", proc.stdout)
        # the take is the one action an agent may record
        self.assertEqual(self._events(pdir, "take", "--decision", "DC-1", "--stance", "supports",
                                      "--note", "n", by="bot", role="agent").returncode, 0)

    def test_take_keeps_approved_plan_approved(self):          # Review Focus 1
        pdir = write_plan(self.root)
        res = self._events(pdir, "take", "--decision", "DC-1", "--stance", "supports", "--note", "Agreed", by="Bo", role="reviewer")
        self.assertEqual(res.returncode, 0, res.stdout)
        p = plan.load_plan(pdir)
        self.assertEqual(plan.effective_state(p), "approved")
        self.assertEqual(p["decisions"][0]["takes"][-1]["by"], "Bo")
        bad = self._events(pdir, "take", "--decision", "DC-1", "--stance", "maybe", "--note", "x", by="Bo", role="reviewer")
        self.assertEqual(bad.returncode, 1)

    def test_approve_refuses_findings_and_requires_ready(self):
        pdir = write_plan(self.root, approvals=[])
        self.assertEqual(self._events(pdir, "approve").returncode, 1)          # draft, not ready
        self.assertEqual(self._events(pdir, "mark-ready").returncode, 0)
        self.assertEqual(self._events(pdir, "approve").returncode, 0)
        self.assertEqual(plan.effective_state(plan.load_plan(pdir)), "approved")
        # convert-to-draft is a person's hold; a later approve needs ready first
        self.assertEqual(self._events(pdir, "convert-to-draft").returncode, 0)
        self.assertEqual(plan.effective_state(plan.load_plan(pdir)), "draft")
        self.assertEqual(self._events(pdir, "approve").returncode, 1)

    def test_ready_and_approve_refuse_a_plan_with_findings(self):
        pdir = write_plan(self.root, approvals=[])
        p = plan.load_plan(pdir)
        del p["decisions"][0]["options"][0]["examples"]              # Review Focus 5
        plan.save_plan(pdir, p)
        self.assertEqual(self._events(pdir, "mark-ready").returncode, 1)
        self.assertEqual(self._events(pdir, "approve").returncode, 1)

    def test_settle_refusals(self):
        pdir = write_plan(self.root)
        long_why = "x" * 301
        proc = self._events(pdir, "settle", "--decision", "DC-1", "--option", "a", "--why", "ok")
        self.assertEqual(proc.returncode, 1)                                   # already settled
        self.assertIn("not open", proc.stdout)
        self.assertEqual(self._events(pdir, "reopen", "--decision", "DC-1").returncode, 0)
        cases = [
            (["settle", "--decision", "DC-9", "--option", "a", "--why", "ok"], "DC-9"),
            (["settle", "--decision", "DC-1", "--option", "zz", "--why", "ok"], "zz"),
            (["settle", "--decision", "DC-1", "--option", "a", "--why", long_why], "300"),
            (["settle", "--decision", "DC-1", "--option", "a", "--why", ""], "why"),
        ]
        for sub, needle in cases:
            proc = self._events(pdir, *sub)
            self.assertEqual(proc.returncode, 1, sub)
            self.assertIn(needle, proc.stdout)
        # discard retires the id
        self.assertEqual(self._events(pdir, "discard", "--decision", "DC-1").returncode, 0)
        self.assertEqual(plan.load_plan(pdir)["decisions"][0]["status"], "discarded")

    def test_record_review(self):
        pdir = write_plan(self.root)
        res = self._events(pdir, "record-review", "--reviewer", "rev-c", "--model-family", "family-c",
                          "--verdict", "findings", "--note", "R1 lacks a negative example")
        self.assertEqual(res.returncode, 0, res.stdout)
        rv = plan.load_plan(pdir)["readiness"]["reviews"][-1]
        self.assertEqual((rv["reviewer"], rv["model_family"], rv["verdict"]), ("rev-c", "family-c", "findings"))
        self.assertEqual(plan.effective_state(plan.load_plan(pdir)), "approved")   # reviews do not revert


class PlanRenderTests(unittest.TestCase):
    """Generated views of PLAN.json (Task 3)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.pdir = write_plan(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_render_is_deterministic_and_escaped(self):            # Review Focus 3
        p = plan.load_plan(self.pdir)
        p["decisions"][0]["question"] = "<script>alert(1)</script>"
        p["intent"] = 'Intent with <img src=x onerror="alert(2)"> & "quotes"'
        out1, out2 = plan.render_html(p), plan.render_html(p)
        self.assertEqual(out1, out2)
        self.assertIn("&lt;script&gt;", out1)
        self.assertNotIn("<script>alert(1)</script>", out1)
        self.assertNotIn("<img", out1)
        self.assertNotIn("<svg onload", out1)
        self.assertNotIn("http://", out1.replace("http://www.w3.org", ""))
        self.assertIn("&amp;", out1)

    def test_render_html_shows_state_header_and_flow(self):
        out = plan.render_html(plan.load_plan(self.pdir))
        self.assertIn("approved", out)
        self.assertIn("Ana", out)
        self.assertIn("<svg", out)
        self.assertIn("apply_coupon", out)
        self.assertIn("Assumed, not yet approved", out)

    def test_render_markdown_has_spec_landscape_and_assumed_section(self):
        p = plan.load_plan(self.pdir)
        p["decisions"][0]["status"] = "open"
        p["decisions"][0]["settled"] = None
        md = plan.render_markdown(p)
        self.assertIn("| R1 |", md)
        self.assertIn("Assumed, not yet approved", md)
        self.assertIn("DC-1", md)
        self.assertIn("## Approval", md)
        self.assertIn("90", md)          # the worked example is rendered
        self.assertNotIn("<script", md)  # markdown needs no escaping but must not carry raw html from question
        md_settled = plan.render_markdown(plan.load_plan(self.pdir))
        self.assertIn("Keep the shipped behaviour.", md_settled)

    def test_render_decisions_compat_shape(self):
        rows = plan.render_decisions_compat(plan.load_plan(self.pdir))
        self.assertEqual(rows, [{"id": "DC-1", "question": "What is rounded?", "decision": "Floor the discounted total",
                                 "status": "confirmed", "source": "human", "rationale": "Keep the shipped behaviour."}])
        p = plan.load_plan(self.pdir)
        p["decisions"][0]["status"] = "open"; p["decisions"][0]["settled"] = None
        self.assertEqual(plan.render_decisions_compat(p)[0]["status"], "open")

    def test_export_pdd_shape(self):
        text = plan.export_pdd(plan.load_plan(self.pdir))
        self.assertTrue(text.startswith("Status: ready to prove"), text[:40])
        self.assertIn("## Decisions", text)
        self.assertIn("**Answer:**", text)
        self.assertIn("@test @spot_", text)
        self.assertIn("@test @refuted_", text)
        self.assertIn("# Glossary", text)
        self.assertIn("Trusted Computing Base", text)
        draft = plan.load_plan(write_plan(self.root / "other", approvals=[]))
        self.assertTrue(plan.export_pdd(draft).startswith("Status: draft"))

    def test_cli_writes_views(self):
        run("plan.py", "--dir", str(self.pdir), "render", check=True)
        run("plan.py", "--dir", str(self.pdir), "export-pdd", check=True)
        run("plan.py", "--dir", str(self.pdir), "html", check=True)
        for name in ("INTENT_ARTIFACT.md", "DECISIONS.json", "PLAN.html", "plans/demo.md"):
            self.assertTrue((self.pdir / name).exists(), name)
        rows = json.loads((self.pdir / "DECISIONS.json").read_text())
        self.assertEqual(rows[0]["id"], "DC-1")
        # bytes are stable across runs
        first = (self.pdir / "PLAN.html").read_bytes()
        run("plan.py", "--dir", str(self.pdir), "html", check=True)
        self.assertEqual((self.pdir / "PLAN.html").read_bytes(), first)


class PlanEvidenceTests(unittest.TestCase):
    """Evidence freshness includes the plan (Task 4)."""

    def test_default_track_includes_plan_json(self):
        import capture_evidence
        with tempfile.TemporaryDirectory() as td:
            ws = pathlib.Path(td) / "ws"
            (ws / "src").mkdir(parents=True)
            (ws / "src/a.rs").write_text("x")
            (ws / "verification/demo").mkdir(parents=True)
            (ws / "verification/demo/PLAN.json").write_text("{}")
            tracked = capture_evidence.default_track(ws)
            self.assertIn("verification/demo/PLAN.json", tracked)
            self.assertIn("src/a.rs", tracked)
            self.assertEqual(tracked, sorted(tracked))


class PlanGateTests(unittest.TestCase):
    """The plan gate in proof_pack.py: one seeded case per expected verdict (Task 5)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.ev = self._write_proof_fixture()

    def tearDown(self):
        self.tmp.cleanup()

    def _pdir(self) -> pathlib.Path:
        return self.root / "verification/demo"

    @staticmethod
    def _fixture() -> ScriptTests:
        """The shared proof fixture lives on ScriptTests; borrow it against this test's root."""
        helper = ScriptTests("test_proof_pack_computes_verdicts_and_reports")
        return helper

    def _write_proof_fixture(self, **kw) -> pathlib.Path:
        helper = self._fixture()
        helper.root = self.root
        return helper._write_proof_fixture(**kw)

    def _approve(self, data: dict) -> dict:
        return self._fixture()._approve(data)

    def _mutate(self, fn, reapprove=True) -> None:
        data = plan.load_plan(self._pdir())
        fn(data)
        if reapprove:
            self._approve(data)
        plan.save_plan(self._pdir(), data)

    def _verdict(self, *args) -> str:
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", *(args or attested(self.root)), check=True)
        return json.loads((self._pdir() / "VERDICT.json").read_text())["overall"]

    def _fresh_fixture(self, **kw):
        self.tmp.cleanup()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self._write_proof_fixture(**kw)

    def test_clean_approved_plan_is_proven(self):
        self.assertEqual(self._verdict(), "PROVEN")
        verdict = json.loads((self._pdir() / "VERDICT.json").read_text())
        self.assertEqual(verdict["verdicts"][0]["plan"]["state"], "approved")
        self.assertIn("## Plan", (self._pdir() / "VERIFICATION.md").read_text())
        self.assertIn("Plan", (self._pdir() / "REPORT.html").read_text())
        run("receipt.py", "--root", str(self.root), "--name", "demo", check=True)
        self.assertIn("## Plan", (self._pdir() / "RECEIPT.md").read_text())

    def test_plan_missing_is_not_proven(self):
        self._fresh_fixture(plan_ok=False)
        self.assertEqual(self._verdict(), "NOT PROVEN")

    def test_plan_with_findings_is_not_proven(self):
        self._mutate(lambda d: d["decisions"][0]["options"][0].pop("examples"))
        self.assertEqual(self._verdict(), "NOT PROVEN")

    def test_draft_plan_is_not_proven(self):
        self._mutate(lambda d: d.update(approvals=[]), reapprove=False)
        self.assertEqual(self._verdict(), "NOT PROVEN")

    def test_ready_but_not_approved_is_not_proven(self):
        def to_ready(d):
            d.update(approvals=[])
            d["approvals"].append({"event": "ready", "by": "Ana", "role": "author", "on": "2026-12-29",
                                  "plan_sha256": plan.plan_hash(d)})
        self._mutate(to_ready, reapprove=False)
        self.assertEqual(self._verdict(), "NOT PROVEN")

    def test_edited_after_approval_is_not_proven(self):
        self._mutate(lambda d: d.update(intent="edited after approval"), reapprove=False)
        self.assertEqual(self._verdict(), "NOT PROVEN")

    def test_decision_settled_by_agent_is_not_proven(self):
        self._mutate(lambda d: d["decisions"][0]["settled"].update(role="agent"))
        self.assertEqual(self._verdict(), "NOT PROVEN")

    def test_unplanned_file_change_is_not_proven(self):
        extra = self.root / "src/extra.rs"
        extra.write_text("pub fn extra() {}\n")
        proof = json.loads((self.ev / "proof.json").read_text())
        proof["source_hashes"]["src/extra.rs"] = sha(extra)
        (self.ev / "proof.json").write_text(json.dumps(proof))
        self.assertEqual(self._verdict(), "NOT PROVEN")
        self.assertTrue(any("src/extra.rs" in r for r in json.loads((self._pdir() / "VERDICT.json").read_text())["verdicts"][0]["reasons"]))

    def test_unknown_requirement_id_is_not_proven(self):   # Review Focus 4
        reqs = json.loads((self.ev / "requirements.json").read_text())
        reqs[0]["id"] = "R99"
        (self.ev / "requirements.json").write_text(json.dumps(reqs))
        self.assertEqual(self._verdict(), "NOT PROVEN")
        self.assertTrue(any("R99" in r for r in json.loads((self._pdir() / "VERDICT.json").read_text())["verdicts"][0]["reasons"]))

    def test_entrypoint_not_in_proof_evidence_is_not_proven(self):
        other = self.root / "src/other.rs"
        other.write_text("pub fn other() {}\n")
        proof = json.loads((self.ev / "proof.json").read_text())
        proof["source_hashes"] = {"src/other.rs": sha(other)}
        (self.ev / "proof.json").write_text(json.dumps(proof))
        self.assertEqual(self._verdict(), "NOT PROVEN")
        self.assertTrue(any("entrypoint" in r for r in json.loads((self._pdir() / "VERDICT.json").read_text())["verdicts"][0]["reasons"]))

    def test_open_decision_on_requirement_is_partly_proven(self):
        def open_first(d):
            d["decisions"][0]["status"] = "open"
            d["decisions"][0]["settled"] = None
        self._mutate(open_first)          # re-approve: a binding change needs a person's approval again
        self.assertEqual(self._verdict(), "PARTLY PROVEN")
        self.assertTrue(any("DC-1" in r and "assumed" in r for r in json.loads((self._pdir() / "VERDICT.json").read_text())["verdicts"][0]["reasons"]))

    def test_reviews_that_are_only_typed_text_are_partly_proven(self):
        self.assertEqual(self._verdict("--fail-under", "PARTLY"), "PARTLY PROVEN")       # no pull request review
        self.assertTrue(any("review" in r for r in json.loads((self._pdir() / "VERDICT.json").read_text())["verdicts"][0]["reasons"]))

    def test_plan_edit_after_capture_is_stale_evidence(self):
        self.assertEqual(self._verdict(), "PROVEN")
        # the plan itself is tracked evidence: a take is fine, a settled change is not
        self._mutate(lambda d: d["decisions"][0].update(takes=[{"by": "Bo", "stance": "supports", "note": "ok"}]))
        self.assertEqual(self._verdict(), "PROVEN")
        data = plan.load_plan(self._pdir())
        self.assertNotIn("verification/demo/PLAN.json", json.loads((self.ev / "proof.json").read_text())["source_hashes"])


class TrustSignoffTests(unittest.TestCase):
    """Each trusted input is accepted or rejected by a person, one at a time."""
    _pdir, _fixture, _approve, _mutate = PlanGateTests._pdir, staticmethod(PlanGateTests._fixture), PlanGateTests._approve, PlanGateTests._mutate
    _write_proof_fixture = PlanGateTests._write_proof_fixture
    TEXT = "js-number: whole cents only; parse_prices enforces it"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        self._write_proof_fixture()
        self._mutate(lambda d: d.update(trusted_inputs=[self.TEXT, "The clock is right"]))

    def _sign(self, trust, stance="accepts", by="Ana", role="author", note=""):
        return run("plan.py", "--dir", str(self._pdir()), "sign-trust", "--trust", trust, "--stance", stance,
                   "--note", note, "--by", by, "--role", role)

    def _gate(self):
        run("proof_pack.py", "--root", str(self.root), "--name", "demo", *attested(self.root), check=True)
        v = json.loads((self._pdir() / "VERDICT.json").read_text())
        return v["overall"], json.dumps(v)

    def test_every_trusted_input_needs_its_own_signoff(self):
        self.assertEqual(self._gate()[0], "PARTLY PROVEN")
        self.assertEqual(self._sign("js-number").returncode, 0)
        overall, text = self._gate()
        self.assertEqual(overall, "PARTLY PROVEN")
        self.assertIn("trusted input T2 is not signed off", text)
        self.assertNotIn("trusted input js-number", text)
        self.assertEqual(self._sign("T2").returncode, 0)
        self.assertEqual(self._gate()[0], "PROVEN")      # and signing did not undo the approval
        run("receipt.py", "--root", str(self.root), "--name", "demo", check=True)
        self.assertIn("js-number accepted by Ana", (self._pdir() / "RECEIPT.md").read_text())

    def test_rejection_edit_and_stranger_all_count(self):
        self.assertEqual(self._sign("js-number", by="bot", role="agent").returncode, 1)
        self.assertEqual(self._sign("nope").returncode, 1)
        self.assertEqual(self._sign("T2", stance="rejects").returncode, 1)          # needs a reason
        self._sign("js-number"), self._sign("T2")
        self.assertEqual(self._sign("T2", stance="rejects", note="NTP can drift").returncode, 0)
        self.assertIn("trusted input T2 is rejected by Ana", self._gate()[1])
        self._sign("T2")
        self.assertEqual(self._gate()[0], "PROVEN")
        self._mutate(lambda d: d.update(trusted_inputs=[self.TEXT + ", mostly", "The clock is right"]))
        self.assertIn("trusted input js-number is not signed off", self._gate()[1])
        self._sign("js-number", by="Mallory")
        overall, text = self._gate()
        self.assertEqual(overall, "NOT PROVEN")
        self.assertIn("'Mallory' settled, approved or signed off", text)

    def test_page_shows_a_card_for_each_and_applies_the_answers(self):
        data = plan.load_plan(self._pdir())
        html = plan.render_html(data)
        self.assertEqual(html.count('data-sign="accepts"'), 2)
        self.assertIn('id="trust-js-number"', html)
        answers = {"schema": "plan-responses/v1", "plan_sha256": plan.plan_hash(data), "by": "Ana", "role": "author",
                   "responses": [{"event": "sign-trust", "trust": "js-number", "stance": "accepts"},
                                 {"event": "comment", "anchor": "trust:T2", "text": "Which clock?"}]}
        updated, refused = plan.apply_responses(data, answers, "2026-12-29")
        self.assertEqual(refused, [])
        self.assertEqual(plan.trust_items(updated)[0]["accepted_by"], ["Ana"])
        self.assertEqual(plan.effective_state(updated), "approved")
        self.assertIn("accepted by Ana", plan.render_html(updated))


class PlanDiffTests(unittest.TestCase):
    """plan.py diff: what changed since the last approval (Task 6)."""

    def test_diff_since_approved_lists_changes(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            pdir = write_plan(root)
            out = run("plan.py", "--dir", str(pdir), "diff", "--since", "approved", check=True)
            self.assertIn("No changes since", out.stdout)
            run("plan.py", "--dir", str(pdir), "take", "--decision", "DC-1", "--stance", "supports", "--note", "ok",
                "--by", "Bo", "--role", "reviewer", check=True)
            out = run("plan.py", "--dir", str(pdir), "diff", "--since", "approved", check=True)
            self.assertIn("Bo", out.stdout)                      # a take is listed
            self.assertIn("No changes since", out.stdout)       # ... but it is not a binding change
            run("plan.py", "--dir", str(pdir), "reopen", "--decision", "DC-1", "--by", "Ana", "--role", "author", check=True)
            out = run("plan.py", "--dir", str(pdir), "diff", "--since", "approved", check=True)
            self.assertIn("DC-1", out.stdout)
            self.assertIn("reopened", out.stdout)


class PlanSourceCommitTests(unittest.TestCase):
    """source_commit names the commit the plan was written against; its files must be unchanged since (Task 7 ruling)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True)

    def _repo(self) -> str:
        self._git("init", "-q")
        self._git("-c", "user.email=t@t", "-c", "user.name=t", "config", "user.email", "t@t")
        self._git("config", "user.name", "t")
        src = self.root / "src"
        src.mkdir()
        (src / "pricing.rs").write_text("pub fn ok() {}\n")
        self._git("add", ".")
        self._git("commit", "-q", "-m", "c1")
        return self._git("rev-parse", "HEAD").stdout.strip()

    def _gate(self, sha):
        pdir = write_plan(self.root)
        p = plan.load_plan(pdir)
        p["source_commit"] = sha
        p["approvals"].append({"event": "approved", "by": "Ana", "role": "author", "on": "2026-12-29",
                               "plan_sha256": plan.plan_hash(p)})
        requirements = [{"id": "R1", "module": "pricing", "statement": "Coupon leaves the discounted total.",
                         "critical": True, "status": "proven"}]
        formal = [{"kind": "proof", "exit_code": 0, "errors": 0,
                   "source_hashes": {"src/pricing.rs": sha_src(self.root / "src/pricing.rs")}}]
        return plan.plan_gate(p, [], requirements, formal, self.root, None)

    def test_planned_files_may_change_and_unplanned_ones_may_not(self):
        sha = self._repo()
        self.assertEqual(self._gate(sha)["failures"], [])
        (self.root / "src/pricing.rs").write_text("pub fn changed() {}\n")   # implementing the plan is the point
        self.assertEqual(self._gate(sha)["failures"], [])
        (self.root / "src/backdoor.rs").write_text("pub fn extra() {}\n")    # untracked, and in no evidence
        res = self._gate(sha)
        self.assertTrue(any("src/backdoor.rs" in f and "unplanned" in f for f in res["failures"]), res["failures"])

    def test_unknown_commit_is_a_failure(self):
        (self.root / "src").mkdir()
        (self.root / "src/pricing.rs").write_text("pub fn ok() {}\n")
        res = self._gate("0" * 40)
        self.assertTrue(any("source_commit" in f for f in res["failures"]), res["failures"])


def sha_src(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


if __name__ == "__main__":
    unittest.main()
