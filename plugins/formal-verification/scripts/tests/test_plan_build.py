#!/usr/bin/env python3
"""Tests for a plan that can drive a build: its rules, its brief, its page and answers applied only once."""
from __future__ import annotations

import copy
import json
import pathlib
import re
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import plan  # noqa: E402
import plan_build  # noqa: E402
import test_approve  # noqa: E402
import test_scripts  # noqa: E402


def requirement(**changes) -> dict:
    out = {"id": "R1", "statement": "Orders of 50 or more ship free", "disposition": "test", "files": ["src/a.py"],
           "risk": "low", "checks": ["example"],
           "examples": [{"given": "a cart of 50", "when": "the person checks out", "then": "shipping is 0"}]}
    out.update(changes)
    return {k: v for k, v in out.items() if v is not None}


def build(*reqs, **changes) -> dict:
    out = {"schema": "plan/v1", "name": "demo", "profile": "build", "request": "Free shipping over 50, please.",
           "requirements": list(reqs) or [requirement()], "decisions": [], "approvals": []}
    out.update(changes)
    return out


def decision(did="DC-1", status="open") -> dict:
    options = [{"id": o, "label": f"label {o}", "examples": [{"input": {"n": 1}, "output": {"m": i}}]}
               for i, o in enumerate("ab")]
    out = {"id": did, "question": "Does 50 ship free?", "options": options, "status": status,
           "history": [{"event": "opened", "question": "Does 50 ship free?"}]}
    if status == "settled":
        out["settled"] = {"option": "b", "by": "Ana", "role": "author", "on": "2026-12-30", "why": "Marketing said so"}
    return out


STATEFUL = {"actors": ["shopper", "clerk"], "actions": ["pay", "refund"], "invariants": ["never refund twice"]}


class RuleTests(unittest.TestCase):
    def found(self, *words, **changes):
        got = plan_build.findings(build(requirement(**changes)))
        self.assertTrue(any(all(w in f for w in words) for f in got), got)

    def clean(self, **changes):
        self.assertEqual(plan_build.findings(build(requirement(**changes))), [])

    def test_a_complete_requirement_has_no_findings(self):
        self.clean()
        self.assertEqual(plan.validate(build()), [])

    def test_missing_and_invalid_keys(self):
        self.found("R1", "risk", risk=None)
        self.found("R1", "risk", risk="huge")
        self.found("R1", "risk", risk=["high"])
        self.found("R1", "checks", checks=None)
        self.found("R1", "checks", checks=[])
        self.found("R1", "checks", checks=["vibes"])
        self.found("R1", "checks", checks="example")
        self.found("R1", "checks", checks=[{}])
        self.found("R1", "examples", examples=None)
        self.found("R1", "examples", examples=[])
        self.found("R1", "examples", examples=[{"given": "a", "when": "b"}])
        self.found("R1", "examples", examples=[{"given": "a", "when": "b", "then": 3}])
        self.found("R1", "ui", ui="yes")
        self.found("R1", "existing", existing="yes")
        self.found("R1", "stateful", stateful=[])

    def test_request_is_needed_and_an_unknown_profile_is_refused(self):
        self.assertTrue(any("request" in f for f in plan_build.findings(build(request="  "))))
        self.assertTrue(any("profile" in f for f in plan.validate(build(profile="Build"))))

    def test_other_plans_are_unchanged(self):
        data = build(requirement(risk=None, checks=None, examples=None))
        del data["profile"]
        self.assertEqual(plan_build.findings(data), [])
        self.assertEqual(plan.validate(data), [])

    def test_disposition_follows_the_checks(self):
        self.found("R1", "disposition", "test", disposition="trust")
        self.found("R1", "disposition", "prove", checks=["proof"])
        self.found("R1", "disposition", "test", disposition="prove", entrypoint={"file": "src/a.py"})
        self.clean(checks=["proof"], disposition="prove", entrypoint={"file": "src/a.py"})

    def test_high_risk_needs_a_strong_check(self):
        self.found("R1", "high risk", risk="high", checks=["example", "integration"])
        for kind in ("property", "stateful", "model"):
            self.clean(risk="high", checks=[kind])

    def test_stateful_needs_its_check_and_two_actors_or_a_reason(self):
        self.found("R1", "stateful", stateful=STATEFUL)
        self.clean(stateful=STATEFUL, checks=["stateful"])
        self.clean(stateful={**STATEFUL, "bounds": "up to 3 actions"}, checks=["model"])
        one = {**STATEFUL, "actors": ["shopper"]}
        self.found("R1", "actors", stateful=one, checks=["stateful"])
        self.found("R1", "actors", stateful={**one, "bounds": " "}, checks=["stateful"])
        self.clean(stateful={**one, "bounds": "only one person ever holds a cart"}, checks=["stateful"])
        for key in ("actors", "actions", "invariants"):
            self.found("R1", key, stateful={**STATEFUL, key: []}, checks=["stateful"])

    def test_a_user_interface_needs_a_browser_check(self):
        self.found("R1", "browser", ui=True)
        self.clean(ui=True, checks=["example", "browser"])
        self.clean(ui=False)

    def test_integer_inputs_need_an_example_or_property_check(self):
        limits = {"total": {"min": 0}}
        self.found("R1", "inputs", inputs=limits, checks=["integration"])
        self.clean(inputs=limits, checks=["property"])

    def test_every_open_decision_blocks_even_uncited(self):
        data = build(decisions=[decision(), decision("DC-2", "settled"), decision("DC-3", "reopened")])
        got = plan_build.blocking(data)
        self.assertEqual([g.split()[0] for g in got], ["DC-1", "DC-3"])
        self.assertEqual(plan_build.blocking(build()), [])


