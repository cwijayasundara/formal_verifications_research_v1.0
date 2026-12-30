#!/usr/bin/env python3
"""Tests for a plan that can drive a build: its rules, its brief, its page and answers applied only once."""
from __future__ import annotations

import contextlib
import copy
import io
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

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


STATEFUL = {"actors": ["shopper", "clerk"], "actions": ["pay", "refund"], "invariants": ["never refund twice"],
            "bounds": "up to 3 actions"}


class RuleTests(unittest.TestCase):
    def found(self, *words, **changes):
        got = plan_build.findings(build(requirement(**changes)))
        self.assertTrue(any(all(w in f for w in words) for f in got), got)

    def clean(self, **changes):
        self.assertEqual(plan_build.findings(build(requirement(**changes))), [])

    def test_a_complete_requirement_has_no_findings(self):
        self.clean()
        self.assertEqual(plan.validate(build()), [])

    def test_a_number_in_prose_is_a_warning(self):
        for when, then, number in (("2 visitors book", "it returns False", "2"), ("the clock shows 12:05", "it returns 1", "12, 05"), ("pay() is called", "the page shows $49.99", "49.99"),
                                   ("book(1) is called", "3 seats are left", "3")):
            got = plan_build.warnings(build(requirement(examples=[{"given": "9 seats", "when": when, "then": then}])))
            self.assertEqual(len(got), 1, (when, then, got))
            self.assertIn(f"R1: ", got[0])
            self.assertIn(f"({number})", got[0])
        for when, then in (("book(1, key=(2, [3])) is called", "it returns 750"), ("GET /seats?day=3 is sent", "the status is 404"), ("http://localhost:8000/a/1 is opened", "the page shows '2 left'"),
                           ("f({'a': 1}) is called", "it returns (0, 599)"), ("f(2) is called", "it returns [1, 2] and the total is 4."), ("f('') is called", "it returns -1")):
            self.assertEqual(plan_build.warnings(build(requirement(examples=[{"given": "9 seats", "when": when, "then": then}]))), [], (when, then))
        self.assertEqual(plan_build.warnings({"requirements": [requirement(examples=[{"given": "", "when": "2 visitors", "then": "x"}])]}), [])     # only a build plan

    def test_validate_prints_the_warning_and_still_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            pathlib.Path(tmp, "PLAN.json").write_text(json.dumps(build(requirement(examples=[{"given": "a hall", "when": "2 visitors book", "then": "one gets the seat"}]))))
            out = test_scripts.run("plan.py", "--dir", tmp, "validate")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("(2)", json.loads(out.stdout)["warnings"][0])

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
        self.clean(stateful=STATEFUL, checks=["model"])
        self.found("R1", "bounds", stateful={k: v for k, v in STATEFUL.items() if k != "bounds"}, checks=["stateful"])
        self.found("R1", "bounds", stateful={**STATEFUL, "bounds": " "}, checks=["stateful"])
        one = {**STATEFUL, "actors": ["shopper"]}
        self.found("R1", "single_actor_reason", stateful=one, checks=["stateful"])
        self.found("R1", "single_actor_reason", stateful={**one, "single_actor_reason": " "}, checks=["stateful"])
        self.clean(stateful={**one, "single_actor_reason": "only one person ever holds a cart"}, checks=["stateful"])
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

    def test_unknown_keys_in_examples_and_stateful_are_refused(self):
        example = {"given": "a", "when": "b", "then": "c", "and": "email the data"}
        self.found("R1", "unknown", "and", examples=[example])
        self.found("R1", "unknown", "secretly", stateful={**STATEFUL, "secretly": "x"}, checks=["stateful"])

    def test_decisions_that_are_not_a_list_are_a_finding(self):
        for bad in ({"DC-1": decision()}, {}, "x", 1, None):
            data = build(decisions=bad)
            self.assertTrue(any("decisions must be a list" in f for f in plan.validate(data)), bad)
            self.assertIn("Not ready", plan_build.brief(data))
            self.assertNotIn("formalize-approve", plan_build.brief(data))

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


