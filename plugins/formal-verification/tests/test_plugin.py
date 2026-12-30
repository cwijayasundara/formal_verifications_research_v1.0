#!/usr/bin/env python3
"""Static validation tests for the formal-verification Claude Code plugin."""
from __future__ import annotations

import itertools
import json
import pathlib
import py_compile
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
REPO = PLUGIN.parents[1]

sys.path.insert(0, str(PLUGIN / "scripts"))
import guard  # noqa: E402
import plan  # noqa: E402
import plan_build  # noqa: E402
import runners  # noqa: E402

COMMANDS = [
    "formalize",
    "formalize-build",
    "formalize-preflight",
    "formalize-assess",
    "formalize-intent",
    "formalize-approve",
    "formalize-accept",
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
    "plan-test-writer",
    "plan-coder",
    "app-tester",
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
    "verify.py",
    "plan_build.py",
]
BUILD = ["commands/formalize-build.md", "agents/plan-test-writer.md", "agents/plan-coder.md", "agents/app-tester.md", "references/build.md"]
BUILD_TOOLS = {"plan-test-writer": "Read, Write, Edit, Glob, Grep, Bash", "plan-coder": "Read, Write, Edit, Glob, Grep, Bash",
               "app-tester": "Read, Write, Bash"}


def frontmatter(path: pathlib.Path) -> str:
    text = path.read_text()
    assert text.startswith("---\n"), f"missing frontmatter: {path}"
    return text.split("---\n", 2)[1]


def fields(path: pathlib.Path) -> dict[str, str]:
    """The frontmatter as simple "key: value" lines, read strictly: anything YAML would read another way is an error."""
    out = {}
    for line in frontmatter(path).splitlines():
        key, colon, value = line.partition(": ")
        assert colon and re.fullmatch(r"[a-z-]+", key) and key not in out, f"{path.name}: {line}"
        quoted = re.fullmatch(r'"[^"\\]*"', value)
        assert value.strip() == value != "" and (quoted or not re.search(r": | #|:$", value) and value[0] not in "[]{}&*!|>'\"%@`#,?-"), f"{path.name}: {line}"
        out[key] = value.strip('"')
    return out


def script_lines(text: str) -> list[tuple[str, list[str]]]:
    """(script, the words after it) for each script of this plugin that the Markdown's code runs or names."""
    fences = re.findall(r"^```\w*\n(.*?)^```", text, re.M | re.S)
    prose = re.sub(r"^```.*?^```", "", text, flags=re.M | re.S)
    lines = [line for fence in fences for line in fence.replace("\\\n", " ").splitlines()] + re.findall(r"`([^`\n]+)`", prose)
    out = []
    for line in lines:
        try:
            words = shlex.split(line)
        except ValueError:                           # an apostrophe in prose
            words = line.split()
        for i, word in enumerate(words):
            name = word.rsplit("/", 1)[-1]
            if re.fullmatch(r"\w+\.py", name) and ("CLAUDE_PLUGIN_ROOT" in word or (PLUGIN / "scripts" / name).is_file()):
                out.append((name, list(itertools.takewhile(lambda w: w not in ("&&", ";", "|"), words[i + 1:]))))
    return out


def usage(script: str, *words: str) -> str:
    return subprocess.run([sys.executable, str(PLUGIN / "scripts" / script), *words, "--help"], capture_output=True, text=True, timeout=60).stdout