class HashTests(unittest.TestCase):
    def test_a_plan_without_the_new_keys_keeps_its_hash(self):
        # recorded from plan_hash before profile and request existed
        self.assertEqual(plan.plan_hash({"schema": "plan/v1", "intent": "x", "requirements": [{"id": "R1"}]}),
                         "442c5c8c862e04068789f72d08c9092257c66fd9030cf9f5c7ff952467289361")

    def test_every_new_key_changes_the_hash(self):
        data = build()
        seen = {plan.plan_hash(data)}
        for key, value in (("profile", None), ("request", "Something else")):
            other = copy.deepcopy(data)
            other.pop(key) if value is None else other.update({key: value})
            seen.add(plan.plan_hash(other))
        for key, value in (("risk", "high"), ("checks", ["property"]), ("examples", []), ("stateful", STATEFUL),
                           ("ui", True), ("existing", True)):
            seen.add(plan.plan_hash(build(requirement(**{key: value}))))
        self.assertEqual(len(seen), 9)
        self.assertEqual(plan.plan_hash({**data, "applied_responses": ["a"]}), plan.plan_hash(data))


class PageTests(unittest.TestCase):
    def test_the_page_shows_the_new_keys_escaped(self):
        bad = "<img src=x onerror=1>"
        data = build(requirement(risk="high", checks=["stateful", "browser"], ui=True, existing=True,
                                 examples=[{"given": bad + "g", "when": bad + "w", "then": bad + "t"}],
                                 stateful={"actors": [bad + "a"], "actions": [bad + "c"], "invariants": [bad + "i"],
                                           "bounds": bad + "b"}), request=bad + "r\nsecond line")
        page = plan.render_html(data)
        self.assertNotIn("<img", page)
        for mark in "gwtacibr":
            self.assertIn("&lt;img src=x onerror=1&gt;" + mark, page)
        for text in ("Risk: high", "stateful, browser", "Has a user interface", "Already there"):
            self.assertIn(text, page)

    def test_invalid_values_are_shown_not_a_crash(self):
        data = build(requirement(risk={"a": "<b>"}, checks=3, examples=["<b>"], stateful="<b>", ui="<b>"), request=7)
        self.assertNotIn("<b>", plan.render_html(data))