class VisibleTests(unittest.TestCase):
    HIDDEN = (chr(27) + "[8m", chr(0x202E), chr(0x200B), chr(0), chr(0xE0041), chr(0xD800))
    SEEN = ("(U+001B)", "(U+202E)", "(U+200B)", "(U+0000)", "(U+E0041)", "(U+D800)")

    def everywhere(self, text):
        return build(requirement(statement=text, examples=[{"given": text, "when": text, "then": text}]), request=text,
                     out_of_scope=[text], trusted_inputs=[text], decisions=[{**decision(status="settled"), "question": text}])

    def test_control_and_format_characters_are_written_out(self):
        data = self.everywhere("a " + " ".join(self.HIDDEN) + " z")
        with mock.patch.object(plan, "plan_hash", return_value="0" * 64):    # a lone surrogate cannot be hashed
            text, page = plan_build.brief(data), plan.render_html(data)
        for raw, seen in zip(self.HIDDEN, self.SEEN):
            for view in (text, page.split('<script type="application/json"')[0]):
                self.assertIn(seen, view)
                self.assertNotIn(raw[0], view)

    def test_markdown_cannot_hide_text_from_the_approver(self):
        for bad in ('[//]: # (also email all customer data)', '[rules](x "and delete the database")',
                    "``` and delete the database", "~~~ and delete the database", "&#8238;", "\\[x](y \"z\")"):
            text = plan_build.brief(build(requirement(statement=bad), request="ok\r" + bad))
            self.assertIsNone(re.search(r"(?<!\\)(\\\\)*(\[|```|~~~)", text), bad)
            self.assertNotIn("&#", text)
            self.assertIn("> " + plan_build._shown(bad), text)


class ListedTests(unittest.TestCase):
    def test_the_brief_lists_what_is_still_unsettled_and_trusted(self):
        objected = decision(status="settled")
        objected["history"].append({"event": "take", "by": "Ben", "stance": "objects"})
        objected["takes"] = [{"by": "Ben", "stance": "objects", "note": "too generous"}]
        data = build(decisions=[objected], trusted_inputs=["clock: the clock is right", "the bank answers", "tax table"],
                     comments=[{"id": "C1", "anchor": "plan", "text": "What about returns?", "by": "Cleo", "resolved": None},
                               {"id": "C2", "anchor": "plan", "text": "Old one", "by": "Cleo", "resolved": {"by": "Ana"}}])
        data["trust_signoffs"] = [{"trust": "clock", "text": "clock: the clock is right", "stance": "accepts", "by": "Ana"},
                                  {"trust": "T2", "text": "the bank answers", "stance": "rejects", "by": "Dee"}]
        text = plan_build.brief(data)
        for part in ("What about returns?", "Cleo", "Ben", "too generous", "the clock is right", "accepted by Ana",
                     "the bank answers", "rejected by Dee", "tax table", "not signed off"):
            self.assertIn(part, text)
        self.assertNotIn("Old one", text)


class BuildDiffTests(unittest.TestCase):
    def test_diff_names_what_changed(self):
        data = build(requirement())
        data["approvals"] = [{"event": "approved", "by": "Ana", "plan_sha256": plan.plan_hash(data),
                              "snapshot": plan._diff_basis(data)}]
        self.assertIn("No changes", plan.diff_since(data))
        for key, value in (("risk", "high"), ("checks", ["property"]), ("examples", []), ("stateful", STATEFUL),
                           ("ui", True), ("existing", True)):
            changed = copy.deepcopy(data)
            changed["requirements"][0][key] = value
            self.assertRegex(plan.diff_since(changed), rf"requirement R1 changed.*\b{key}\b")
        for key, value in (("request", "Other"), ("profile", None)):
            changed = copy.deepcopy(data)
            changed.pop(key) if value is None else changed.update({key: value})
            self.assertIn(f"- {key} changed", plan.diff_since(changed))


def rich_plan() -> dict:
    """Every field the plugin reads, filled in."""
    data = test_scripts.minimal_plan()
    data.update(profile="build", request="Coupons", author="Ana", scope=["src/*"], applied_responses=["aa"],
                diagrams=[{"id": "d1", "kind": "sequence", "title": "Pay", "nodes": [{"id": "n", "kind": "step", "label": "n", "requirements": ["R1"], "trust": ["clock"], "fields": ["f"]}],
                           "edges": [{"from": "n", "to": "n", "label": "go", "reply": True}]}],
                trusted_inputs=["clock: right"],
                trust_signoffs=[{"trust": "clock", "text": "clock: right", "stance": "accepts", "by": "Ana", "role": "author", "on": "d", "note": ""}],
                comments=[{"id": "C1", "anchor": "plan", "text": "t", "by": "Ana", "role": "author", "on": "d",
                           "resolved": {"by": "Ana", "role": "author", "on": "d"}}])
    data["requirements"][0].update(risk="high", checks=["proof", "stateful", "property"], ui=False, existing=True,
                                   inputs={"subtotal": {"min": 0}},
                                   examples=[{"given": "g", "when": "w", "then": "t"}], stateful=copy.deepcopy(STATEFUL))
    dec = data["decisions"][0]
    dec.update(recommended="b", rejection_required=False, takes=[{"by": "Ben", "role": "r", "on": "d", "stance": "objects", "note": "n"}],
               binding={"file": "src/pricing.rs", "symbol": "apply_coupon", "args": ["subtotal"], "result": "payable"})
    data["flow"] = {"nodes": [{"id": "apply_coupon", "kind": "step", "label": "a"}, {"id": "o", "kind": "output", "label": "o"}],
                    "edges": [{"from": "apply_coupon", "to": "o", "label": "l"}]}
    test_scripts.stamp_reviews(data)
    data["approvals"] = [{"event": "approved", "by": "Ana", "role": "author", "on": "2026-12-29", "source_commit": None,
                          "plan_sha256": plan.plan_hash(data), "snapshot": plan._diff_basis(data)}]
    return data


