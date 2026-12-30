#!/usr/bin/env python3
"""Static validation tests for the formal-verification Claude Code plugin."""
from __future__ import annotations

import json
import pathlib
import py_compile
import unittest
import xml.etree.ElementTree as ET

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
REPO = PLUGIN.parents[1]

COMMANDS = [
    "formalize",
    "formalize-preflight",
    "formalize-assess",
    "formalize-intent",
    "formalize-approve",
    "formalize-review",
    "formalize-oracles",
    "formalize-spec",
    "formalize-prove",
    "formalize-verify",
    "formalize-status",
    "formalize-decide",
    "formalize-gate",
    "formalize-verify-skill",
    "formalize-quality",
]
AGENTS = [
    "intent-elicitor",
    "empirical-oracle-engineer",
    "spec-reviewer",
    "proof-adversary",
    "model-checker",
    "proof-auditor",
]
SCRIPTS = [
    "plan.py",
    "plan_html.py",
    "prove.py",
    "fetch_provers.py",
    "scan_repo.py",
    "check_preflight.py",
    "capture_evidence.py",
    "spec_mutate.py",
    "trust_gate.py",
    "proof_pack.py",
    "receipt.py",
    "status.py",
    "common.py",
    "runners.py",
    "gate.py",
    "approve.py",
    "guard.py",
    "test_gap.py",
    "verify_skill.py",
    "quality.py",
    "ts_scan.py",
]


def frontmatter(path: pathlib.Path) -> str:
    text = path.read_text()
    assert text.startswith("---\n"), f"missing frontmatter: {path}"
    return text.split("---\n", 2)[1]