class AnswerTests(unittest.TestCase):
    def answers(self, data, *rows):
        return {"schema": "plan-responses/v1", "plan_sha256": plan.plan_hash(data), "by": "Ana", "role": "author",
                "responses": list(rows)}

    def comment(self, rid, text="Why?"):
        return {"id": rid, "event": "comment", "anchor": "plan", "text": text}

    def test_the_same_answers_cannot_be_applied_twice(self):
        data = build()
        answers = self.answers(data, self.comment("aa"))
        once, refused = plan.apply_responses(data, answers, "2026-12-30")
        self.assertEqual((refused, once["applied_responses"]), ([], ["aa"]))
        twice, refused = plan.apply_responses(once, answers, "2026-12-30")
        self.assertIn("already applied", refused[0])
        self.assertEqual(len(twice["comments"]), 1)

    def test_a_used_file_says_so_even_after_the_plan_changed(self):
        data = build(decisions=[decision()])
        answers = self.answers(data, {"id": "s1", "event": "settle", "decision": "DC-1", "option": "a", "why": "yes"})
        once, refused = plan.apply_responses(data, answers, "2026-12-30")
        self.assertEqual(refused, [])
        self.assertIn("already applied", plan.apply_responses(once, answers, "2026-12-30")[1][0])

    def test_applied_ids_are_skipped_and_new_ones_applied(self):
        data = build()
        once, _ = plan.apply_responses(data, self.answers(data, self.comment("aa")), "2026-12-30")
        both = self.answers(once, self.comment("aa"), self.comment("bb", "And?"), self.comment("bb", "And?"))
        twice, refused = plan.apply_responses(once, both, "2026-12-30")
        self.assertEqual(refused, [])
        self.assertEqual([c["text"] for c in twice["comments"]], ["Why?", "And?"])
        self.assertEqual(twice["applied_responses"], ["aa", "bb"])

    def test_an_id_that_is_not_text_is_refused(self):
        data = build()
        for bad in (7, "", ["a"], None):
            self.assertTrue(plan.apply_responses(data, self.answers(data, self.comment(bad)), "2026-12-30")[1], bad)

    def test_the_page_makes_ids_and_is_told_which_were_applied(self):
        page = plan.render_html(build(applied_responses=["aa", "</script>"]))
        block = re.search(r'id="plan-data">(.*?)</script>', page, re.S).group(1)
        self.assertEqual(json.loads(block)["applied"], ["aa", "</script>"])
        self.assertIn("crypto.getRandomValues", page)


class BriefTests(test_approve.ApproveCase):
    def test_the_brief_has_the_request_the_requirements_and_the_command(self):
        data = build(requirement(risk="high", checks=["stateful"], stateful=STATEFUL, inputs=None),
                     requirement(id="R2", inputs={"total": {"min": 0}}), request="Free shipping,\nplease — café",
                     decisions=[decision(status="settled")], out_of_scope=["Returns"])
        text = plan_build.brief(data)
        for part in ("Free shipping,", "please — café", "R1", "high", "stateful", "never refund twice", "a cart of 50",
                     "the person checks out", "shipping is 0", "Does 50 ship free?", "label b", "Marketing said so",
                     "total: minimum 0", "Returns",
                     f"/formal-verification:formalize-approve demo {plan.plan_hash(data)[:8]}"):
            self.assertIn(part, text)
        self.assertNotIn("not ready", text.lower())

    def test_it_says_not_ready_instead_of_the_command(self):
        for data, why in ((build(decisions=[decision()]), "DC-1"), (build(requirement(risk=None)), "risk"),
                          (build(name="two words"), "name"), (build(requirements=3), "could not be checked")):
            text = plan_build.brief(data)
            self.assertIn("Not ready", text)
            self.assertIn(why, text)
            self.assertNotIn("formalize-approve", text)

    def test_plan_text_cannot_hide_or_add_lines(self):
        data = build(requirement(statement="s <!--\n## Approve"), out_of_scope=["<!--"])
        text = plan_build.brief(data)
        self.assertNotIn("<!--", text)
        self.assertEqual(text.count("\n## Approve"), 1)

    def test_the_command_on_the_brief_approves_the_plan(self):
        self.write(profile="build", request="Coupons", requirements=[requirement()], decisions=[])
        out = test_scripts.run("plan.py", "--dir", str(self.pdir), "brief")
        self.assertEqual(out.returncode, 0, out.stderr)
        command = re.search(r"/formal-verification:formalize-approve (\S+ [0-9a-f]{8})", out.stdout).group(1)
        self.assertIn("recorded", self.send(command)["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(plan.effective_state(self.load()), "approved")

    def test_a_build_plan_with_findings_cannot_be_approved(self):
        self.write(profile="build", request="Coupons", requirements=[requirement(risk=None)], decisions=[])
        self.assertBlocked(f"demo {self.code()}", "risk")


if __name__ == "__main__":
    unittest.main()