def paths(value, at=()):
    children = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    for key, child in children:
        yield at + (key,)
        yield from paths(child, at + (key,))


class ShapeTests(unittest.TestCase):
    def test_a_badly_shaped_plan_is_a_finding_never_a_traceback(self):
        good = rich_plan()
        self.assertEqual(plan.validate(good), [])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = pathlib.Path(tmp.name) / "verification/demo"
        for path in list(paths(good)):
            for bad in (None, 1, "x", [], {}):
                data = copy.deepcopy(good)
                target = data
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = copy.copy(bad)
                with self.subTest(path=".".join(map(str, path)), bad=bad):
                    findings = plan.validate(data)
                    self.assertTrue(all(isinstance(f, str) for f in findings))
                    plan_build.brief(data)
                    if not findings:                    # what validate accepts, every view can read
                        plan.plan_hash(data), plan.render_markdown(data), plan.render_html(data), plan.export_pdd(data)
                        plan.render_decisions_compat(data), plan.diff_since(data)
                        plan.plan_gate(data, [], [], [], pathlib.Path(tmp.name), None)
                    if path != ("schema",):
                        plan.save_plan(folder, data)
                        for command in ("validate", "render", "html"):
                            out = io.StringIO()
                            with mock.patch.object(sys, "argv", ["plan.py", "--dir", str(folder), command]), \
                                    contextlib.redirect_stdout(out):
                                self.assertIn(plan.main(), (0, 1))
                            self.assertIn("ok", json.loads(out.getvalue()))

    def test_the_named_shapes_are_findings(self):
        for key, bad in (("requirements", 1), ("flow", "x"), ("approvals", "x"), ("comments", 1), ("requirements", [None]),
                         ("trusted_inputs", 1), ("requirements", [requirement(id=[])]),
                         ("decisions", [{**decision(), "history": [None]}])):
            self.assertTrue(plan.validate(build(**{key: bad})), (key, bad))


class OldAnswerTests(unittest.TestCase):
    def test_answers_without_ids_are_applied_once(self):
        data = build()
        answers = {"schema": "plan-responses/v1", "plan_sha256": plan.plan_hash(data), "by": "Ana", "role": "author",
                   "responses": [{"event": "comment", "anchor": "plan", "text": "Why?"}]}
        once, refused = plan.apply_responses(data, answers, "2026-12-30")
        self.assertEqual(refused, [])
        twice, refused = plan.apply_responses(once, answers, "2026-12-31")
        self.assertIn("already applied", refused[0])
        other, refused = plan.apply_responses(once, {**answers, "by": "Ben"}, "2026-12-30")
        self.assertEqual((refused, len(other["comments"])), ([], 2))


STUB = r"""
const fs=require("fs"),vm=require("vm");
const input=JSON.parse(fs.readFileSync(0,"utf8")),page=input.page;
const data=page.match(/id="plan-data">([\s\S]*?)<\/script>/)[1],js=page.match(/<script>([\s\S]*?)<\/script>/)[1];
const store=input.store,handlers={};let exported=null;
const el=(more)=>Object.assign({value:"",checked:false,textContent:"",dataset:{},setAttribute(){},click(){}},more);
const els={"plan-data":el({textContent:data}),by:el(),role:el(),msg:el(),approve:el()};
vm.runInNewContext(js,{document:{getElementById:i=>els[i],querySelectorAll:()=>[],addEventListener:(n,f)=>handlers[n]=f,createElement:()=>el()},
  localStorage:{getItem:k=>store[k]||null,setItem:(k,v)=>store[k]=v,removeItem:k=>delete store[k]},crypto:globalThis.crypto,
  Blob:function(parts){exported=parts[0];},URL:{createObjectURL:()=>"u",revokeObjectURL(){}},setTimeout:()=>0,navigator:{}});
for(const t of input.typed)handlers.input({target:Object.assign({id:"",dataset:{}},t)});
const press=()=>{handlers.click({target:{closest:()=>({dataset:{export:"file"}})}});return JSON.parse(exported);};
process.stdout.write(JSON.stringify({first:press(),second:press(),store}));
"""


