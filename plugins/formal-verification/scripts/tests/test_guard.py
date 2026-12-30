#!/usr/bin/env python3
"""Tests for the guard that keeps agents in their role and approvals with people."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
PLUGIN = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent)]
import guard  # noqa: E402


class GuardCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        top = pathlib.Path(tmp.name).resolve() / "tests"       # a tests folder above the project makes nothing a test
        self.home, self.root = top / "home", top / "a repo é"
        self.home.mkdir(parents=True)
        for folder in ("src", "tests", "verification/demo"):
            (self.root / folder).mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        (self.root / "src/pricing.py").write_text("x = 1\n")
        (self.root / "tests/test_pricing.py").write_text("one\n")
        (self.root / "verification/demo/PLAN.json").write_text("{}")
        patch = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        patch.start()
        self.addCleanup(patch.stop)

    def lock(self, *files):
        files = files or ("tests/test_pricing.py",)
        (self.root / "verification/demo/LOCK.json").write_text(json.dumps(
            {"files": {f: hashlib.sha256((self.root / f).read_bytes()).hexdigest() for f in files}}))

    def event(self, tool, role=None, name="PreToolUse", cwd=None, **given):
        who = {"agent_id": "a1", "agent_type": f"formal-verification:{role}"} if role else {}
        return {"hook_event_name": name, "tool_name": tool, "tool_input": given, "cwd": str(cwd or self.root), **who}

    def why(self, *args, **kw) -> str:
        out = guard.decide(self.event(*args, **kw)) or {}
        said = out.get("hookSpecificOutput") or {}
        if said:
            self.assertEqual((said["hookEventName"], said["permissionDecision"]), ("PreToolUse", "deny"))
        return said.get("permissionDecisionReason", "")

    def write(self, path, role=None, tool="Write", **kw) -> str:
        return self.why(tool, role, **{"notebook_path" if tool == "NotebookEdit" else "file_path": str(path)}, **kw)

    def bash(self, command, role=None) -> str:
        return self.why("Bash", role, command=command)

    def after(self, command="true", role=None, **kw) -> str:
        out = guard.decide(self.event("Bash", role, name="PostToolUse", command=command, **kw)) or {}
        self.assertEqual(out.get("decision"), "block" if out else None)
        return out.get("reason", "")


class RoleTests(GuardCase):
    def ways(self, rel):
        """The same file as an absolute, a relative and a '..' path, and through a symlink to its folder."""
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        link = self.root / "src" / ("link-" + rel.replace("/", "-"))
        link.symlink_to(path.parent)
        return [path, rel, f"src/../{rel}", self.root / "src/.." / rel, link / path.name]

    def test_the_coder_writes_code_only(self):
        for rel in ("tests/test_pricing.py", "tests/data.json", "app/test/x.ts", "app/e2e/buy.ts", "spec/a.rb", "src/test_a.py", "src/a_test.go",
                    "src/a.test.ts", "src/a.spec.ts", "conftest.py", "verification/demo/PLAN.json", "verification/demo/checks.json", "verification/approvers.json"):
            for way in self.ways(rel):
                for tool in ("Write", "Edit", "NotebookEdit"):
                    self.assertTrue(self.write(way, "plan-coder", tool), (way, tool))
        for rel in ("src/pricing.py", "src/new.py", "src/contest.py", "src/latest_prices.py", "src/verification/email.py", "README.md"):
            self.assertEqual(self.write(rel, "plan-coder"), "", rel)

    def test_the_test_writer_writes_tests_and_checks_only(self):
        for rel in ("tests/test_pricing.py", "tests/new/data.json", "e2e/buy.spec.ts", "conftest.py", "verification/demo/checks.json"):
            for way in self.ways(rel):
                self.assertEqual(self.write(way, "plan-test-writer"), "", way)
        (self.root / "verification/tests").mkdir()
        for rel in ("src/pricing.py", "verification/demo/PLAN.json", "verification/demo/LOCK.json", "verification/checks.json",
                    "verification/tests/PLAN.json", "checks.json"):
            for way in self.ways(rel):
                self.assertTrue(self.write(way, "plan-test-writer"), way)

    def test_the_app_tester_writes_its_own_folder_only(self):
        for way in self.ways("verification/demo/app-test/report.json"):
            self.assertEqual(self.write(way, "app-tester"), "", way)
        for rel in ("src/pricing.py", "tests/test_pricing.py", "verification/demo/PLAN.json", "verification/app-test/x", "app-test/x"):
            for way in self.ways(rel):
                self.assertTrue(self.write(way, "app-tester"), way)

    def test_a_symlinked_file_counts_as_what_it_leads_to(self):
        (self.root / "src/a.py").symlink_to(self.root / "tests/test_pricing.py")
        (self.root / "tests/test_b.py").symlink_to(self.root / "src/pricing.py")
        self.assertTrue(self.write("src/a.py", "plan-coder"))
        self.assertTrue(self.write("tests/test_b.py", "plan-test-writer"))

    def test_a_denial_says_who_owns_the_file_and_what_to_do(self):
        why = self.write("tests/test_pricing.py", "plan-coder")
        for word in ("tests/test_pricing.py", "plan-test-writer", "Change the code"):
            self.assertIn(word, why)

    def test_other_agents_and_the_main_session_write_freely(self):
        for role in (None, "spec-reviewer"):
            for rel in ("src/pricing.py", "tests/test_pricing.py", "verification/demo/PLAN.json"):
                self.assertEqual(self.write(rel, role), "", (role, rel))

    def test_a_project_inside_the_repository_and_one_without_git(self):
        inner = self.root / "apps/shop/verification/demo"
        inner.mkdir(parents=True)
        (inner / "PLAN.json").write_text("{}")
        self.assertTrue(self.write(inner / "notes.md", "plan-coder"))
        plain = self.home / "plain"
        (plain / "src").mkdir(parents=True)
        (plain / "verification").mkdir()
        for path in ("../tests/a.py", "../verification/demo/PLAN.json"):
            self.assertTrue(self.write(path, "plan-coder", cwd=plain / "src"), path)


class AnyoneTests(GuardCase):
    def test_the_approvals_log_belongs_to_people(self):
        folder = self.home / ".claude/formal-verification"
        for exists in (False, True):
            for path in (folder / "approvals.jsonl", folder / "new.txt", self.root / "../home/.claude/formal-verification/approvals.jsonl",
                         "~/.claude/formal-verification/approvals.jsonl"):
                for role in (None, "plan-test-writer", "spec-reviewer"):
                    self.assertIn("formalize-approve", self.write(path, role), (path, role))
            folder.mkdir(parents=True, exist_ok=True)
        (self.root / "tests/out").symlink_to(folder)
        self.assertTrue(self.write("tests/out/approvals.jsonl", "plan-test-writer"))
        self.assertEqual(self.write(self.home / ".claude/other/a.txt"), "")

    def test_bash_may_read_the_log_but_not_write_it(self):
        log = "~/.claude/formal-verification/approvals.jsonl"
        for command in (f"echo '{{}}' >> {log}", f'echo x >"$HOME/.claude/formal-verification/approvals.jsonl"', f"cat a | tee -a {log}",
                        f"cp a {log}", "rm -rf ~/.claude/formal-verification", "cd ~/.claude/formal-verification && echo x > approvals.jsonl",
                        "cd ~/.claude && echo x >> formal-verification/approvals.jsonl", f"python3 -c \"open('{log}', 'a')\"",
                        f"python3 - <<'EOF'\nopen('{log}', 'a')\nEOF", f"bash -c 'echo x >> {log}'", f"echo 'x >> {log}"):
            self.assertIn("formalize-approve", self.bash(command), command)
        for command in (f"cat {log}", f"tail -1 {log} | jq .", f"git commit -m 'explain {log}'", f"cat > notes.md <<'EOF'\nSee {log}\nEOF",
                        "ls ~/.claude/plugins/cache/x/formal-verification/scripts", "echo hi > a.txt"):
            self.assertEqual(self.bash(command), "", command)

    def test_no_agent_approves_a_plan_in_bash(self):
        for command in ("python3 /p/scripts/plan.py --dir verification/demo approve --by Ana --role author", "python3 plan.py --dir=x mark-ready --by A --role a",
                        "cd scripts && ./plan.py --dir x approve", "python3 -m plan --dir x approve", 'bash -c "python3 plan.py --dir x approve"',
                        "echo $(python3 plan.py --dir x approve)", 'echo "$(python3 plan.py --dir x approve)"', "echo `python3 plan.py --dir x approve`",
                        "bash <<EOF\npython3 plan.py --dir x approve\nEOF", "A=approve; python3 plan.py --dir x $A", "python3 plan.py --dir x approve --by 'Ana"):
            self.assertIn("formalize-approve", self.bash(command), command)
        for command in ("python3 plan.py --dir verification/approve validate", "python3 plan.py --dir x record-review --verdict approve --by a --role agent",
                        "grep -n approve scripts/plan.py", "git commit -m 'plan.py approve is gone'", "python3 plan.py --dir \"$d\" validate", "echo 'unclosed"):
            self.assertEqual(self.bash(command), "", command)

    def test_no_agent_plays_the_person(self):
        typed = "/formal-verification:formalize-approve demo 12345678"
        for command in ("echo '{}' | python3 /p/scripts/approve.py hook", f"claude -p '{typed}'", f"echo '{typed}' | claude -p",
                        f"tmux send-keys -t 1 '{typed}' Enter", f"claude <<EOF\n{typed}\nEOF"):
            self.assertIn("Only a person", self.bash(command), command)
        for command in ("grep -rn formalize-approve commands", "python3 -m unittest test_approve", "git add scripts/approve.py", "claude --version"):
            self.assertEqual(self.bash(command), "", command)

    def test_no_schedule_can_approve(self):
        self.assertIn("Only a person", self.why("CronCreate", cron="* * * * *", prompt="/formal-verification:formalize-approve demo 12345678"))
        self.assertEqual(self.why("CronCreate", cron="* * * * *", prompt="/formal-verification:formalize-status demo"), "")


class LockTests(GuardCase):
    def test_only_the_test_writer_edits_a_locked_file(self):
        self.lock("tests/test_pricing.py", "src/pricing.py")           # any listed file counts, whatever its name
        (self.root / "src/link.py").symlink_to(self.root / "src/pricing.py")
        for path in ("src/pricing.py", "src/../src/pricing.py", "src/link.py", self.root / "tests/test_pricing.py"):
            for role in (None, "plan-coder", "spec-reviewer"):
                self.assertIn("plan-test-writer", self.write(path, role), (path, role))
        self.assertEqual(self.write("tests/test_pricing.py", "plan-test-writer"), "")
        self.assertEqual(self.write("tests/test_other.py"), "")

    def test_nobody_edits_or_makes_up_a_lock(self):
        for made in (False, True):
            for role in (None, "plan-coder", "spec-reviewer", "plan-test-writer"):
                self.assertTrue(self.write("verification/demo/LOCK.json", role), (made, role))
            self.lock()

    def test_another_spelling_of_a_locked_file(self):
        self.lock()
        if not (self.root / "TESTS/TEST_PRICING.PY").exists():
            os.link(self.root / "tests/test_pricing.py", self.root / "other.py")       # case matters here, so use a second name
        self.assertTrue(self.write("TESTS/TEST_PRICING.PY" if (self.root / "TESTS").exists() else "other.py"))

    def test_a_locked_file_that_was_deleted_stays_locked(self):
        self.lock()
        (self.root / "tests/test_pricing.py").unlink()
        self.assertTrue(self.write("tests/test_pricing.py"))
        self.assertIn("tests/test_pricing.py", self.after())

    def test_bash_that_changes_a_locked_file_is_named(self):
        self.lock()
        self.assertEqual(self.after(), "")
        (self.root / "tests/test_pricing.py").write_text("two\n")
        why = self.after("sed -i s/one/two/ tests/*")
        for word in ("tests/test_pricing.py", "verification/demo/LOCK.json", "plan-test-writer"):
            self.assertIn(word, why)
        self.assertEqual(self.after(role="plan-test-writer"), "")
        self.assertTrue(self.after(role="plan-coder", cwd=self.root / "src"))
        self.assertTrue(self.after(f"cd '{self.root}' && true", cwd=self.home))

    def test_a_lock_in_a_project_inside_the_repository(self):
        inner = self.root / "apps/shop"
        (inner / "verification/demo").mkdir(parents=True)
        (inner / "a.py").write_text("one")
        (inner / "verification/demo/LOCK.json").write_text(json.dumps({"files": {"a.py": "0" * 64}}))
        self.assertIn("a.py", self.after())
        self.assertTrue(self.write("apps/shop/a.py"))

    def test_a_lock_that_cannot_be_read(self):
        for text in ("{", "[]", '{"files": []}', '{"files": {"a": 1}}'):
            (self.root / "verification/demo/LOCK.json").write_text(text)
            self.assertIn("cannot be read", self.after(), text)
            self.assertTrue(self.write("tests/a.py", "plan-coder"))    # the other rules still hold
            with self.assertRaisesRegex(ValueError, "cannot be read"):
                self.write("src/pricing.py")


class HookTests(GuardCase):
    def run_hook(self, stdin):
        return subprocess.run([sys.executable, str(HERE.parent / "guard.py"), "hook"], input=stdin, capture_output=True, text=True, timeout=60)

    def test_it_speaks_json_and_an_error_stops_nothing(self):
        run = self.run_hook(json.dumps(self.event("Write", "plan-coder", file_path="tests/a.py")))
        self.assertEqual(json.loads(run.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        run = self.run_hook(json.dumps(self.event("Write", file_path="src/a.py")))
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, "", ""))
        for bad in ("{", "[]", json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Write", "tool_input": {}})):
            run = self.run_hook(bad)
            self.assertEqual((run.returncode, run.stdout), (1, ""), bad)
            self.assertIn("guard", run.stderr)
            self.assertNotIn("Traceback", run.stderr)

    def test_the_hooks_call_it(self):
        hooks = json.loads((PLUGIN / "hooks/hooks.json").read_text())["hooks"]
        def tools(event):
            return {t for e in hooks[event] if e["hooks"][0]["args"][0].endswith("/guard.py") for t in e["matcher"].split("|")}
        self.assertEqual(tools("PreToolUse"), {"Write", "Edit", "NotebookEdit", "Bash", "CronCreate"})
        self.assertEqual(tools("PostToolUse"), {"Write", "Edit", "NotebookEdit", "Bash"})


if __name__ == "__main__":
    unittest.main()
