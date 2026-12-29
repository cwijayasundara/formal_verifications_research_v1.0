#!/usr/bin/env python3
"""Plan artifact for the formal-verification plugin.

PLAN.json is the source of truth for intent, requirements, decisions, the flow
map and approvals. This script validates it, records person-only state
transitions, renders views, and computes the plan gate that proof_pack.py
adds to its verdict. Standard library only; deterministic output; no network.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import html
import json
import pathlib
import sys

SCHEMA = "plan/v1"
STATES = ("draft", "ready", "approved")
DISPOSITIONS = ("prove", "test", "trust", "not_applicable")
DECISION_STATUSES = ("open", "settled", "reopened", "discarded")
NODE_KINDS = ("input", "step", "output", "external", "trusted")
AGENT_ROLE = "agent"
WHY_LIMIT = 300


class PlanError(Exception):
    """PLAN.json is missing or not a plan/v1 object."""


# --- load / save / hash -----------------------------------------------------

def load_plan(plan_dir: pathlib.Path) -> dict:
    path = pathlib.Path(plan_dir) / "PLAN.json"
    if not path.exists():
        raise PlanError(f"plan missing: {path}")
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise PlanError(f"plan is not valid JSON: {path}: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise PlanError(f"plan is not a {SCHEMA} object: {path}")
    return data


def save_plan(plan_dir: pathlib.Path, plan: dict) -> None:
    plan_dir = pathlib.Path(plan_dir)
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / "PLAN.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n")


def plan_hash(plan: dict) -> str:
    """SHA-256 of the binding content. Takes, history and readiness are excluded."""
    decisions = []
    for d in plan.get("decisions") or []:
        decisions.append({
            "id": d.get("id"),
            "question": d.get("question"),
            "options": d.get("options"),
            "anchor": d.get("anchor"),
            "status": d.get("status"),
            "settled": d.get("settled"),
        })
    hashed = {
        "intent": plan.get("intent"),
        "requirements": plan.get("requirements"),
        "flow": plan.get("flow"),
        "out_of_scope": plan.get("out_of_scope"),
        "trusted_inputs": plan.get("trusted_inputs"),
        "decisions": decisions,
    }
    blob = json.dumps(hashed, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


# --- validate --------------------------------------------------------------

def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _examples_by_input(option: dict) -> dict:
    out: dict[str, list] = {}
    for ex in option.get("examples") or []:
        if isinstance(ex, dict):
            out.setdefault(_canonical(ex.get("input")), []).append(ex.get("output"))
    return out


def validate(plan: dict) -> list[str]:
    findings: list[str] = []
    seen_req: set[str] = set()
    seen_dec: set[str] = set()
    nodes = {n.get("id") for n in (plan.get("flow") or {}).get("nodes") or [] if isinstance(n, dict)}

    reqs = plan.get("requirements")
    if not isinstance(reqs, list) or not reqs:
        findings.append("plan: requirements missing or empty")
        reqs = []
    for r in reqs:
        if not isinstance(r, dict):
            findings.append("plan: requirement entry is not an object")
            continue
        rid = str(r.get("id") or "?")
        if rid in seen_req:
            findings.append(f"{rid}: duplicate requirement id")
        seen_req.add(rid)
        if not str(r.get("statement") or "").strip():
            findings.append(f"{rid}: statement missing")
        if r.get("disposition") not in DISPOSITIONS:
            findings.append(f"{rid}: disposition must be one of {', '.join(DISPOSITIONS)}")
        entry = r.get("entrypoint") or {}
        if r.get("disposition") == "prove" and not str(entry.get("file") or "").strip():
            findings.append(f"{rid}: a prove requirement needs entrypoint.file")
        if not isinstance(r.get("files"), list) or not r.get("files"):
            findings.append(f"{rid}: files missing (list the files this requirement governs)")
        for did in r.get("decisions") or []:
            findings += [f"{rid}: unknown decision {did}"] if did not in plan_ids(plan) else []

    decs = plan.get("decisions")
    if not isinstance(decs, list):
        decs = []
    for d in decs:
        if not isinstance(d, dict):
            findings.append("plan: decision entry is not an object")
            continue
        did = str(d.get("id") or "?")
        if did in seen_dec:
            findings.append(f"{did}: duplicate decision id (a discarded id is retired)")
        seen_dec.add(did)
        if not str(d.get("question") or "").strip():
            findings.append(f"{did}: question missing")
        if d.get("status") not in DECISION_STATUSES:
            findings.append(f"{did}: status must be one of {', '.join(DECISION_STATUSES)}")
        anchor = d.get("anchor")
        if anchor and anchor.get("node") not in nodes:
            findings.append(f"{did}: anchor node '{anchor.get('node')}' is not a flow node")
        options = d.get("options")
        if not isinstance(options, list) or len(options) < 1:
            findings.append(f"{did}: at least one option is required")
            options = []
        opt_ids: set[str] = set()
        for o in options:
            if not isinstance(o, dict):
                findings.append(f"{did}: option entry is not an object")
                continue
            oid = str(o.get("id") or "?")
            if oid in opt_ids:
                findings.append(f"{did}: duplicate option id {oid}")
            opt_ids.add(oid)
            examples = o.get("examples")
            if not isinstance(examples, list) or not examples:
                findings.append(f"{did}: option {oid} needs at least one worked example")
                continue
            for ex in examples:
                if not isinstance(ex, dict) or "input" not in ex or "output" not in ex:
                    findings.append(f"{did}: option {oid} example needs input and output")
        for a, b in _indistinguishable_pairs(options):
            findings.append(
                f"{did}: options {a} and {b} are indistinguishable on their examples "
                "(same output for the same input)")
        history = d.get("history")
        if not isinstance(history, list) or not history or history[0].get("event") != "opened":
            findings.append(f"{did}: history must start with an opened event")
        else:
            original = history[0].get("question")
            edited = any(h.get("event") == "edited" for h in history)
            if original is not None and original != d.get("question") and not edited:
                findings.append(
                    f"{did}: question changed without an edited history event")
        settled = d.get("settled")
        if d.get("status") == "settled":
            if not isinstance(settled, dict):
                findings.append(f"{did}: settled decision has no settled record")
            else:
                if str(settled.get("option")) not in opt_ids:
                    findings.append(f"{did}: settled option '{settled.get('option')}' is not one of its options")
                for key in ("by", "role", "on"):
                    if not str(settled.get(key) or "").strip():
                        findings.append(f"{did}: settled.{key} missing")
                if str(settled.get("role") or "").strip().lower() == AGENT_ROLE:
                    findings.append(f"{did}: settled by an agent role; only a person settles a decision")
                why = str(settled.get("why") or "").strip()
                if not why:
                    findings.append(f"{did}: settled.why is empty")
                elif len(why) > WHY_LIMIT:
                    findings.append(f"{did}: settled.why is longer than {WHY_LIMIT} characters")
                if d.get("rejection_required"):
                    outcomes = {(ex.get("outcome") or "accepts") for o in options if o.get("id") == settled.get("option")
                                for ex in o.get("examples") or [] if isinstance(ex, dict)}
                    if not {"accepts", "rejects"} <= outcomes:
                        findings.append(f"{did}: rejection_required but the settled option has no accepts and rejects examples")
        elif settled:
            findings.append(f"{did}: status {d.get('status')} but a settled record is present")

    approvals = plan.get("approvals")
    if not isinstance(approvals, list):
        findings.append("plan: approvals must be a list")
    else:
        for ev in approvals:
            if isinstance(ev, dict) and str(ev.get("role") or "").strip().lower() == AGENT_ROLE:
                findings.append(f"plan: approval event '{ev.get('event')}' recorded by an agent role")
    return findings


def plan_ids(plan: dict) -> set:
    return {d.get("id") for d in plan.get("decisions") or [] if isinstance(d, dict)}


def _indistinguishable_pairs(options: list) -> list:
    pairs = []
    valid = [o for o in options if isinstance(o, dict)]
    for i, a in enumerate(valid):
        for b in valid[i + 1:]:
            ea, eb = _examples_by_input(a), _examples_by_input(b)
            shared = [k for k in ea if k in eb]
            if shared and all(ea[k][0] == eb[k][0] for k in shared):
                pairs.append((a.get("id"), b.get("id")))
    return pairs



# --- person-only events ----------------------------------------------------

PERSON_ONLY = ("settle", "reopen", "discard", "mark-ready", "approve", "convert-to-draft")
HISTORY_NAMES = {"reopen": "reopened", "discard": "discarded", "settle": "settled", "take": "take"}
TAKES = ("supports", "objects")
REVIEW_VERDICTS = ("approve", "findings")


def _decision(plan: dict, did: str) -> dict | None:
    return next((d for d in plan.get("decisions") or [] if isinstance(d, dict) and d.get("id") == did), None)


def _refusals(plan: dict) -> list[str]:
    findings = validate(plan)
    return [f"plan has findings: {f}" for f in findings]


def apply_event(plan: dict, args: dict) -> list[str]:
    """Apply one person action to the plan in memory. Returns refusals; empty means applied.

    args keys: event, by, role, on, and per event: decision, option, why, marks,
    stance, note, reviewer, model_family, verdict.
    """
    event = args["event"]
    role = str(args.get("role") or "").strip().lower()
    refusals: list[str] = []
    if not str(args.get("by") or "").strip():
        refusals.append("by is required")
    if event in PERSON_ONLY and role == AGENT_ROLE:
        refusals.append(f"only a person may record '{event}'; role '{AGENT_ROLE}' is refused")
    if refusals:
        return refusals

    def history(d: dict | None, extra: dict | None = None) -> None:
        entry = {"event": HISTORY_NAMES.get(event, event), "by": args["by"], "role": args.get("role"),
                 "on": args.get("on")}
        if extra:
            entry.update(extra)
        target = d["history"] if d is not None else plan.setdefault("approval_history", [])
        target.append(entry)

    if event in ("settle", "reopen", "discard", "take"):
        d = _decision(plan, str(args.get("decision") or ""))
        if d is None:
            return [f"decision {args.get('decision')} not found"]
        if event == "settle":
            if d.get("status") not in ("open", "reopened"):
                return [f"decision {d['id']} is not open (status {d.get('status')})"]
            option = str(args.get("option") or "")
            if option not in {o.get("id") for o in d.get("options") or []}:
                return [f"decision {d['id']} has no option {option}"]
            why = str(args.get("why") or "").strip()
            if not why:
                return [f"decision {d['id']}: settled.why is required"]
            if len(why) > WHY_LIMIT:
                return [f"decision {d['id']}: why is longer than {WHY_LIMIT} characters"]
            d["settled"] = {"option": option, "by": args["by"], "role": args.get("role"), "on": args.get("on"),
                            "why": why}
            if args.get("marks"):
                d["settled"]["marks"] = args["marks"]
            d["status"] = "settled"
            history(d, {"option": option})
        elif event == "reopen":
            if d.get("status") != "settled":
                return [f"decision {d['id']} is not settled (status {d.get('status')})"]
            history(d, {"previous": d.get("settled")})
            d["settled"] = None
            d["status"] = "reopened"
        elif event == "discard":
            if d.get("status") == "discarded":
                return [f"decision {d['id']} is already discarded"]
            history(d, {"previous_status": d.get("status")})
            if d.get("settled"):
                d["history"][-1]["previous"] = d["settled"]
            d["settled"] = None
            d["status"] = "discarded"
        else:  # take
            stance = str(args.get("stance") or "")
            if stance not in TAKES:
                return [f"stance must be one of {', '.join(TAKES)}"]
            d.setdefault("takes", []).append({"by": args["by"], "role": args.get("role"), "on": args.get("on"),
                                              "stance": stance, "note": str(args.get("note") or "")})
            history(d, {"stance": stance})
        refusals = _refusals(plan)
        if refusals:
            return refusals
        return []

    if event == "record-review":
        verdict = str(args.get("verdict") or "")
        if verdict not in REVIEW_VERDICTS:
            return [f"verdict must be one of {', '.join(REVIEW_VERDICTS)}"]
        if not str(args.get("reviewer") or "").strip() or not str(args.get("model_family") or "").strip():
            return ["reviewer and model_family are required"]
        plan.setdefault("readiness", {}).setdefault("reviews", []).append(
            {"reviewer": args["reviewer"], "model_family": args["model_family"], "verdict": verdict,
             "on": args.get("on"), "note": str(args.get("note") or "")})
        return []

    if event == "mark-ready":
        refusals = _refusals(plan)
        if refusals:
            return refusals
        plan.setdefault("approvals", []).append(
            {"event": "ready", "by": args["by"], "role": args.get("role"), "on": args.get("on"),
             "plan_sha256": plan_hash(plan)})
        return []

    if event == "approve":
        refusals = _refusals(plan)
        if refusals:
            return refusals
        if effective_state(plan) != "ready":
            return [f"plan is {effective_state(plan)}; mark it ready before approving it"]
        plan.setdefault("approvals", []).append(
            {"event": "approved", "by": args["by"], "role": args.get("role"), "on": args.get("on"),
             "plan_sha256": plan_hash(plan)})
        return []

    if event == "convert-to-draft":
        if effective_state(plan) != "approved":
            return [f"plan is {effective_state(plan)}; only an approved plan can be converted to draft"]
        plan.setdefault("approvals", []).append(
            {"event": "draft", "by": args["by"], "role": args.get("role"), "on": args.get("on"),
             "plan_sha256": plan_hash(plan)})
        return []

    return [f"unknown event {event}"]

# --- state -----------------------------------------------------------------

def effective_state(plan: dict) -> str:
    """draft / ready / approved, from approvals and the current plan hash."""
    events = plan.get("approvals") or []
    if not events:
        return "draft"
    latest = events[-1]
    if not isinstance(latest, dict) or latest.get("plan_sha256") != plan_hash(plan):
        return "draft"
    name = latest.get("event")
    return name if name in STATES else "draft"


# --- gate ------------------------------------------------------------------

def _git_head(root: pathlib.Path) -> str | None:
    import subprocess
    try:
        proc = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout.strip() if proc.returncode == 0 else None


def plan_gate(plan: dict | None, findings: list[str], requirements: list[dict],
              passing_formal: list[dict], root: pathlib.Path, head: str | None) -> dict:
    """Plan gate result for proof_pack.py: failures (NOT PROVEN), partial (PARTLY PROVEN), summary."""
    failures: list[str] = []
    partial: list[str] = []
    summary: dict = {
        "state": None, "approver": None, "approved_on": None, "open_decisions": [],
        "review_families": [], "requirements": 0, "traced": 0,
    }
    if plan is None:
        failures.append("plan: PLAN.json missing")
        return {"failures": failures, "partial": partial, "summary": summary}
    failures.extend(f"plan: {f}" for f in findings)

    state = effective_state(plan)
    summary["state"] = state
    approved = [e for e in plan.get("approvals") or [] if isinstance(e, dict) and e.get("event") == "approved"]
    if approved:
        summary["approver"] = approved[-1].get("by")
        summary["approved_on"] = approved[-1].get("on")
    if state != "approved":
        failures.append(f"plan: state is {state}; evidence needs an approved plan")

    tracked = set()
    for f in passing_formal:
        tracked.update((f.get("source_hashes") or {}).keys())
    tracked = sorted(t for t in tracked if not t.endswith("PLAN.json"))
    plan_reqs = [r for r in plan.get("requirements") or [] if isinstance(r, dict)]
    plan_ids_req = {str(r.get("id")): r for r in plan_reqs}
    evidence_ids = {str(r.get("id")) for r in requirements if isinstance(r, dict)}
    summary["requirements"] = len(plan_reqs)

    for rid in sorted(evidence_ids - set(plan_ids_req)):
        failures.append(f"plan: evidence requirement {rid} is not in the plan (unplanned requirement)")
    for rid, r in sorted(plan_ids_req.items()):
        if r.get("disposition") == "not_applicable":
            continue
        if rid in evidence_ids:
            summary["traced"] += 1
        else:
            failures.append(f"plan: requirement {rid} has no evidence requirement")
        entry = (r.get("entrypoint") or {}).get("file")
        if entry and r.get("disposition") == "prove" and entry not in tracked:
            failures.append(
                f"plan: requirement {rid} entrypoint file {entry} is not in the passing formal evidence "
                "(the entrypoint was not proved as itself)")
        for did in r.get("decisions") or []:
            d = next((x for x in plan.get("decisions") or [] if isinstance(x, dict) and x.get("id") == did), None)
            if d and d.get("status") in ("open", "reopened"):
                msg = f"plan: requirement {rid} depends on open decision {did} (assumed, not approved)"
                if msg not in partial:
                    partial.append(msg)
                if did not in summary["open_decisions"]:
                    summary["open_decisions"].append(did)
    listed = {f for r in plan_reqs for f in (r.get("files") or [])}
    for rel in tracked:
        if rel not in listed:
            failures.append(f"plan: {rel} changed but is listed by no requirement (unplanned change)")

    families = sorted({str(rv.get("model_family")) for rv in (plan.get("readiness") or {}).get("reviews") or []
                       if isinstance(rv, dict) and rv.get("verdict") == "approve" and rv.get("model_family")})
    summary["review_families"] = families
    if len(families) < 2:
        partial.append(
            f"plan: independently reviewed by {len(families)} model family(ies); two different families approve "
            "at most PARTLY PROVEN")

    source_commit = plan.get("source_commit")
    if source_commit:
        if head is None:
            failures.append("plan: source_commit is set but the working tree HEAD could not be read")
        elif source_commit != head:
            failures.append(f"plan: source_commit {source_commit[:12]} differs from HEAD {head[:12]}")

    return {"failures": failures, "partial": partial, "summary": summary}


# --- CLI (validate / gate) -------------------------------------------------

def _plan_dir(arg: str) -> pathlib.Path:
    return pathlib.Path(arg).resolve()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", required=True, help="directory holding PLAN.json")
    sub = parser.add_subparsers(dest="command", required=True)

    def person(name: str, decision: bool = False):
        sp = sub.add_parser(name)
        sp.add_argument("--by", required=True)
        sp.add_argument("--role", required=True)
        sp.add_argument("--on", default=datetime.date.today().isoformat())
        if decision:
            sp.add_argument("--decision", required=True)
        return sp

    sub.add_parser("validate")
    gate = sub.add_parser("gate")
    gate.add_argument("--root", required=True)
    gate.add_argument("--evidence", required=True)
    gate.add_argument("--head")
    for name in ("mark-ready", "approve", "convert-to-draft"):
        person(name)
    settle = person("settle", decision=True)
    settle.add_argument("--option", required=True)
    settle.add_argument("--why", required=True)
    settle.add_argument("--marks", help="JSON object of criteria marks {option_id: {criterion: yes|partly|no}}")
    person("reopen", decision=True)
    person("discard", decision=True)
    take = person("take", decision=True)
    take.add_argument("--stance", required=True)
    take.add_argument("--note", default="")
    review = sub.add_parser("record-review")
    review.add_argument("--reviewer", required=True)
    review.add_argument("--model-family", required=True)
    review.add_argument("--verdict", required=True)
    review.add_argument("--note", default="")
    review.add_argument("--on", default=datetime.date.today().isoformat())
    review.add_argument("--by", required=True)
    review.add_argument("--role", required=True)
    args = parser.parse_args()
    plan_dir = _plan_dir(args.dir)

    if args.command == "validate":
        try:
            data = load_plan(plan_dir)
        except PlanError as exc:
            print(json.dumps({"ok": False, "findings": [str(exc)]}, indent=2))
            return 1
        findings = validate(data)
        print(json.dumps({"ok": not findings, "findings": findings, "state": effective_state(data)}, indent=2))
        return 0 if not findings else 1

    if args.command == "gate":
        try:
            data = load_plan(plan_dir)
        except PlanError as exc:
            data, load_error = None, str(exc)
        else:
            load_error = ""
        ev = pathlib.Path(args.evidence).resolve()
        root = pathlib.Path(args.root).resolve()
        requirements = json.loads((ev / "requirements.json").read_text()) if (ev / "requirements.json").exists() else []
        passing = []
        for name in ("proof.json", "model_check.json", "trace_replay.json"):
            p = ev / name
            if p.exists():
                d = json.loads(p.read_text())
                if d.get("exit_code", 1) == 0:
                    passing.append(d)
        findings = [load_error] if load_error else validate(data)
        res = plan_gate(data, findings, requirements, passing, root, args.head or _git_head(root))
        res["ok"] = not res["failures"]
        print(json.dumps(res, indent=2))
        return 0 if res["ok"] else 1

    try:
        data = load_plan(plan_dir)
    except PlanError as exc:
        print(json.dumps({"ok": False, "refusals": [str(exc)]}, indent=2))
        return 1
    event_args = {k: v for k, v in vars(args).items() if k not in ("dir", "command")}
    event_args["event"] = args.command
    if getattr(args, "marks", None):
        try:
            event_args["marks"] = json.loads(args.marks)
        except json.JSONDecodeError as exc:
            print(json.dumps({"ok": False, "refusals": [f"marks is not JSON: {exc}"]}, indent=2))
            return 1
    refusals = apply_event(data, event_args)
    if refusals:
        print(json.dumps({"ok": False, "refusals": refusals}, indent=2))
        return 1
    save_plan(plan_dir, data)
    print(json.dumps({"ok": True, "event": args.command, "state": effective_state(data)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