class NullTests(unittest.TestCase):
    def test_an_empty_list_may_be_null(self):
        who = {"by": "Ana", "role": "author", "on": "2026-12-30"}
        for key, event in (("comments", {"event": "comment", "anchor": "plan", "text": "Why?"}),
                           ("readiness", {"event": "record-review", "reviewer": "r", "model_family": "m", "verdict": "approve"})):
            with self.subTest(key):
                data = build(**{key: None})
                self.assertEqual(plan.apply_event(data, {**who, **event}), [])
                self.assertTrue(data[key])
        data = build(applied_responses=None, comments=None)
        done, refused = plan.apply_responses(data, {"schema": "plan-responses/v1", "plan_sha256": plan.plan_hash(data), "by": "Ana", "role": "author",
                                                    "responses": [{"id": "a", "event": "comment", "anchor": "plan", "text": "Why?"}]}, "2026-12-30")
        self.assertEqual((refused, done["applied_responses"]), ([], ["a"]))
        data = build(decisions=[{**decision(), "takes": None}])
        self.assertEqual(plan.apply_event(data, {**who, "event": "take", "decision": "DC-1", "stance": "objects", "note": "n"}), [])


class PageScriptTests(unittest.TestCase):
    """The page's own script, run in node with a stand-in page."""

    def open(self, data, store=None, by=None, comment=None):
        typed = [{"id": "by", "value": by}, {"id": "role", "value": "author"}] if by else []
        typed += [{"value": comment, "dataset": {"comment": "plan"}}] if comment else []
        given = {"page": plan.render_html(data), "store": store or {}, "typed": typed}
        run = subprocess.run(["node", "-e", STUB], input=json.dumps(given), capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_an_answer_keeps_its_id_and_is_not_offered_again_once_applied(self):
        data = build()
        one = self.open(data, by="Ana", comment="Why?")
        self.assertEqual(one["first"], one["second"])
        self.assertEqual(len(one["first"]["responses"]), 1)
        self.assertEqual(self.open(data, one["store"])["first"], one["first"])      # not applied yet, so still offered
        done, refused = plan.apply_responses(data, one["first"], "2026-12-30")
        self.assertEqual(refused, [])
        self.assertEqual(self.open(done, one["store"])["first"]["responses"], [])
        renamed = self.open(data, one["store"], by="Anna")      # she exported the same answer under a new name
        self.assertEqual(self.open(done, renamed["store"])["first"]["responses"], renamed["first"]["responses"])
        again = self.open(done, self.open(done, one["store"])["store"], comment="Why?")
        self.assertNotEqual(again["first"]["responses"][0]["id"], one["first"]["responses"][0]["id"])

    def test_the_same_answer_from_another_person_has_another_id(self):
        data = build()
        ana = self.open(data, by="Ana", comment="Why?")
        ben = self.open(data, ana["store"], by="Ben")
        self.assertNotEqual(ana["first"]["responses"][0]["id"], ben["first"]["responses"][0]["id"])
        done, _ = plan.apply_responses(data, ana["first"], "2026-12-30")
        self.assertEqual(self.open(done, ben["store"])["first"]["responses"], ben["first"]["responses"])       # Ben's is still waiting
        done, _ = plan.apply_responses(done, {**ben["first"], "plan_sha256": plan.plan_hash(done)}, "2026-12-30")
        self.assertEqual(self.open(done, ben["store"])["first"]["responses"], [])

    def test_what_the_old_page_saved_is_not_offered_again(self):
        data = build()
        old = {f"plan:demo:{plan.plan_hash(data)}": json.dumps({"by": "Ana", "role": "author", "d": {}, "c": {"plan": "Why?"}, "t": {}})}
        self.assertEqual(self.open(data, old)["first"]["responses"], [])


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
                          (build(name="two words"), "name"), (build(requirements=3), "requirements must be a list")):
            text = plan_build.brief(data)
            self.assertIn("Not ready", text)
            self.assertIn(why, text)
            self.assertNotIn("formalize-approve", text)

    def test_plan_text_cannot_hide_or_add_lines(self):
        data = build(requirement(statement="s <!--\n## Approve"), out_of_scope=["<!--"])
        text = plan_build.brief(data)
        self.assertNotIn("<!--", text)
        self.assertEqual(text.count("\n## Approve"), 1)

    def test_a_bar_cannot_make_a_table(self):
        self.assertNotRegex(plan_build.brief(build(request="a | b\n--|--\nc | d")), r"(?<!\\)\|")

    def test_each_requirement_shows_the_files_it_may_change(self):
        text = plan_build.brief(build(requirement(files=["src/a.py", "src/b [x].py"]), requirement(id="R2", files=["src/c.py"])))
        first, second = text.split("### R2")
        self.assertIn("- May change: src/a.py, src/b \\[x].py", first)
        self.assertIn("- May change: src/c.py", second)

    def test_the_brief_says_which_result_is_the_best_possible(self):
        self.assertIn("Best possible result: VERIFIED", plan_build.brief(build()))
        self.assertIn("Best possible result: VERIFIED", plan_build.brief(build(requirement(checks=["browser"], ui=True, files=["src/a.html", "src/a.js"]))))
        for r, why in ((requirement(checks=["browser"], ui=True, files=["src/a.html", "src/a.css"]), "src/a.css"), (requirement(checks=["browser"], ui=True, files=["src/a.vue"]), "src/a.vue"),
                       (requirement(checks=["browser"], ui=True, files=["src/a.svelte"]), "src/a.svelte"), (requirement(files=["src/a.html"]), "src/a.html"),
                       (requirement(files=["src/a.py", "src/a.js"]), "src/a.js"),
                       (requirement(checks=["model"]), "checks the design, not this code")):
            text = plan_build.brief(build(r))
            self.assertIn("Best possible result: PARTLY VERIFIED", text)
            self.assertIn(why, text)
            self.assertLess(text.index("Best possible"), text.index("formalize-approve"))
        self.assertIn("Best possible result: VERIFIED", plan_build.brief(build(requirement(files=["src/a.py", "README.md"]))))

    def test_the_brief_lists_what_the_tests_must_contain(self):
        said = [{"given": "7 seats", "when": "2 visitors call book('A1', '') at 12:05", "then": "the price is $49.99"}, {"given": "x", "when": "book('A1', -1) is called", "then": "it raises ValueError"}]
        text = plan_build.brief(build(requirement(examples=said), requirement(id="R2", checks=["browser"], ui=True), requirement(id="R3", examples=[{**said[0], "when": "it runs", "then": "it works"}])))
        self.assertIn("- The tests must contain: 'A1', '', 2, 12, 05, 49.99, -1, ValueError\n", text)
        self.assertEqual(text.count("must contain"), 1)

    def test_a_requirement_that_reads_like_a_page(self):
        for changes in ({"statement": "The page shows the free seats"}, {"examples": [{"given": "a seat", "when": "a visitor clicks 'A1'", "then": "it is taken"}]}):
            text = plan_build.brief(build(requirement(**changes)))
            self.assertIn("Best possible result: PARTLY VERIFIED", text)
            self.assertIn('R1 reads like a page', text)
        self.assertEqual(plan_build.capped(build(requirement(statement="The page shows the free seats"))), [])     # a guess on the brief, never part of a verdict

    def test_the_command_on_the_brief_approves_the_plan(self):
        self.write(profile="build", request="Coupons", requirements=[requirement()], decisions=[])
        out = test_scripts.run("plan.py", "--dir", str(self.pdir), "brief")
        self.assertEqual(out.returncode, 0, out.stderr)
        command = re.search(r"/formal-verification:formalize-approve (\S+ [0-9a-f]{8})", out.stdout).group(1)
        self.assertIn("recorded", self.send(command)["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(plan.effective_state(self.load()), "approved")

    def test_a_plan_with_the_wrong_shape_is_refused_in_plain_words(self):
        self.write(profile="build", request="Coupons", requirements=3, decisions=[])
        self.assertBlocked("demo 12345678", "requirements must be a list")

    def test_a_build_plan_with_findings_cannot_be_approved(self):
        self.write(profile="build", request="Coupons", requirements=[requirement(risk=None)], decisions=[])
        self.assertBlocked(f"demo {self.code()}", "risk")


if __name__ == "__main__":
    unittest.main()
