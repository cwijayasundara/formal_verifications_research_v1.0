#!/usr/bin/env python3
"""Tests for the approval only a person can give, driven the way Claude Code drives the hook: JSON in, JSON out."""
from __future__ import annotations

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
import plan  # noqa: E402
import test_scripts  # noqa: E402
import approve  # noqa: E402

NAME = "formal-verification:formalize-approve"


class ApproveCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = pathlib.Path(tmp.name).resolve() / "home"
        self.root = pathlib.Path(tmp.name).resolve() / "a repo é"
        self.home.mkdir()
        self.root.mkdir()
        patch = mock.patch.dict(os.environ, {"HOME": str(self.home), "GIT_CONFIG_NOSYSTEM": "1"})
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("GIT_CONFIG_GLOBAL", None)            # mock.patch.dict puts it back
        self.pdir = self.root / "verification/demo"
        self.log = self.home / ".claude/formal-verification/approvals.jsonl"

    def write(self, **changes):
        test_scripts.git_baseline(self.root)
        self.git("config", "user.name", "Ana")
        test_scripts.write_plan(self.root, approvals=[], **changes)

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)

    def load(self) -> dict:
        return plan.load_plan(self.pdir)

    def code(self) -> str:
        return plan.plan_hash(self.load())[:8]

    def send(self, args, name=NAME, source="plugin", cwd=None):
        event = {"hook_event_name": "UserPromptExpansion", "session_id": "s1", "cwd": str(cwd or self.root), "command_name": name,
                 "command_args": args, "command_source": source}
        run = subprocess.run([sys.executable, str(HERE.parent / "approve.py"), "hook"], input=json.dumps(event), capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn("Traceback", run.stderr)
        return json.loads(run.stdout) if run.stdout else None

    def assertBlocked(self, args, *words, **kw):
        before = (self.pdir / "PLAN.json").read_text() if (self.pdir / "PLAN.json").exists() else None
        out = self.send(args, **kw)
        self.assertEqual((out or {}).get("decision"), "block", out)
        for word in words:
            self.assertIn(word, out["reason"])
        self.assertFalse(self.log.exists())
        if before is not None:
            self.assertEqual((self.pdir / "PLAN.json").read_text(), before)
        return out["reason"]


class HookTests(ApproveCase):
    def test_a_typed_approval_is_recorded_in_the_plan_and_the_log(self):
        self.write()
        out = self.send(f"demo {self.code()}")
        self.assertIn("recorded", out["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "UserPromptExpansion")
        data = self.load()
        self.assertEqual([(a["event"], a["by"], a["via"]) for a in data["approvals"]], [("ready", "Ana", "typed"), ("approved", "Ana", "typed")])
        self.assertEqual(plan.effective_state(data), "approved")
        entry = json.loads(self.log.read_text())
        self.assertEqual(set(entry), {"plan_sha256", "name", "root", "by", "source_commit", "at", "session_id"})
        self.assertEqual((entry["plan_sha256"], entry["name"], entry["root"], entry["by"], entry["session_id"]),
                         (plan.plan_hash(data), "demo", str(self.root), "Ana", "s1"))
        self.assertTrue(approve.is_typed(data))

    def test_ready_is_added_only_when_needed(self):
        self.write()
        data = self.load()
        plan.apply_event(data, {"event": "mark-ready", "by": "Ana", "role": "author", "on": "2026-12-30"})
        plan.save_plan(self.pdir, data)
        self.send(f"demo {self.code()}")
        self.assertEqual([a["event"] for a in self.load()["approvals"]], ["ready", "approved"])

    def test_views_that_exist_show_the_approval(self):
        self.write()
        (self.pdir / "INTENT_ARTIFACT.md").write_text("old")
        self.send(f"demo {self.code()}")
        self.assertIn("Current state: **approved**", (self.pdir / "INTENT_ARTIFACT.md").read_text())

    def test_it_works_from_a_folder_inside_the_project(self):
        self.write()
        (self.root / "src/deep").mkdir(parents=True)
        self.assertIn("hookSpecificOutput", self.send(f"demo {self.code()}", cwd=self.root / "src/deep"))

    def test_a_project_in_a_subfolder_is_found_when_only_one_has_the_plan(self):
        self.write()
        apps = self.root / "apps"
        apps.mkdir()
        (self.root / "verification").rename(apps / "verification")
        self.pdir = apps / "verification/demo"
        self.assertIn("hookSpecificOutput", self.send(f"demo {self.code()}"))
        self.assertEqual(json.loads(self.log.read_text())["root"], str(apps))
        self.log.unlink()
        other = self.root / "other/verification/demo"
        other.mkdir(parents=True)
        (other / "PLAN.json").write_text((self.pdir / "PLAN.json").read_text())
        self.assertBlocked(f"demo {self.code()}", "apps", "other", "Open")

    def test_other_commands_and_other_sources_are_left_alone(self):
        self.write()
        self.assertIsNone(self.send(f"demo {self.code()}", name="formal-verification:formalize-status"))
        self.assertIsNone(self.send(f"demo {self.code()}", name="formalize-approve"))
        self.assertIsNone(self.send(f"demo {self.code()}", source="project"))
        self.assertEqual(self.load()["approvals"], [])
        self.assertFalse(self.log.exists())

    def test_a_wrong_or_missing_code(self):
        self.write()
        for args in ("", "demo", f"demo {self.code()} extra"):
            self.assertBlocked(args, "<name> <code>")
        reason = self.assertBlocked("demo 00000000", "does not match")
        self.assertNotIn(self.code(), reason)             # telling it would let someone approve a plan they have not read

    def test_a_code_from_before_an_edit(self):
        self.write()
        old = self.code()
        data = self.load()
        data["intent"] = "Something else."
        plan.save_plan(self.pdir, data)
        self.assertBlocked(f"demo {old}", "does not match")

    def test_no_such_plan_and_no_way_out_of_the_folder(self):
        self.write()
        self.assertBlocked("other 00000000", "no plan named", "formalize-intent", "formalize-build")
        self.assertBlocked("../verification/demo 00000000", "no plan named")

    def test_findings_open_decisions_and_a_broken_plan(self):
        self.write(intent="x")
        data = self.load()
        data["decisions"][0].update(status="open", settled=None)
        plan.save_plan(self.pdir, data)
        self.assertBlocked(f"demo {self.code()}", "DC-1", "formalize-decide")
        data["requirements"][0]["statement"] = ""
        plan.save_plan(self.pdir, data)
        self.assertBlocked(f"demo {self.code()}", "R1: statement missing")
        (self.pdir / "PLAN.json").write_text("{")
        self.assertBlocked("demo 00000000", "not valid JSON")

    def test_a_plan_that_is_already_approved(self):
        self.write()
        self.send(f"demo {self.code()}")
        self.assertIn("already approved", self.send(f"demo {self.code()}")["reason"])
        self.assertEqual(len(self.load()["approvals"]), 2)
        self.log.unlink()                                  # an approval this computer never saw can be typed again
        self.assertIn("hookSpecificOutput", self.send(f"demo {self.code()}"))

    def test_no_git_name(self):
        test_scripts.write_plan(self.root, approvals=[])   # not a repository either
        self.assertBlocked(f"demo {self.code()}", "git config --global user.name")

    def test_a_log_that_cannot_be_written(self):
        self.write()
        (self.home / ".claude").write_text("a file, not a folder")
        self.assertBlocked(f"demo {self.code()}", "could not be recorded")

    def test_only_a_person_can_start_the_command(self):
        front = (PLUGIN / "commands/formalize-approve.md").read_text().split("---\n")[1]
        self.assertIn("disable-model-invocation: true", front.splitlines())
        hooks = json.loads((PLUGIN / "hooks/hooks.json").read_text())["hooks"]
        self.assertNotIn("UserPromptSubmit", hooks)        # it also fires for scheduled tasks and other sessions
        self.assertEqual(hooks["UserPromptExpansion"][0]["hooks"][0]["args"], ["${CLAUDE_PLUGIN_ROOT}/scripts/approve.py", "hook"])


class AcceptTests(ApproveCase):
    """A person says that a change of locked tests is right."""
    LOOK = ["the tests locked on Monday noticed this small change, and today's do not"]

    def setUp(self):
        super().setUp()
        self.write()
        self.send(f"demo {self.code()}")
        (self.pdir / "LOCK.json").write_text("{}")
        self.result(self.LOOK)

    def result(self, look):
        (self.pdir / "RESULT.json").write_text(json.dumps({"accept": {"code": "ffffffff", "list": look} if look else None}))

    def accept(self, code=None, **kw):
        return self.send(f"demo {code or approve.accept_hash((self.pdir / 'LOCK.json').read_bytes(), self.LOOK)[:8]}", name=approve.ACCEPT, **kw)

    def test_it_is_recorded_and_the_plan_stays_approved(self):
        digest, plan_text = approve.accept_hash(b"{}", self.LOOK), (self.pdir / "PLAN.json").read_text()
        self.assertIsNone(approve.accepted(digest))
        self.assertIn("Ana accepted the changed tests of 'demo'", self.accept()["hookSpecificOutput"]["additionalContext"])
        entry = approve.accepted(digest)
        self.assertEqual((entry["by"], entry["list"], entry["name"], entry["root"]), ("Ana", self.LOOK, "demo", str(self.root)))
        self.assertTrue(approve.is_typed(self.load()))
        self.assertEqual((self.pdir / "PLAN.json").read_text(), plan_text)
        self.assertIn("already accepted", self.accept()["reason"])

    def test_the_code_dies_with_the_lock_and_with_the_list(self):
        code = approve.accept_hash(b"{}", self.LOOK)[:8]
        (self.pdir / "LOCK.json").write_text("{ }")
        for look in (self.LOOK, [*self.LOOK, "another"]):
            self.result(look)
            reason = self.accept(code)["reason"]
            self.assertIn("Not accepted. The code", reason)
            self.assertNotIn(approve.accept_hash(b"{ }", look)[:8], reason)
            (self.pdir / "LOCK.json").write_text("{}")
        self.assertEqual(len(self.log.read_text().splitlines()), 1)

    def test_nothing_to_accept(self):
        self.result(None)
        self.assertIn("lists nothing to accept", self.accept()["reason"])
        (self.pdir / "RESULT.json").unlink()
        self.assertIn("lists nothing to accept", self.accept()["reason"])
        self.assertIn("<name> <code>", self.send("demo", name=approve.ACCEPT)["reason"])
        self.assertIsNone(self.accept(source="project"))

    def test_only_a_person_can_start_the_command(self):
        front = (PLUGIN / "commands/formalize-accept.md").read_text().split("---\n")[1]
        self.assertIn("disable-model-invocation: true", front.splitlines())


class TypedTests(ApproveCase):
    def approved(self) -> dict:
        self.write()
        self.send(f"demo {self.code()}")
        return self.load()

    def test_both_the_mark_and_the_log_are_needed(self):
        data = self.approved()
        self.log.write_text("not json\n[1]\n" + self.log.read_text())     # a damaged line does not hide the others
        self.assertTrue(approve.is_typed(data))
        self.log.write_text("")
        self.assertFalse(approve.is_typed(data))
        self.log.unlink()
        self.assertFalse(approve.is_typed(data))

    def test_an_approval_from_the_command_line_is_not_typed(self):
        data = self.approved()
        del data["approvals"][-1]["via"]
        self.assertFalse(approve.is_typed(data))
        self.assertFalse(approve.is_typed({"approvals": []}))
        self.assertFalse(approve.is_typed({"approvals": None}))

    def test_a_later_untyped_approval_replaces_the_typed_one(self):
        data = self.approved()
        data["approvals"].append({"event": "approved", "plan_sha256": plan.plan_hash(data)})
        self.assertFalse(approve.is_typed(data))

    def test_a_plan_edited_and_restamped_after_approval_is_not_typed(self):
        data = self.approved()
        data["intent"] = "Something else."
        self.assertEqual(plan.effective_state(data), "draft")
        data["approvals"][-1]["plan_sha256"] = plan.plan_hash(data)
        self.assertEqual(plan.effective_state(data), "approved")
        self.assertFalse(approve.is_typed(data))


    def test_the_name_and_the_baseline_must_be_the_logged_ones(self):
        for key, value in (("by", "Mallory"), ("source_commit", "f" * 40)):
            with self.subTest(key):
                self.log.unlink(missing_ok=True)
                data = self.approved()
                self.assertTrue(approve.is_typed(data))
                data["approvals"][-1][key] = value
                self.assertFalse(approve.is_typed(data))

    def test_one_entry_must_match_all_of_it(self):
        data = self.approved()
        entry = json.loads(self.log.read_text())
        self.log.write_text("".join(json.dumps({**entry, **other}) + "\n" for other in ({"by": "Bo"}, {"name": "x", "plan_sha256": "0" * 64})))
        self.assertFalse(approve.is_typed(data))            # the right hash and the right name, in different entries

    def test_an_older_approved_version_is_not_typed_again(self):
        old = self.approved()
        new = self.load()
        new["intent"] = "Something else."
        plan.save_plan(self.pdir, new)
        self.assertIn("hookSpecificOutput", self.send(f"demo {self.code()}"))
        self.assertTrue(approve.is_typed(self.load()))
        self.assertFalse(approve.is_typed(old))
        plan.save_plan(self.pdir, old)                      # a person can still go back, by typing it
        self.assertIn("hookSpecificOutput", self.send(f"demo {self.code()}"))
        self.assertTrue(approve.is_typed(self.load()))

    def test_a_cut_off_last_line_does_not_swallow_the_next_entry(self):
        self.log.parent.mkdir(parents=True)
        self.log.write_text('{"plan_sha256": "12')
        self.assertTrue(approve.is_typed(self.approved()))


class VerdictTests(ApproveCase):
    def setUp(self):
        super().setUp()
        fixture = test_scripts.ScriptTests("test_proof_pack_computes_verdicts_and_reports")
        fixture.root = self.root
        fixture._write_proof_fixture()                     # everything is proven, and two invented reviewers approve
        self.git("config", "user.name", "Ana")

    def verdict(self, *args):
        test_scripts.run("proof_pack.py", "--root", str(self.root), "--name", "demo", *args, check=True)
        data = json.loads((self.pdir / "VERDICT.json").read_text())
        return data["overall"], " | ".join(data["verdicts"][0]["reasons"])

    def test_two_invented_reviewers_and_a_command_line_approval_are_not_enough(self):
        overall, reasons = self.verdict()
        self.assertEqual(overall, "PARTLY PROVEN", reasons)
        self.assertIn("not typed by a person", reasons)
        self.assertIn("no independent review", reasons)
        test_scripts.run("receipt.py", "--root", str(self.root), "--name", "demo", check=True)
        for name in ("VERIFICATION.md", "REPORT.html", "RECEIPT.md"):
            text = (self.pdir / name).read_text()
            self.assertIn("claimed", text, name)
            self.assertIn("family-a, family-b", text, name)

    def test_a_typed_approval_still_needs_an_independent_review(self):
        self.assertIn("hookSpecificOutput", self.send(f"demo {self.code()}"))
        overall, reasons = self.verdict()
        self.assertEqual(overall, "PARTLY PROVEN", reasons)
        self.assertNotIn("not typed by a person", reasons)
        self.assertIn("no independent review", reasons)

    def test_a_github_review_by_the_approver_meets_both(self):
        self.assertEqual(self.verdict(*test_scripts.attested(self.root)), ("PROVEN", ""))
        self.assertIn("GitHub review by Ana", (self.pdir / "VERIFICATION.md").read_text())


if __name__ == "__main__":
    unittest.main()