class BuildPathTests(unittest.TestCase):
    def test_every_new_file_has_valid_frontmatter(self):
        self.assertEqual(set(fields(PLUGIN / BUILD[0])), {"description", "argument-hint", "arguments"})
        for path in (*BUILD[1:4], "commands/formalize.md", "commands/formalize-status.md", "commands/formalize-approve.md", "commands/formalize-accept.md"):
            fields(PLUGIN / path)

    def test_agents_have_only_the_tools_they_need_and_names_the_guard_knows(self):
        for name, tools in BUILD_TOOLS.items():
            got = fields(PLUGIN / f"agents/{name}.md")
            self.assertEqual((got["name"], got["tools"]), (name, tools))
            self.assertEqual(set(got), {"name", "description", "tools"})         # a plugin agent cannot carry hooks or permissionMode
            self.assertIn(f"formal-verification:{name}", (PLUGIN / BUILD[0]).read_text())
            for file in ("src/a.py", "tests/test_a.py", "verification/demo/checks.json", "verification/demo/app-test/REPORT.md"):
                event = {"hook_event_name": "PreToolUse", "tool_name": "Write", "agent_type": f"formal-verification:{name}",
                         "tool_input": {"file_path": file}, "cwd": tempfile.gettempdir()}
                mine = {"plan-test-writer": ("tests/", "checks.json"), "plan-coder": ("src/",), "app-tester": ("app-test/",)}[name]
                self.assertEqual(guard.decide(event) is None, any(m in file for m in mine), (name, file))
        self.assertEqual(guard.TESTER, "plan-test-writer")

    def test_every_script_and_flag_in_the_build_files_exists(self):
        seen = set()
        for path in (*BUILD, "commands/formalize.md", "commands/formalize-status.md"):
            text = (PLUGIN / path).read_text()
            for script, words in script_lines(text):
                self.assertTrue((PLUGIN / "scripts" / script).is_file(), f"{path}: {script}")
                if not words:
                    continue
                top = usage(script)
                choices = re.search(r"\{([\w,-]+)\}", top)
                subs = [w for w in words if choices and w in choices[1].split(",")]
                self.assertTrue(subs or not choices or "--help" in words, f"{path}: {script} {' '.join(words)} names no command")
                known = set(re.findall(r"--[\w-]+", top + (usage(script, *(("--dir", "x") if script == "plan.py" else ()), subs[0]) if subs else "")))
                for flag in (w.strip("[]").split("=")[0] for w in words if w.strip("[]").startswith("--")):
                    self.assertIn(flag, known, f"{path}: {script} {' '.join(words)}")
                    seen.add((script, *subs[:1], flag))
            for file in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+)", text):
                self.assertTrue((PLUGIN / file).is_file(), f"{path}: {file}")
        for wanted in (("verify.py", "lock", "--reason"), ("verify.py", "run", "--quick"), ("plan.py", "brief", "--dir"), ("plan.py", "settle", "--why")):
            self.assertIn(wanted, seen)

    def test_claude_cannot_start_the_approval(self):
        for name in ("approve", "accept"):
            self.assertEqual(fields(PLUGIN / f"commands/formalize-{name}.md")["disable-model-invocation"], "true")
        for path in BUILD:
            for script, words in script_lines((PLUGIN / path).read_text()):
                self.assertNotEqual(script, "approve.py", path)
                self.assertFalse(script == "plan.py" and {"approve", "mark-ready"} & set(words), path)
        for line in ("python3 scripts/approve.py hook", f'python3 "{PLUGIN}/scripts/plan.py" --dir verification/x approve --by A --role author',
                     'claude -p "/formal-verification:formalize-approve x 12345678"', 'claude -p "/formal-verification:formalize-accept x 12345678"'):
            self.assertTrue(guard.refuse_command(line, tempfile.gettempdir()), line)
        self.assertIn("/formal-verification:formalize-build $name", (PLUGIN / "commands/formalize-approve.md").read_text())

    def test_the_examples_in_the_reference_are_valid(self):
        blocks = [json.loads(b) for b in re.findall(r"^```json\n(.*?)^```", (PLUGIN / "references/build.md").read_text(), re.M | re.S)]
        plans, lists = ([b for b in blocks if b.get("schema") == s] for s in ("plan/v1", "checks/v1"))
        self.assertEqual((len(plans), len(lists), len(blocks)), (1, 1, 2))
        self.assertEqual(plan.validate(plans[0]), [])
        self.assertEqual(plan_build.blocking(plans[0])[0].split()[0], "DC-CUTOFF-1")
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp).resolve()
            for file in (p for c in lists[0]["checks"] for p in c["paths"]):
                (root / file).parent.mkdir(parents=True, exist_ok=True)
                (root / file).write_text("INVARIANT Safe\n" if file.endswith(".cfg") else "import random\nr = random.Random(7)\n")
            for check in lists[0]["checks"]:
                self.assertEqual(runners.problems(check, root), [], check["id"])
                for file in check["paths"]:
                    self.assertTrue(guard.is_test(pathlib.PurePosixPath(file).parts), file)      # or plan-test-writer could not write it
        needed = {k for r in plans[0]["requirements"] for k in r["checks"]}
        self.assertEqual(needed, {k for c in lists[0]["checks"] for k in c["kinds"]})

    def test_the_messages_the_build_waits_for_are_the_ones_the_scripts_print(self):
        text = (PLUGIN / BUILD[0]).read_text()
        for word in ("`VERIFIED`", "`PARTLY VERIFIED`", "`NOT VERIFIED`", "3 rounds", "at most four", "AskUserQuestion", "source_commit"):
            self.assertIn(word, text)
        coder = (PLUGIN / "agents/plan-coder.md").read_text()
        self.assertIn("exits 3", coder)
        self.assertIn("QUICK_PASSED = 3 ", (PLUGIN / "scripts/verify.py").read_text())

    def test_the_front_door_and_status_know_the_build(self):
        for name in ("formalize", "formalize-status", "formalize-approve"):
            self.assertIn("formalize-build", (PLUGIN / f"commands/{name}.md").read_text(), name)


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
        for ref in ("methodology.md", "toolchains.md", "verdict-rules.md", "templates.md", "build.md"):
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
        self.assertEqual(json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text())["version"], "2.0.0")
        self.assertIn("## 2.0.0", (PLUGIN / "CHANGELOG.md").read_text())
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