class PluginStructureTests(unittest.TestCase):
    def test_manifest_and_marketplace(self):
        manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
        self.assertEqual(manifest["name"], "formal-verification")
        self.assertRegex(manifest["version"], r"^\d+\.\d+\.\d+$")
        self.assertTrue(manifest["description"])
        self.assertEqual(manifest["license"], "Apache-2.0")
        marketplace = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text())
        self.assertEqual(marketplace["name"], "formal-verification-plugins")
        entries = [p for p in marketplace["plugins"] if p["name"] == "formal-verification"]
        self.assertEqual(len(entries), 1)
        source = (REPO / entries[0]["source"]).resolve()
        self.assertEqual(source, PLUGIN.resolve())

    def test_commands_exist_with_frontmatter_and_expected_arguments(self):
        files = sorted(p.stem for p in (PLUGIN / "commands").glob("*.md"))
        self.assertEqual(files, sorted(COMMANDS))
        for name in COMMANDS:
            fm = frontmatter(PLUGIN / "commands" / f"{name}.md")
            self.assertIn("description:", fm, name)
            self.assertIn("argument-hint:", fm, name)
            text = (PLUGIN / "commands" / f"{name}.md").read_text()
            self.assertNotIn("VERIFICATION.json", text)
            if name not in ("formalize", "formalize-gate", "formalize-verify-skill", "formalize-quality"):
                self.assertIn("$name", text, name)

    def test_agents_exist_with_frontmatter(self):
        files = sorted(p.stem for p in (PLUGIN / "agents").glob("*.md"))
        self.assertEqual(files, sorted(AGENTS))
        for name in AGENTS:
            fm = frontmatter(PLUGIN / "agents" / f"{name}.md")
            self.assertIn(f"name: {name}", fm)
            self.assertIn("description:", fm)
            self.assertIn("tools:", fm)

    def test_skill_and_references_present(self):
        skill = (PLUGIN / "skills" / "formal-verification" / "SKILL.md").read_text()
        self.assertTrue(skill.startswith("---\n"))
        self.assertIn("name: formal-verification", skill)
        self.assertIn("description:", skill)
        for ref in ("methodology.md", "toolchains.md", "verdict-rules.md", "templates.md"):
            path = PLUGIN / "references" / ref
            self.assertTrue(path.exists() and len(path.read_text()) > 300, ref)

    def test_hooks_call_the_gate_the_guard_and_the_approval(self):
        hooks = json.loads((PLUGIN / "hooks/hooks.json").read_text())["hooks"]
        self.assertEqual(set(hooks), {"SessionStart", "UserPromptExpansion", "PreToolUse", "PostToolUse", "PostToolUseFailure", "Stop"})
        expected = {"UserPromptExpansion": ["approve"], "PreToolUse": ["gate", "guard"], "PostToolUse": ["gate", "guard"],
                    "PostToolUseFailure": ["gate", "guard"]}
        for event, entries in hooks.items():
            self.assertEqual([hook["args"] for entry in entries for hook in entry["hooks"]],
                             [[f"${{CLAUDE_PLUGIN_ROOT}}/scripts/{name}.py", "hook"] for name in expected.get(event, ["gate"])], event)
        options = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text())["userConfig"]
        self.assertEqual(options["commit_gate"]["default"], "observe")
        self.assertIs(options["check_on_finish"]["default"], False)

    def test_scripts_exist_and_compile(self):
        for name in SCRIPTS:
            path = PLUGIN / "scripts" / name
            self.assertTrue(path.exists(), name)
            py_compile.compile(str(path), doraise=True)
        for path in (PLUGIN / "scripts").glob("*.py"):
            self.assertTrue(path.stat().st_size > 0)

    def test_readme_and_assets(self):
        readme = (PLUGIN / "README.md").read_text()
        for name in COMMANDS:
            self.assertIn(f"/formal-verification:{name}", readme)
        self.assertIn("Telemetry", readme)
        self.assertIn("None.", readme)
        self.assertIn("PROVEN", readme)
        self.assertIn("formal-verification-plugins", readme)
        for media in ("report-glance.svg", "report-proof.svg"):
            path = PLUGIN / "assets" / "media" / media
            self.assertIn(f"assets/media/{media}", readme)
            svg = path.read_text()
            ET.fromstring(svg)
            self.assertNotIn("<script", svg.lower())
            self.assertNotIn("href=\"http", svg)
        for name in ("CHANGELOG.md", "LICENSE"):
            self.assertTrue((PLUGIN / name).exists(), name)

    def test_repo_docs_exist_for_readme_claims(self):
        # The README tells the reader where the companion white paper and results live.
        self.assertTrue((REPO / "docs" / "formal-verification-whitepaper.md").exists())
        self.assertTrue((REPO / "reference" / "RESULTS.md").exists())

    def test_pipeline_end_to_end_on_fixture(self):
        import hashlib
        import shutil
        import subprocess
        import sys
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            ws = pathlib.Path(td) / "workspace"
            (ws / "src").mkdir(parents=True)
            source = ws / "src" / "pricing.rs"
            source.write_text("pub fn total() {}\n")
            (ws / "verification").mkdir()
            (ws / "verification/approvers.json").write_text(json.dumps({"people": [{"name": "Ana", "github": "ana"}]}))
            def git(*args):
                return subprocess.run(["git", "-C", str(ws), "-c", "user.email=t@t", "-c", "user.name=t", "-c", "commit.gpgsign=false",
                                       *args], capture_output=True, text=True, check=True).stdout.strip()
            git("init", "-q")
            git("add", ".")
            git("commit", "-q", "-m", "baseline")
            def script(name, *args):
                return subprocess.run(
                    [sys.executable, str(PLUGIN / "scripts" / name), *args],
                    capture_output=True, text=True, timeout=60,
                )
            self.assertEqual(script("scan_repo.py", "--root", str(ws), "--name", "demo", "--out", str(ws / "verification/demo")).returncode, 0)
            self.assertEqual(script("check_preflight.py", "--root", str(ws), "--name", "demo", "--out", str(ws / "verification/demo")).returncode, 0)
            (ws / "verification/demo/evidence").mkdir(parents=True)
            (ws / "verification/demo/evidence/requirements.json").write_text(json.dumps([
                {"id": "R1", "module": "pricing", "statement": "Total", "critical": True, "status": "proven", "evidence": "proof"}
            ]))
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            (ws / "verification/demo/evidence/proof.json").write_text(json.dumps({
                "kind": "proof", "command": ["cargo", "verus", "verify"], "exit_code": 0, "errors": 0,
                "tool": "verus", "counts": {"passed": 1, "failed": 0, "skipped": 0},
                "source_hashes": {"src/pricing.rs": digest},
            }))
            (ws / "verification/demo/evidence/trust.json").write_text(json.dumps({
                "ok": True, "escapes": [], "findings": [], "trusted_boundaries": [],
                "verified_sources": [{"path": "src/pricing.rs", "current_sha256": digest}],
            }))
            (ws / "verification/demo/evidence/spec_mutation.json").write_text(json.dumps({
                "mutants": [{"id": "M1", "status": "killed", "tool": "verus"}],
                "summary": {"total": 1, "killed": 1, "survived": 0, "unviable": 0, "timeout": 0},
            }))
            (ws / "verification/demo/PLAN.json").write_text(json.dumps({
                "schema": "plan/v1", "name": "demo", "source_commit": git("rev-parse", "HEAD"), "intent": "Total.",
                "requirements": [{"id": "R1", "statement": "Total", "critical": True, "disposition": "prove",
                                  "entrypoint": {"file": "src/pricing.rs", "symbol": "total"},
                                  "files": ["src/pricing.rs"], "decisions": [], "evidence": "proof"}],
                "decisions": [], "flow": {"nodes": [], "edges": []}, "out_of_scope": [], "trusted_inputs": [],
                "readiness": {"plan_check": None, "reviews": []},
                "approvals": [],
            }))
            for who, family in (("a", "f1"), ("b", "f2")):
                script("plan.py", "--dir", str(ws / "verification/demo"), "record-review", "--reviewer", who, "--model-family", family,
                       "--verdict", "approve", "--by", "claude", "--role", "agent")
            script("plan.py", "--dir", str(ws / "verification/demo"), "mark-ready", "--by", "Ana", "--role", "author")
            script("plan.py", "--dir", str(ws / "verification/demo"), "approve", "--by", "Ana", "--role", "author")
            verdict = lambda: json.loads((ws / "verification/demo/VERDICT.json").read_text())["overall"]  # noqa: E731
            self.assertEqual(script("proof_pack.py", "--root", str(ws), "--name", "demo").returncode, 0)
            self.assertEqual(verdict(), "PARTLY PROVEN")      # typed reviewers and a command-line approval prove nothing
            (ws / "verification/reviews.json").write_text(json.dumps([{"user": {"login": "ana", "type": "User"}, "state": "APPROVED", "commit_id": "c1"}]))
            self.assertEqual(script("proof_pack.py", "--root", str(ws), "--name", "demo", "--pr-reviews", str(ws / "verification/reviews.json"),
                                    "--pr-head", "c1", "--pr-author", "bot").returncode, 0)
            self.assertEqual(verdict(), "PROVEN")
            self.assertEqual(script("receipt.py", "--root", str(ws), "--name", "demo").returncode, 0)
            self.assertIn("PROVEN", (ws / "verification/demo/RECEIPT.md").read_text())
            status = script("status.py", "--root", str(ws), "--name", "demo")
            self.assertEqual(status.returncode, 0)
            self.assertIn("PROVEN", status.stdout)

    def test_plan_commands_and_references_mention_person_only_gates(self):
        for name in ("formalize-intent", "formalize-review", "formalize-decide"):
            text = (PLUGIN / "commands" / f"{name}.md").read_text()
            self.assertIn("plan.py", text)
        intent = (PLUGIN / "commands" / "formalize-intent.md").read_text()
        self.assertIn("worked example", intent)
        self.assertNotIn("AskUserQuestion for the cards", intent)
        for name in COMMANDS:
            # a command that produces evidence or proof needs an approved plan first
            if name in ("formalize-oracles", "formalize-spec", "formalize-prove", "formalize-verify"):
                self.assertIn("approved", (PLUGIN / "commands" / f"{name}.md").read_text(), name)
        decide = (PLUGIN / "commands" / "formalize-decide.md").read_text()
        self.assertIn("never", decide)
        self.assertIn("Gobra", (PLUGIN / "references" / "toolchains.md").read_text())
        self.assertIn("Which layers each requirement needs", (PLUGIN / "references" / "methodology.md").read_text())
        self.assertEqual(json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text())["version"], "1.7.0")
        self.assertIn("## 1.2.0", (PLUGIN / "CHANGELOG.md").read_text())

    def test_oracle_instructions_carry_the_five_test_quality_rules(self):
        rules = (
            "1. Test behaviour a caller or user can see, not internals or exact markup.",
            "2. An oracle must not call the code it checks. A restated formula is allowed, but needs hand-worked examples beside it.",
            "3. Mock only what you do not control, and say what the mock leaves out.",
            "4. Test only what the plan lists.",
            "5. Remove a test only with proof that nothing is lost.",
        )
        for path in ("commands/formalize-oracles.md", "agents/empirical-oracle-engineer.md"):
            text = (PLUGIN / path).read_text()
            self.assertIn("\n## Test-quality rules\n", text, path)
            section = text.split("\n## Test-quality rules\n", 1)[1].split("\n## ", 1)[0]
            for rule in rules:
                self.assertIn(f"\n{rule}\n", section, path)
            self.assertIn("legacy pricing oracle", section, path)
            self.assertIn("test_gap.py", section, path)
            self.assertIn("--baseline", section, path)
        command = (PLUGIN / "commands/formalize-oracles.md").read_text()
        self.assertIn("The reference must share no code with the subject.", command)


if __name__ == "__main__":
    unittest.main()
