"""The commit gate, driven the way Claude Code drives it: JSON on stdin, JSON on stdout."""
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

GATE = pathlib.Path(__file__).resolve().parents[1] / "gate.py"
spec = importlib.util.spec_from_file_location("gate", GATE)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def counted(command, checks=None):
    return [c for _, c in gate.checks_in(gate.segments(command) or [], checks)]


class ReadingCommands(unittest.TestCase):
    def test_checks_that_count(self):
        for command in ("pytest -q", "cd app && npm test", "CI=1 npm run test:unit", "uv run pytest tests", ".venv/bin/python -m unittest",
                        "cargo test --all > log.txt 2>&1", "set -o pipefail; pytest | tail -5", "npm test && echo done", "(cd a && go test ./...)",
                        "bash reference/scripts/ci-local.sh", "timeout 60 pytest", "node --test a.mjs", "make -j4 test", "pytest;", "npx vitest run",
                        "set -euo pipefail\npytest -q\necho done", "# the project's tests\npytest -q", "uv run --frozen pytest", "bundle exec rspec",
                        "cargo kani", "bash scripts/run-tests.sh", "pytest && git add -A && git push",
                        "pytest || exit 1", "pytest && ls && git status", "npm test && npm run build", "pytest && ruff check .", "pytest > /dev/null 2>&1"):
            self.assertEqual(len(counted(command)), 1, command)

    def test_checks_whose_result_is_hidden_or_absent_do_not_count(self):
        for command in ("pytest | tail -5", "pytest || true", "pytest; echo ok", "pytest &", "(pytest) || true", "true || pytest", "! pytest",
                        "pytest --collect-only", "cargo test --no-run", "echo pytest", "npm ci", "grep -r test .", "cat test.sh.txt",
                        "cat > notes <<'EOF'\npytest\nEOF", "pytest\necho ok", "echo 'npm test'", "if pytest; then echo; fi",
                        "git stash && pytest && git stash pop", "pytest && echo 1 && sed -i s/a/b/ a.py", "pytest && git diff --quiet",
                        "set -o pipefail; pytest | grep passed", "set +o pipefail; pytest | tail", "bash deploy-latest.sh", "bash checkout.sh",
                        "pytest && echo 'x(' > a.py", "pytest && git stash push", "bash scripts/test-setup.sh", "npm run test:clean", "jest --clearCache",
                        "ls # then && pytest", "make -n test", "mvn verify -DskipTests"):
            self.assertEqual(counted(command), [], command)

    def test_project_checks_replace_the_defaults(self):
        self.assertEqual(counted("pytest", ["bash verify.sh"]), [])
        for command in ("A=1 bash verify.sh --fast", "timeout 60 bash verify.sh", "./verify.sh", "bash ./scripts/verify.sh", "cd app && cargo test"):
            self.assertEqual(len(counted(command, ["bash verify.sh", "cd app && cargo test"])), 1, command)

    def test_finding_the_commit(self):
        def where(command):
            found = gate.commits_in(gate.segments(command) or [], "/r")
            return found[0]["cwd"] if found else None
        self.assertEqual(where("git add -A && git commit -m x"), "/r")
        self.assertEqual(where("cd sub && git -c a=b -C deep commit -am x"), "/r/sub/deep")
        self.assertEqual(where("git commit -m \"$(cat <<'EOF'\nit's done\nEOF\n)\""), "/r")
        self.assertEqual(where('cd "$(git rev-parse --show-toplevel)" && git commit -am x'), "/r")
        self.assertEqual(where('git -C "$PWD" commit -m x'), "/r")
        self.assertEqual(where("if true; then git commit -m x; fi"), "/r")
        self.assertEqual(where("(cd /tmp && ls); git commit -am x"), "/r")
        self.assertEqual(where("(cd sub && git commit -m x)"), "/r/sub")
        self.assertEqual(len(gate.commits_in(gate.segments("git commit -m a && git commit -m b"), "/r")), 2)
        for command in ("git log --grep commit", "echo git commit", "git commit --dry-run", "cat <<'EOF'\ngit commit -m x\nEOF", "git commit-tree x"):
            self.assertIsNone(where(command), command)

    def test_trailers_in_every_form(self):
        for command in ("git commit -m 'x\n\nVerified-By: pytest'", "git commit -m x -m 'Verified-By: pytest'",
                        "git commit -m x --trailer 'Verified-By: pytest'", "git commit -m x --trailer=\"verified-by: pytest\"",
                        "git commit -F - <<'EOF'\nx\n\nVerified-By: pytest\nEOF", "git commit -m \"$(cat <<'EOF'\nx\n\nVerified-By: pytest\nEOF\n)\""):
            self.assertEqual(gate.trailer(command, "Verified-By"), "pytest", command)
        self.assertEqual(gate.trailer("git commit -m 'explain the Verified-By: line'", "Verified-By"), "")


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name).resolve() / "repo"
        self.root.mkdir()
        self.option, self.finish = "enforce", ""
        self.git("init", "-q", "-b", "main")
        (self.root / "a.py").write_text("x = 1\n")
        self.commit_all()

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), "-c", "user.email=t@t", "-c", "user.name=t", "-c", "commit.gpgsign=false", *args],
                              capture_output=True, text=True, check=True).stdout.strip()

    def commit_all(self, message="base"):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def run_gate(self, *args, stdin=""):
        env = {**os.environ, "CLAUDE_PLUGIN_DATA": self.tmp.name + "/data", "CLAUDE_PLUGIN_OPTION_COMMIT_GATE": self.option,
               "CLAUDE_PLUGIN_OPTION_CHECK_ON_FINISH": self.finish}
        return subprocess.run([sys.executable, str(GATE), *args], input=stdin, capture_output=True, text=True, env=env, timeout=60)

    def send(self, name, command=None, session="s", **extra):
        event = {"hook_event_name": name, "session_id": session, "cwd": str(self.root), **extra}
        if command is not None:
            event.update(tool_name="Bash", tool_input={"command": command, **extra.get("given", {})})
        run = self.run_gate("hook", stdin=json.dumps(event))
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout) if run.stdout else None

    def try_commit(self, command="git commit -am 'x\n\nVerified-By: pytest'"):
        out = self.send("PreToolUse", command) or {}
        return (out.get("hookSpecificOutput") or {}).get("permissionDecisionReason", "")

    def test_blocks_until_a_check_passes_on_these_files(self):
        self.assertIn("no check was seen to pass", self.try_commit())
        self.send("PostToolUse", "pytest", tool_response={"stdout": "ok"})
        self.assertEqual(self.try_commit(), "")
        (self.root / "a.py").write_text("x = 2\n")
        self.assertIn("files changed after the last check", self.try_commit())

    def test_new_files_count_as_changes_and_committing_does_not(self):
        self.send("PostToolUse", "pytest", tool_response={})
        (self.root / "new.py").write_text("y = 1\n")
        self.assertIn("files changed", self.try_commit())
        self.send("PostToolUse", "pytest", tool_response={})
        self.commit_all("one")
        self.assertEqual(self.try_commit(), "")

    def test_a_failed_check_undoes_an_earlier_pass(self):
        self.send("PostToolUse", "pytest", tool_response={})
        self.send("PostToolUseFailure", "cd . && npm test", error="Exit code 1")
        self.assertIn("the last check failed (npm test)", self.try_commit())

    def test_a_failure_that_may_not_be_the_check_changes_nothing(self):
        self.send("PostToolUse", "pytest", tool_response={})
        self.send("PostToolUseFailure", "pytest && git push", error="Exit code 1")
        self.send("PostToolUseFailure", "ls nodir && pytest", error="Exit code 1")
        self.assertEqual(self.try_commit(), "")

    def test_an_exit_code_read_as_no_match_is_not_a_pass(self):
        self.send("PostToolUse", "pytest", tool_response={"returnCodeInterpretation": "No matches found"})
        self.assertIn("no check was seen", self.try_commit())

    def test_the_stamp_must_name_a_check_that_was_seen(self):
        self.send("PostToolUse", "python3 -m pytest -q", tool_response={})
        self.assertEqual(self.try_commit("git commit -m x --trailer 'Verified-By: pytest'"), "")
        for claim in ("pytest (12 passed)", "python3 -m pytest", "uv run pytest"):
            self.assertEqual(self.try_commit(f"git commit -m x --trailer 'Verified-By: {claim}'"), "", claim)
        for claim in ("cargo verus verify", "pytest and cargo verus verify", "cargo verus verify' --trailer 'Verified-By: pytest", "pytest, cargo verus verify"):
            self.assertIn("the checks seen on these files were", self.try_commit(f"git commit -m x --trailer 'Verified-By: {claim}'"), claim)
            self.send("PreToolUse", "git commit -m x --trailer 'Verified-By: pytest'")

    def test_each_commit_on_a_line_needs_its_own_stamp_and_counts_once(self):
        line = "git commit -m a && git commit -m b"
        self.assertIn("no check", self.try_commit("git commit -m a && git commit -m b -m 'Verification-Skip-Reason: docs'"))
        self.assertTrue(self.try_commit(line))
        self.assertIn("let through", self.send("PreToolUse", line)["systemMessage"])

    def test_text_elsewhere_on_the_line_is_not_the_message(self):
        self.send("PostToolUse", "pytest", tool_response={})
        self.assertIn("does not say how", self.try_commit("git commit -m x && echo 'Verified-By: pytest'"))

    def test_a_new_repository_and_a_log_search_are_left_alone(self):
        for command in ('cd "$(mktemp -d)" && git init && git commit --allow-empty -m x', "git log --grep commit # what's new"):
            self.assertIsNone(self.send("PreToolUse", command), command)

    def test_files_git_cannot_read_are_not_assumed_unchanged(self):
        nested = self.root / "nested"
        nested.mkdir()
        subprocess.run(["git", "init", "-q", str(nested)], check=True)
        self.send("PostToolUse", "pytest", tool_response={})
        self.assertIn("could not read every file", self.try_commit())

    def test_a_pass_belongs_to_the_repository_it_ran_in(self):
        other = self.root.parent / "other"
        subprocess.run(["git", "clone", "-q", str(self.root), str(other)], check=True)
        self.send("PostToolUse", "cd ../other && pytest", tool_response={})
        self.assertIn("no check was seen", self.try_commit())
        self.assertEqual(self.try_commit("cd ../other && git commit -m x --trailer 'Verified-By: pytest'"), "")

    def test_messages_kept_in_files_or_built_by_the_shell(self):
        self.send("PostToolUse", "pytest", tool_response={})
        (self.root.parent / "m.txt").write_text("x\n\nVerified-By: pytest\n\nCo-Authored-By: a\n")
        for command in ('git commit -m "$(cat ../m.txt)"', "git commit -F - < ../m.txt", "git commit -F ../m.txt", 'git commit -m"Verified-By: pytest"',
                        'git commit -m "$MESSAGE"', "cat ../m.txt | git commit -F -"):
            self.assertEqual(self.try_commit(command), "", command)
        (self.root.parent / "m.txt").write_text("x\n")
        self.assertIn("does not say how", self.try_commit("git commit -F ../m.txt"))

    def test_an_unreadable_commit_is_still_judged(self):
        self.assertIn("no check was seen", self.try_commit("echo it's; git commit -m x"))

    def test_background_and_hidden_results_are_not_a_pass(self):
        self.send("PostToolUse", "pytest", given={"run_in_background": True}, tool_response={})
        self.send("PostToolUse", "pytest", tool_response={"backgroundTaskId": "b1"})
        self.send("PostToolUse", "pytest | tail", tool_response={})
        self.assertIn("no check was seen to pass", self.try_commit())

    def test_a_check_in_the_same_line_counts_only_when_it_guards_the_commit(self):
        tail = "git commit -m x --trailer 'Verified-By: pytest'"
        self.assertEqual(self.try_commit("pytest && git add -A && " + tail), "")
        self.assertIn("no check", self.try_commit("pytest; " + tail))

    def test_the_stamp_is_required_and_a_reason_replaces_a_check(self):
        self.assertEqual(self.try_commit("git commit -m x -m 'Verification-Skip-Reason: docs only'"), "")
        self.assertIn("needs a 'Verification-Skip-Reason", self.try_commit("git commit -m x -m 'Verified-By: none'"))
        self.send("PostToolUse", "pytest", tool_response={})
        self.assertIn("add --trailer 'Verified-By: pytest'", self.try_commit("git commit -m x"))

    def test_the_third_try_goes_through_and_the_count_restarts(self):
        self.assertTrue(self.try_commit())
        self.assertTrue(self.try_commit())
        out = self.send("PreToolUse", "git commit -m x")
        self.assertIn("let through after 2 blocks", out["systemMessage"])
        self.assertTrue(self.try_commit())

    def test_observe_reports_and_off_is_silent(self):
        self.option = "observe"
        out = self.send("PreToolUse", "git commit -m x")
        self.assertIn("would be blocked", out["systemMessage"])
        self.assertNotIn("hookSpecificOutput", out)
        self.assertIn("would-block: 1", self.run_gate("report", "--root", str(self.root)).stdout)
        self.option = "off"
        self.assertIsNone(self.send("PreToolUse", "git commit -m x"))

    def test_a_change_cannot_loosen_its_own_gate(self):
        path = self.root / "verification/gate.json"
        path.parent.mkdir()
        path.write_text(json.dumps({"mode": "enforce", "checks": ["bash verify.sh"]}))
        self.commit_all()
        self.git("switch", "-q", "-c", "work")
        path.write_text(json.dumps({"mode": "off"}))
        self.commit_all()
        self.option = "off"
        self.send("PostToolUse", "pytest", tool_response={})
        self.assertIn("bash verify.sh", self.try_commit())

    def test_a_broken_event_does_not_block(self):
        run = self.run_gate("hook", stdin="not json")
        self.assertEqual((run.returncode, run.stdout), (1, ""))

    def finish_setup(self, command):
        (self.root / "verification").mkdir()
        (self.root / "verification/gate.json").write_text(json.dumps({"mode": "enforce", "on_stop": command}))
        self.commit_all()

    def test_finish_check_runs_only_when_a_person_opted_in(self):
        self.finish_setup("touch ran; exit 1")
        self.send("SessionStart")
        (self.root / "a.py").write_text("x = 3\n")
        self.assertIsNone(self.send("Stop"))
        self.assertFalse((self.root / "ran").exists())

    def test_finish_check_blocks_three_times_then_asks_a_person(self):
        self.finish, _ = "true", self.finish_setup("grep -q 'x = 1' a.py")
        self.send("SessionStart")
        self.assertIsNone(self.send("Stop"), "nothing changed")
        (self.root / "a.py").write_text("x = 3\n")
        for _ in range(3):
            self.assertEqual(self.send("Stop")["decision"], "block")
        self.assertIn("needs a person", self.send("Stop")["systemMessage"])
        for _ in range(3):
            self.assertIsNone(self.send("Stop"), "asked once, then quiet")
        self.send("PostToolUse", "pytest", tool_response={})
        self.assertIsNone(self.send("Stop"), "another check does not restart it")
        (self.root / "a.py").write_text("x = 1\ny = 2\n")
        self.assertIsNone(self.send("Stop"))

    def test_finish_check_that_passes_covers_the_commit(self):
        self.finish, _ = "true", self.finish_setup("true")
        self.send("SessionStart")
        (self.root / "a.py").write_text("x = 3\n")
        self.assertIsNone(self.send("Stop"))
        self.assertEqual(self.try_commit("git commit -am x --trailer 'Verified-By: true'"), "")

    def test_listing_stamps(self):
        self.git("commit", "-q", "--allow-empty", "-m", "good\n\nVerified-By: pytest")
        self.git("commit", "-q", "--allow-empty", "-m", "why\n\nVerified-By: none\nVerification-Skip-Reason: docs\n  only, no code\n\nCo-Authored-By: a")
        self.assertEqual(self.run_gate("commits", "--root", str(self.root), "--range", "HEAD~2..HEAD", "--fail").returncode, 0)
        run = self.run_gate("commits", "--root", str(self.root), "--range", "HEAD", "--fail")
        self.assertEqual(run.returncode, 1)
        self.assertIn("1 without a stamp or a reason", run.stdout)


if __name__ == "__main__":
    unittest.main()
