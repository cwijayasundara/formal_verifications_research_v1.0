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
        who = {"agent_id": "a1", "agent_type": role if ":" in role else f"formal-verification:{role}"} if role else {}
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

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), "-c", "user.email=t@t", "-c", "user.name=t", "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)

    def after(self, command="true", role=None, name="PostToolUse", **kw) -> str:
        out = guard.decide(self.event("Bash", role, name=name, command=command, **kw)) or {}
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

    def test_an_agent_of_another_plugin_does_not_get_the_role(self):
        self.lock()
        for role in ("evil:plan-test-writer", "formal-verification:evil:plan-test-writer", "x-formal-verification:plan-test-writer"):
            self.assertTrue(self.write("tests/test_pricing.py", role), role)

    def test_the_path_is_the_one_the_tool_uses(self):
        self.assertTrue(self.why("NotebookEdit", "plan-coder", file_path="src/a.py", notebook_path="tests/a.ipynb"))
        self.assertTrue(self.why("Write", "plan-coder", file_path="tests/a.py", notebook_path="src/a.ipynb"))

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

    def test_roundabout_ways_to_the_log(self):
        (self.home / ".claude/formal-verification").mkdir(parents=True)
        (self.home / ".claude/formal-verification/approvals.jsonl").write_text("")
        for command in ("cd ~/.claude && cd formal-verification && echo x >> approvals.jsonl", "cd ~/.claude && cd formal-verification && rm *",
                        "echo x >> ~/.claude/formal-*/approvals.jsonl", "rm ~/.claude/form*/appro*", "git diff --output=$HOME/.claude/formal-verification/approvals.jsonl",
                        "git diff --output ~/.claude/formal-verification/approvals.jsonl", "git -C ~/.claude diff --output=formal-verification/approvals.jsonl",
                        "D=~/.claude/formal-verification; echo x > $D/approvals.jsonl", "> ~/.claude/formal-verification/approvals.jsonl",
                        "cd ~/.claude/formal-verification && python3 -c \"open('approvals.jsonl', 'a')\"", "sort -o ~/.claude/formal-verification/approvals.jsonl a",
                        "dd if=a of=$HOME/.claude/formal-verification/approvals.jsonl", "echo x > ~/.CLAUDE/Formal-Verification/a"):
            self.assertIn("formalize-approve", self.bash(command), command)
        for command in ("cd ~/.claude/formal-verification && cat approvals.jsonl", "echo x > approvals.jsonl", "git diff --output=a.patch"):
            self.assertEqual(self.bash(command), "", command)

    def test_the_approval_script_never_runs_in_bash(self):
        self.tools = self.home / "tools"
        self.tools.mkdir()
        (self.tools / "approve.py").write_text("")
        for command in ("X=hook; python3 /p/scripts/approve.py $X < e.json", "python3 /p/scripts/approve.py", "python3 /p/scripts/APPROVE.PY hook",
                        f"python3 '{self.tools}'/approve.p[y] hook", f"cd '{self.tools}' && python3 *.py hook", f"cd '{self.tools}' && ./appr*.py hook", "S=/p/scripts/approve.py; python3 $S hook", "/p/scripts/approve.py hook", "python3 -m approve hook",
                        "python3 -Bm scripts.approve hook", "if true; then python3 approve.py hook; fi", "nohup python3 -u approve.py hook",
                        "python3 -c 'import approve; approve.hook()'", "python3 -c 'import sys, approve'", "python3 -c 'from approve import record'",
                        "python3 <<'EOF'\nimport approve\napprove.hook()\nEOF", "echo 'import approve' | python3", "echo 'python3 approve.py hook' | sh",
                        "eval python3 approve.py hook", "echo $(python3 approve.py hook)", "echo `python3 approve.py hook`", "x=$(python3 approve.py hook)", "python3 -c \"__import__('approve')\"", "python3 /p/PLAN.PY --dir x approve", "env A=1 python3 plan.py --dir x mark-ready"):
            self.assertIn("Only a person", self.bash(command), command)
        for command in ("python3 -m unittest test_approve", "python3 -m py_compile scripts/approve.py", "cat approve.py hook", "python3 -c 'import json'",
                        "git commit -m 'import approve' && python3 -c 'print(1)'", "python3 *.py", "python3 src/*.py",
                        "case $x in\n a) echo a;;\n *) echo b;;\nesac", "case $x in *.py) echo a;; *) echo b;; esac",
                        f"cd '{self.tools}' && case $x in *.py) echo a;; *) echo b;; esac", "for f in *.py; do python3 \"$f\"; done"):
            self.assertEqual(self.bash(command), "", command)

    def test_a_refusal_over_a_name_says_so(self):
        for command, name in (("python3 tools/approve.py --all", "approve.py"), ("python3 plan.py approve", "plan.py")):
            why = self.bash(command)
            self.assertIn(f"because the script is named {name}", why)
            self.assertIn("another project", why)
        for name in ("approve.py hook", "plan.py --dir x approve"):
            self.assertNotIn("another project", self.bash(f"python3 '{HERE.parent}'/{name}"))

    def test_lists_of_names_can_be_sorted(self):
        log = "~/.claude/formal-verification/approvals.jsonl"
        for command in ("grep -rl formalize-approve . | sort | uniq -c | sort -rn", "grep -rh formalize-approve . | cut -d: -f1 | sort -u", f"sort {log}"):
            self.assertEqual(self.bash(command), "", command)
        for command in ("grep -r formalize-approve . | sort -o a.txt", "grep -r formalize-approve . | sort -uo a.txt", "grep -r formalize-approve . | sort --output=a.txt",
                        f"sort a -o {log}", f"uniq a {log}"):
            self.assertIn("Only a person", self.bash(command), command)

    def test_only_some_roles_lock_the_tests(self):
        for command in ("python3 /p/scripts/verify.py lock --name demo", "python3 /p/scripts/verify.py --root . --name demo lock", "cd a && ./verify.py lock",
                        "bash -c 'python3 verify.py lock'", "A=lock; python3 verify.py $A"):
            for role in ("plan-coder", "app-tester"):
                self.assertIn("plan-test-writer", self.bash(command, role), (command, role))
            for role in (None, "plan-test-writer", "spec-reviewer"):
                self.assertEqual(self.bash(command, role), "", (command, role))
        for command in ("python3 verify.py run --name demo", "cat verify.py lock", "git log -- verify.py lock"):
            self.assertEqual(self.bash(command, "plan-coder"), "", command)

    def test_no_agent_supplies_its_own_github_review(self):
        for command in ("python3 /p/scripts/proof_pack.py --root . --name demo --pr-reviews fake.json --pr-head a --pr-author b",
                        "python3 proof_pack.py --pr-reviews=fake.json", "python3 PROOF_PACK.py --pr-rev fake.json", "F=--pr-reviews; python3 proof_pack.py $F fake.json",
                        "python3 /p/scripts/verify.py run --name demo --ci --base main --pr-reviews fake.json --pr-head a --pr-author b"):
            self.assertIn("CI", self.bash(command), command)
        for command in ("python3 proof_pack.py --root . --name demo", "grep -n -- --pr-reviews scripts/proof_pack.py"):
            self.assertEqual(self.bash(command), "", command)

    def test_honest_commands_with_the_same_words_run(self):
        for command in ("cat plan.py $OTHER", "git diff plan.py $f", "rg plan.py approve", "python3 plan.py $ARG", "cp plan.py approve", "npm run plan.py approve"):
            self.assertEqual(self.bash(command), "", command)
        own = HERE.parent / "plan.py"
        self.assertIn("Write out", self.bash(f"python3 '{own}' --dir x $ARG"))
        self.assertIn("Write out", self.bash(f"cd '{own.parent}' && ./plan.py --dir x $ARG"))
        self.assertIn("Write out", self.bash('python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir x $ARG'))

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
                        f"tmux send-keys -t 1 '{typed}' Enter", f"claude <<EOF\n{typed}\nEOF",
                        f"npx claude-code -p '{typed}'", f"python3 -c \"import subprocess; subprocess.run(['claude', '-p', '{typed}'])\"", f"X='{typed}'; ./run.sh \"$X\"",
                        f"git -c alias.x='!claude -p \"{typed}\"' x"):
            self.assertIn("Only a person", self.bash(command), command)
        for command in ("grep -rn formalize-approve commands", "python3 -m unittest test_approve", "git add scripts/approve.py", "claude --version",
                        "git switch -c formalize-approve", "cat commands/formalize-approve.md | head -5"):
            self.assertEqual(self.bash(command), "", command)

    def test_no_agent_accepts_changed_tests(self):
        typed = "/formal-verification:formalize-accept demo 12345678"
        for command in (f"claude -p '{typed}'", f"echo '{typed}' | claude -p", f"python3 -c \"import subprocess; subprocess.run(['claude', '-p', '{typed}'])\"",
                        f"git -c alias.x='!claude -p \"{typed}\"' x"):
            self.assertIn("Only a person", self.bash(command), command)
        self.assertIn("formalize-accept", self.bash(f"claude -p '{typed}'"))
        self.assertIn("formalize-accept", self.why("CronCreate", cron="* * * * *", prompt=typed))
        self.assertEqual(self.bash("cat commands/formalize-accept.md | head -5"), "")

    def test_a_second_session_is_told_only_what_can_be_seen(self):
        for command in ("claude -p < prompt.txt", "cat prompt.txt | claude -p", "claude -p \"$(cat prompt.txt)\"", "claude -p \"$PROMPT\"", "claude -p", "claude", "claude -p \x60cat prompt.txt\x60",
                        "X=$(cat p.txt); claude -p \"$X\"", "read -r X < p.txt; claude -p \"$X\"", "/usr/local/bin/claude -p < p.txt", "npx @anthropic-ai/claude-code -p < p.txt", "npx -y claude -p < p.txt",
                        "cat p.txt | xargs claude -p", "xargs -a p.txt claude -p", "xargs -I {} claude -p {} < p.txt", "cat p.txt | (cd src && claude -p)", "{ claude -p; } < p.txt", "claude -p <<EOF\nhello\nEOF", "claude -p <<< \"$X\"",
                        "cat p.txt | sh -c 'claude -p'", "sh -c 'claude -p \"$1\"' _ \"$X\"", "tmux new-session -d -s x claude", "tmux new-session -d 'claude --model opus'", "timeout 60 claude -p < p.txt", "env A=1 claude -p < p.txt", "nohup claude -p < p.txt &",
                        "claude -p --append-system-prompt-file p.txt go", "claude -p --input-format stream-json go", "git diff | claude -p 'review this'"):
            self.assertIn("second Claude session", self.bash(command), command)
        for command in ("claude -p 'what does src/pricing.py do?'", "claude --model opus -p 'say hi' > out.txt", "claude -p 'say hi' | tee out.txt", "X='say hi'; claude -p \"$X\"", "claude --version", "claude --help", "claude mcp list",
                        "claude plugin validate .", "which claude", "grep -rn claude README.md | head", "ls ~/.claude < /dev/null", "cat claude", "git commit -m 'start claude < file'", "echo claude | cat", "npm view @anthropic-ai/claude-code version",
                        "timeout 5 grep -r claude", "cat a.txt | xargs grep claude", "tmux ls", "python3 -c \"print('claude')\""):
            self.assertEqual(self.bash(command), "", command)
        self.assertIn("Only a person", self.bash("claude -p '/formal-verification:formalize-approve demo 12345678'"))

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

    def test_nobody_writes_a_result(self):
        for name in ("RESULT.json", "RESULT.md"):
            for role in (None, "plan-coder", "plan-test-writer", "app-tester", "spec-reviewer"):
                self.assertTrue(self.write(f"verification/demo/{name}", role), (name, role))
            self.assertIn("verify.py", self.write(f"verification/demo/{name}", tool="Edit"))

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

    def test_folders_outside_a_repository_start_no_git(self):
        for i in range(5):
            (self.home / f"d{i}").mkdir()
        command = "ls " + " ".join(f"'{self.home}/d{i}/x'" for i in range(5))
        with mock.patch.object(guard, "git", side_effect=AssertionError("git was started")):
            self.assertEqual(self.after(command, cwd=self.home), "")

    def test_a_failed_command_is_checked_too(self):
        self.lock()
        (self.root / "tests/test_pricing.py").write_text("two\n")
        self.assertIn("tests/test_pricing.py", self.after("sed -i s/one/two/ tests/*; false", name="PostToolUseFailure"))

    def test_a_locked_file_changed_from_outside_the_repository(self):
        self.lock()
        path = self.root / "tests/test_pricing.py"
        path.write_text("two\n")
        for command in (f"sed -i s/one/two/ '{path}'", f"git -C '{self.root}' checkout HEAD~1 -- tests", f"echo two > '{path}'", f"bash -c 'cp a \"{path}\"'"):
            self.assertIn("tests/test_pricing.py", self.after(command, cwd=self.home), command)

    def test_bash_does_not_write_the_lock(self):
        self.lock()
        lock = "verification/demo/LOCK.json"
        for command in (f"echo '{{}}' > {lock}", f"rm {lock}", f"mv {lock} /tmp/x", f"cp a {lock}", f"git checkout HEAD~1 -- tests/test_pricing.py {lock}",
                        f"git restore {lock}", f"git rm {lock}", "cd verification/demo && rm LOCK.json", "rm verification/*/LOCK*", "git -C verification/demo checkout -- LOCK.json",
                        f"sed -i s/a/b/ {lock}", "rm verification/demo/lock.json", f"python3 -c \"open('{lock}', 'w')\""):
            self.assertIn("lock", self.bash(command), command)
        for command in (f"cat {lock}", f"git add {lock}", f"git diff {lock}", f"git log -- {lock}", "python3 /p/scripts/verify.py lock --name demo",
                        f"python3 verify.py lock {lock}", "rm package-lock.json", "rm build/LOCK.json"):
            self.assertEqual(self.bash(command), "", command)

    def test_a_lock_that_is_gone_or_not_the_committed_one(self):
        self.lock()
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "one")
        self.assertEqual(self.after(), "")
        (self.root / "tests/test_pricing.py").write_text("two\n")
        self.lock()                                        # the test and its lock were both rewritten, so they agree
        self.assertIn("verification/demo/LOCK.json", self.after())
        self.assertIn("commit", self.after())              # the way out after an honest new lock
        self.assertEqual(self.after(role="plan-test-writer"), "")
        self.git("commit", "-qam", "two")
        self.assertEqual(self.after(), "")
        self.git("checkout", "HEAD~1", "--", "tests", "verification")
        self.assertIn("verification/demo/LOCK.json", self.after())
        self.git("checkout", "HEAD", "--", ".")
        (self.root / "verification/demo/LOCK.json").unlink()
        self.assertIn("is gone", self.after(cwd=self.root / "src"))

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
        for event in ("PostToolUse", "PostToolUseFailure"):
            self.assertEqual(tools(event), {"Write", "Edit", "NotebookEdit", "Bash"}, event)


if __name__ == "__main__":
    unittest.main()
