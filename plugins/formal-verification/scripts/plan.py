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

import plan_shape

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
    for row, d in zip(decisions, plan.get("decisions") or []):
        if d.get("binding"):          # optional keys enter the hash only when used, so older plans keep their hash
            row["binding"] = d["binding"]
    hashed = {
        "intent": plan.get("intent"),
        "requirements": plan.get("requirements"),
        "flow": plan.get("flow"),
        "out_of_scope": plan.get("out_of_scope"),
        "trusted_inputs": plan.get("trusted_inputs"),
        "decisions": decisions,
    }
    for key in ("scope", "diagrams", "profile", "request"):
        if plan.get(key):
            hashed[key] = plan[key]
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
    shape = plan_shape.problems(plan)
    if shape:                          # nothing below can read a badly shaped plan, so report only this
        return shape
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
        files = r.get("files")
        needs_files = r.get("disposition") in ("prove", "test")
        if not isinstance(files, list) or (needs_files and not files):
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

        for binding in bindings(d):
            findings += [f"{did}: {f}" for f in _binding_findings(plan, did, binding, options)]
        if d.get("recommended") and d["recommended"] not in opt_ids:
            findings.append(f"{did}: recommended option '{d['recommended']}' is not one of its options")

    findings += _diagram_findings(plan)
    import plan_steps
    findings += plan_steps.findings(plan)
    import plan_inputs
    findings += plan_inputs.findings(plan)
    import plan_build
    findings += plan_build.findings(plan)
    approvals = plan.get("approvals")
    if not isinstance(approvals, list):
        findings.append("plan: approvals must be a list")
    else:
        for ev in approvals:
            if isinstance(ev, dict) and str(ev.get("role") or "").strip().lower() == AGENT_ROLE:
                findings.append(f"plan: approval event '{ev.get('event')}' recorded by an agent role")
    return findings


def bindings(decision: dict) -> list:
    """binding is one {file, symbol, args, result} or a list of them, one per language."""
    b = decision.get("binding")
    return b if isinstance(b, list) else [b] if b else []


def _binding_findings(plan: dict, did: str, binding: dict, options: list) -> list[str]:
    """A binding says how a decision's worked examples call the code. It may only name an entrypoint
    of a requirement that cites the decision, so examples cannot be pointed at some other function."""
    if not isinstance(binding, dict) or not isinstance(binding.get("args"), list):
        return ["binding needs file, symbol and an args list"]
    entries = {((r.get("entrypoint") or {}).get("file"), (r.get("entrypoint") or {}).get("symbol"))
               for r in plan.get("requirements") or [] if isinstance(r, dict) and did in (r.get("decisions") or [])}
    out = []
    if (binding.get("file"), binding.get("symbol")) not in entries:
        out.append(f"binding {binding.get('file')}::{binding.get('symbol')} is not the entrypoint of a requirement citing it")
    for o in options:
        for ex in (o.get("examples") or []) if isinstance(o, dict) else []:
            if not isinstance(ex, dict):
                continue
            given, got = (ex.get(k) if isinstance(ex.get(k), dict) else {} for k in ("input", "output"))
            missing = [a for a in binding.get("args") or [] if a not in given]
            if missing:
                out.append(f"option {o.get('id')} example lacks bound input {', '.join(missing)}")
            key = binding.get("result")
            if key and (ex.get("outcome") or "accepts") == "accepts" and key not in got:
                out.append(f"option {o.get('id')} example lacks bound output {key}")
    return out


DIAGRAM_KINDS = ("flow", "state", "sequence", "data", "deployment")


def _diagram_findings(plan: dict) -> list[str]:
    out, seen = [], set()
    for g in plan.get("diagrams") or []:
        gid = str(g.get("id") or "?") if isinstance(g, dict) else "?"
        if not isinstance(g, dict) or g.get("kind") not in DIAGRAM_KINDS:
            out.append(f"diagram {gid}: kind must be one of {', '.join(DIAGRAM_KINDS)}")
            continue
        if gid in seen:
            out.append(f"diagram {gid}: duplicate id")
        seen.add(gid)
        ids = {n.get("id") for n in g.get("nodes") or [] if isinstance(n, dict)}
        for e in g.get("edges") or []:
            for end in ("from", "to"):
                if e.get(end) not in ids:
                    out.append(f"diagram {gid}: edge {end} '{e.get(end)}' is not a node")
    return out


def _own(holder: dict, key: str, empty: type = list):
    """The list or object under this key, made when it is missing or null."""
    if holder.get(key) is None:
        holder[key] = empty()
    return holder[key]


def anchors(plan: dict) -> set[str]:
    out = {"plan"}
    out |= {f"requirement:{r.get('id')}" for r in plan.get("requirements") or [] if isinstance(r, dict)}
    out |= {f"decision:{i}" for i in plan_ids(plan)}
    out |= {f"trust:{t['id']}" for t in trust_items(plan)}
    out |= {f"diagram:{g.get('id')}" for g in plan.get("diagrams") or [] if isinstance(g, dict)}
    return out | ({"diagram:flow"} if (plan.get("flow") or {}).get("nodes") else set())


def open_objections(plan: dict) -> list[tuple[str, str]]:
    """(decision, person) for each objection not answered by that person's later support or a later settlement."""
    out = []
    for d in plan.get("decisions") or []:
        if not isinstance(d, dict) or d.get("status") == "discarded":
            continue
        standing: dict[str, bool] = {}
        for h in d.get("history") or []:
            if h.get("event") == "take":
                standing[str(h.get("by"))] = h.get("stance") == "objects"
            elif h.get("event") == "settled":
                standing = {}
        recorded = {str(h.get("by")) for h in d.get("history") or [] if h.get("event") == "take"}
        for t in d.get("takes") or []:      # a take written without a history event still counts
            if str(t.get("by")) not in recorded:
                standing[str(t.get("by"))] = t.get("stance") == "objects"
        out += [(str(d.get("id")), who) for who, objects in sorted(standing.items()) if objects]
    return out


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




# --- renderers -------------------------------------------------------------

def _md_text(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=False).replace("\n", " ").replace("|", "\\|")


def _fmt(value) -> str:
    if isinstance(value, dict):
        return ", ".join(f"{k}={_fmt(v)}" for k, v in sorted(value.items()))
    if isinstance(value, list):
        return "[" + ", ".join(_fmt(v) for v in value) + "]"
    return str(value)


def _limits_text(inputs) -> str:
    import plan_inputs
    return _md_text(plan_inputs.describe(inputs))


def _examples_table(option: dict) -> str:
    rows = [[_fmt(e.get("input")), _fmt(e.get("output")), str(e.get("outcome") or "accepts")]
            for e in option.get("examples") or [] if isinstance(e, dict)]
    return "\n".join(["| Input | Output | Outcome |", "| --- | --- | --- |"] +
                     ["| " + " | ".join(c.replace("|", "\\|") for c in r) + " |" for r in rows])


def render_markdown(plan: dict) -> str:
    """INTENT_ARTIFACT.md: intent, decision cards with worked examples, spec landscape, approvals."""
    name = str(plan.get("name") or "plan")
    lines = [f"# {name} Intent Artifact", "",
             f"Generated from `PLAN.json` by `plan.py`. Do not edit by hand; edit the plan and run `plan.py render`.", "",
             "## Intent", "", str(plan.get("intent") or "").strip(), "", "## Decision cards", ""]
    for d in plan.get("decisions") or []:
        lines += [f"### {d.get('id')} — {_md_text(d.get('question'))}", "",
                  f"- **Status:** {d.get('status')}",
                  f"- **Why it matters:** {_md_text(d.get('why_it_matters'))}"]
        opts = d.get("options") or []
        for o in opts:
            lines += [f"- **Option {o.get('id')}: {_md_text(o.get('label'))}** — {_md_text(o.get('tradeoff'))}",
                      "", "  " + _examples_table(o).replace("\n", "\n  "), ""]
        settled = d.get("settled")
        if isinstance(settled, dict) and settled:
            label = next((o.get("label") for o in opts if o.get("id") == settled.get("option")), settled.get("option"))
            lines += [f"- **Decision:** {_md_text(label)}, settled by **{_md_text(settled.get('by'))}** "
                      f"(role {_md_text(settled.get('role'))}) on {_md_text(settled.get('on'))}."]
            lines += [f"- **Why:** {_md_text(settled.get('why'))}"]
        lines += [""]
        takes = d.get("takes") or []
        if takes:
            lines += ["| Take | Stance | Note |", "| --- | --- | --- |"]
            lines += [f"| {_md_text(t.get('by'))} | {t.get('stance')} | {_md_text(t.get('note'))} |" for t in takes]
            lines += [""]
        lines += ["History: " + "; ".join(
            f"{h.get('event')} by {h.get('by')} on {h.get('on')}" for h in d.get("history") or []) + "", ""]
    lines += ["## Spec landscape", "",
              "| Requirement | Disposition | Critical | Entrypoint | Decisions | Evidence |",
              "| --- | --- | --- | --- | --- | --- |"]
    for r in plan.get("requirements") or []:
        entry = (r.get("entrypoint") or {}).get("symbol") or (r.get("entrypoint") or {}).get("file") or "—"
        lines.append(f"| {r.get('id')} | **{str(r.get('disposition') or '').capitalize()}** | "
                     f"{'yes' if r.get('critical') else 'no'} | {_md_text(entry)} | "
                     f"{', '.join(r.get('decisions') or []) or '—'} | {_md_text(r.get('evidence'))} |")
    limits = [f"- {r.get('id')}: {_limits_text(r['inputs'])}" for r in plan.get("requirements") or [] if "inputs" in r]
    if limits:
        lines += ["", "Input limits:", ""] + limits
    lines += ["", "## Assumed, not yet approved", ""]
    open_ids = [d.get("id") for d in plan.get("decisions") or [] if d.get("status") in ("open", "reopened")]
    lines += [f"- **{i}**: {_md_text(next(d.get('question') for d in plan.get('decisions') or [] if d.get('id') == i))}"
              for i in open_ids] or ["None."]
    lines += ["", "## Out of scope", ""] + ([f"- {_md_text(x)}" for x in plan.get("out_of_scope") or []] or ["- None."])
    lines += ["", "## Trusted inputs", ""] + ([f"- {_md_text(t['text'])} ({_md_text(trust_mark(t))})" for t in trust_items(plan)] or ["- None."])
    lines += ["", "## Approval", ""]
    approvals = plan.get("approvals") or []
    if approvals:
        lines += [f"- {_md_text(a.get('event'))} by **{_md_text(a.get('by'))}** (role {_md_text(a.get('role'))}) "
                  f"on {_md_text(a.get('on'))}, plan `plan_sha256` `{str(a.get('plan_sha256'))[:12]}`"
                  for a in approvals]
    else:
        lines.append("- Not approved. The plan is in draft.")
    lines += ["", f"Current state: **{effective_state(plan)}**", ""]
    return "\n".join(lines)


def render_decisions_compat(plan: dict) -> list[dict]:
    rows = []
    for d in plan.get("decisions") or []:
        settled = d.get("settled") if d.get("status") == "settled" and isinstance(d.get("settled"), dict) else None
        label = "open"
        if settled:
            label = next((o.get("label") for o in d.get("options") or [] if o.get("id") == settled.get("option")),
                          settled.get("option"))
        rows.append({"id": d.get("id"), "question": d.get("question"), "decision": label,
                     "status": "confirmed" if settled else str(d.get("status") or "open"),
                     "source": "human" if settled else "recommended",
                     "rationale": settled.get("why") if settled else ""})
    return rows


def _scenarios(plan: dict) -> list[tuple[str, str, str, str]]:
    """(tag, scenario_name, gherkin, requirement_id) for settled examples and their refuted twins."""
    out = []
    reqs = plan.get("requirements") or []
    decs = {d.get("id"): d for d in plan.get("decisions") or [] if isinstance(d, dict)}
    for r in reqs:
        rid = str(r.get("id"))
        n = 0
        for did in r.get("decisions") or []:
            d = decs.get(did)
            if not d or d.get("status") != "settled":
                continue
            chosen = (d.get("settled") or {}).get("option")
            for o in d.get("options") or []:
                for ex in o.get("examples") or []:
                    if not isinstance(ex, dict):
                        continue
                    n += 1
                    kind = "spot" if o.get("id") == chosen else "refuted"
                    then = "do not expect " if kind == "refuted" else ""
                    gherkin = (f"Given {_fmt(ex.get('input'))}\nWhen {(r.get('entrypoint') or {}).get('symbol') or rid} runs\n"
                               f"Then {then}{_fmt(ex.get('output'))}")
                    out.append((f"@test @{kind}_{rid}_{n}", f"{kind} {rid} {n} ({o.get('id')})", gherkin, rid))
    return out


def export_pdd(plan: dict) -> str:
    """A plan in the shape of a PDD Kit operation plan (plans/<key>.md)."""
    name = str(plan.get("name") or "plan")
    state = effective_state(plan)
    lines = [f"Status: {'ready to prove' if state != 'draft' else 'draft'}", "",
             f"# {name.capitalize()} Specification", "",
             "| Author(s) | Tags |", "| --- | --- |",
             f"| {_md_text(plan.get('author') or (plan.get('approvals') or [{}])[-1].get('by') or 'unknown')} | "
             "verification, plan, generated |", ""]
    reqs = plan.get("requirements") or []
    lines += ["# Summary", "", f"- {_md_text(plan.get('intent'))}", "- Entrypoints: " +
              ", ".join(f"`{r.get('id')}`" for r in reqs), "",
              "## Scope", "", "State scope, preconditions, postconditions, observable effects and security boundaries here.", "",
              "## Decisions", ""]
    for d in plan.get("decisions") or []:
        lines += [f"### {d.get('id')} — {_md_text(d.get('question'))}", ""]
        for o in d.get("options") or []:
            lines.append(f"- Option {o.get('id')}: {_md_text(o.get('label'))}")
        settled = d.get("settled")
        if d.get("status") == "settled" and isinstance(settled, dict):
            lines += [f"**Answer:** {_md_text(settled.get('option'))} — {_md_text(settled.get('why'))} "
                      f"(settled by {_md_text(settled.get('by'))} on {_md_text(settled.get('on'))})", ""]
        else:
            lines += ["Still open. Until someone answers, the plan assumes the recommended option.", ""]
    lines += ["# Entrypoints", ""]
    for i, r in enumerate(reqs, 1):
        entry = r.get("entrypoint") or {}
        lines += [f"## {i}. {_md_text(r.get('statement'))}", "",
                  f"- **Description:** {_md_text(r.get('statement'))}", ""]
        if "inputs" in r:
            lines += [f"- **Input limits:** {_limits_text(r['inputs'])}", ""]
        lines += [
                  "<details><summary>Formal spec</summary>", "", "```text",
                  f"// proposed: {entry.get('symbol')} in {entry.get('file')}" if entry else "// not written yet",
                  "```", "", "</details>", "", "### Invariants", "",
                  f"<details><summary>{_md_text(r.get('statement'))}</summary>", "",
                  f"**Disposition:** {r.get('disposition')}", ""]
        for tag, title, gherkin, rid in _scenarios(plan):
            if rid == r.get("id"):
                lines += [f"<details><summary>Scenario: {title}</summary>", "", tag, "", "```gherkin", gherkin,
                           "```", "", "</details>", ""]
        lines += ["</details>", ""]
    lines += ["# Glossary", "", "<details><summary>Glossary</summary>", "", "Shared vocabulary for humans and agents.",
              ""]
    for d in plan.get("decisions") or []:
        lines.append(f"- **{d.get('id')}**:{_md_text(d.get('question'))}")
    for r in reqs:
        entry = r.get("entrypoint") or {}
        if entry.get("symbol"):
            lines.append(f"- **{entry.get('symbol')}**:{_md_text(r.get('statement'))}")
    lines += ["", "</details>", "", "## Trusted Computing Base", ""]
    trusted = [f"- {_md_text(x)} (caller-owned input; tested, not proved)" for x in plan.get("trusted_inputs") or []]
    trusted += [f"- **{r.get('id')}**:{_md_text(r.get('statement'))} (`// TRUSTED:` boundary with an empirical test)"
                for r in reqs if r.get("disposition") == "trust"]
    lines += trusted or ["- None named in this plan."]
    lines += ["", "## Flagged ambiguities", ""]
    lines += [f"- {_md_text(d.get('question'))} (open)" for d in plan.get("decisions") or [] if d.get("status") == "open"] \
        or ["- None."]
    return "\n".join(lines) + "\n"


def render_html(plan: dict, plan_dir: pathlib.Path | None = None) -> str:
    """PLAN.html: the interactive offline page (plan_html.py), with proof status when plan_dir is given."""
    import plan_html
    import plan_steps
    return plan_html.render(plan, plan_steps.load_status(plan, plan_dir) if plan_dir else None)


BUILD_KEYS = ("risk", "checks", "examples", "stateful", "ui", "existing")     # what a build plan adds to a requirement


def _diff_basis(plan: dict) -> dict:
    """The content `diff` compares: requirements and decision answers, not takes or history."""
    requirements = {}
    for r in plan.get("requirements") or []:
        if isinstance(r, dict):
            row = {"statement": r.get("statement"), "disposition": r.get("disposition"),
                   "critical": bool(r.get("critical")), "files": r.get("files")}
            for key in ("inputs", *BUILD_KEYS):    # only when used, so older snapshots still compare equal
                if key in r:
                    row[key] = r[key]
            requirements[str(r.get("id"))] = row
    return {
        **{key: plan[key] for key in ("profile", "request") if key in plan},
        "requirements": requirements,
        "decisions": {str(d.get("id")): {"status": d.get("status"),
                                         "option": (d.get("settled") or {}).get("option")}
                      for d in plan.get("decisions") or [] if isinstance(d, dict)},
    }


def diff_since(plan: dict, event: str = "approved") -> str:
    """Markdown digest of binding changes since the latest `event` approval."""
    events = [a for a in plan.get("approvals") or [] if isinstance(a, dict) and a.get("event") == event]
    now = _diff_basis(plan)
    if not events or events[-1].get("snapshot") is None:
        lines = ["No approval with a snapshot yet; every requirement and decision is listed.", ""]
        before = {"requirements": {}, "decisions": {}}
    else:
        before = events[-1]["snapshot"]
        lines = []
    changes = []
    for rid, cur in now["requirements"].items():
        old = (before.get("requirements") or {}).get(rid)
        if old is None:
            limits = f"; input limits: {_limits_text(cur['inputs'])}" if "inputs" in cur else ""
            changes.append(f"- requirement {rid} added: {cur.get('statement')}{limits}")
        elif old != cur:
            limits = ""
            if old.get("inputs") != cur.get("inputs"):
                limits = (f"; input limits now {_limits_text(cur['inputs'])}" if "inputs" in cur
                          else "; input limits removed")
            named = [key for key in BUILD_KEYS if old.get(key) != cur.get(key)]
            also = f"; {', '.join(named)} changed" if named else ""
            changes.append(f"- requirement {rid} changed ({cur.get('disposition')}){also}{limits}")
    for rid in (before.get("requirements") or {}):
        if rid not in now["requirements"]:
            changes.append(f"- requirement {rid} removed")
    for did, cur in now["decisions"].items():
        old = (before.get("decisions") or {}).get(did)
        if old is None:
            changes.append(f"- decision {did} added ({cur.get('status')})")
        elif old != cur:
            changes.append(f"- decision {did} now {cur.get('status')}"
                           + (f", option {cur['option']}" if cur.get("option") else ""))
    for did in (before.get("decisions") or {}):
        if did not in now["decisions"]:
            changes.append(f"- decision {did} removed")
    changes += [f"- {key} changed" for key in ("profile", "request") if before.get(key) != now.get(key)]
    if events and not changes and events[-1].get("plan_sha256") != plan_hash(plan):
        changes.append("- other approved content changed: intent, examples, bindings, diagrams, scope, out of scope or trusted inputs")
    header = "No changes since the last approval." if not changes else ""
    takes = [f"- take by {t.get('by')} on {d.get('id')} ({t.get('stance')}): {t.get('note')}"
             for d in plan.get("decisions") or [] for t in d.get("takes") or []
             if (t.get("on") or "") >= str((events[-1] if events else {}).get("on") or "")]
    return "\n".join([f"## Changes since the last {event}", ""] + ([header] if header else changes)
                      + (["", "Takes since then:"] + takes if takes else []) + [""])

# --- person-only events ----------------------------------------------------

PERSON_ONLY = ("settle", "reopen", "discard", "mark-ready", "approve", "convert-to-draft", "resolve-comment",
               "sign-trust")
HISTORY_NAMES = {"reopen": "reopened", "discard": "discarded", "settle": "settled", "take": "take"}
TAKES = ("supports", "objects")
REVIEW_VERDICTS = ("approve", "findings")
TRUST_STANCES = ("accepts", "rejects")


def trust_items(plan: dict) -> list[dict]:
    """One entry per trusted input, with who accepts or rejects it as it is worded now.

    The id is the text before the first colon ("js-number: ..."), or T1, T2 by position. A sign-off keeps the
    wording it was given for, so editing the assumption drops it. Each person's latest answer stands."""
    out, used = [], set()
    for i, raw in enumerate(plan.get("trusted_inputs") or [], 1):
        text = str(raw)
        head = text.split(":", 1)[0].strip()
        tid = head if ":" in text and head and not any(c.isspace() for c in head) and head not in used else f"T{i}"
        used.add(tid)
        latest = {str(s.get("by")): s for s in plan.get("trust_signoffs") or []
                  if isinstance(s, dict) and s.get("trust") == tid and s.get("text") == text}
        out.append({"id": tid, "text": text, "signoffs": list(latest.values()),
                    "accepted_by": sorted(w for w, s in latest.items() if s.get("stance") == "accepts"),
                    "rejected_by": sorted(w for w, s in latest.items() if s.get("stance") != "accepts")})
    return out


def trust_mark(item: dict) -> str:
    if item["rejected_by"]:
        return "rejected by " + ", ".join(item["rejected_by"])
    return "accepted by " + ", ".join(item["accepted_by"]) if item["accepted_by"] else "not signed off"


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
        target = _own(plan, "approval_history") if d is None else _own(d, "history")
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
            _own(d, "takes").append({"by": args["by"], "role": args.get("role"), "on": args.get("on"),
                                              "stance": stance, "note": str(args.get("note") or "")})
            history(d, {"stance": stance})
        refusals = _refusals(plan)
        if refusals:
            return refusals
        return []

    if event == "comment":
        text = str(args.get("text") or "").strip()
        anchor = str(args.get("anchor") or "")
        if not text:
            return ["comment text is required"]
        if anchor not in anchors(plan):
            return [f"comment anchor '{anchor}' does not exist in the plan"]
        comments = _own(plan, "comments")
        comments.append({"id": f"C{len(comments) + 1}", "anchor": anchor, "text": text, "by": args["by"],
                         "role": args.get("role"), "on": args.get("on"), "resolved": None})
        return []

    if event == "resolve-comment":
        c = next((c for c in plan.get("comments") or [] if c.get("id") == args.get("comment")), None)
        if c is None:
            return [f"comment {args.get('comment')} not found"]
        c["resolved"] = {"by": args["by"], "role": args.get("role"), "on": args.get("on")}
        return []

    if event == "sign-trust":
        item = next((t for t in trust_items(plan) if t["id"] == args.get("trust")), None)
        if item is None:
            return [f"trusted input {args.get('trust')} not found"]
        if args.get("stance") not in TRUST_STANCES:
            return [f"stance must be one of {', '.join(TRUST_STANCES)}"]
        note = str(args.get("note") or "").strip()
        if args["stance"] == "rejects" and not note:
            return [f"trusted input {item['id']}: say why you reject it"]
        _own(plan, "trust_signoffs").append(
            {"trust": item["id"], "text": item["text"], "stance": args["stance"], "note": note, "by": args["by"],
             "role": args.get("role"), "on": args.get("on")})
        return []

    if event == "record-review":
        verdict = str(args.get("verdict") or "")
        if verdict not in REVIEW_VERDICTS:
            return [f"verdict must be one of {', '.join(REVIEW_VERDICTS)}"]
        if not str(args.get("reviewer") or "").strip() or not str(args.get("model_family") or "").strip():
            return ["reviewer and model_family are required"]
        _own(_own(plan, "readiness", dict), "reviews").append(
            {"reviewer": args["reviewer"], "model_family": args["model_family"], "verdict": verdict,
             "on": args.get("on"), "note": str(args.get("note") or ""), "plan_sha256": plan_hash(plan)})
        return []

    if event == "mark-ready":
        refusals = _refusals(plan)
        if refusals:
            return refusals
        _own(plan, "approvals").append(
            {"event": "ready", "by": args["by"], "role": args.get("role"), "on": args.get("on"),
             "plan_sha256": plan_hash(plan)})
        return []

    if event == "approve":
        refusals = _refusals(plan)
        if refusals:
            return refusals
        if effective_state(plan) != "ready":
            return [f"plan is {effective_state(plan)}; mark it ready before approving it"]
        _own(plan, "approvals").append(
            {"event": "approved", "by": args["by"], "role": args.get("role"), "on": args.get("on"),
             "plan_sha256": plan_hash(plan), "source_commit": plan.get("source_commit"),
             "snapshot": _diff_basis(plan)})
        return []

    if event == "convert-to-draft":
        if effective_state(plan) != "approved":
            return [f"plan is {effective_state(plan)}; only an approved plan can be converted to draft"]
        _own(plan, "approvals").append(
            {"event": "draft", "by": args["by"], "role": args.get("role"), "on": args.get("on"),
             "plan_sha256": plan_hash(plan)})
        return []

    return [f"unknown event {event}"]


RESPONSE_EVENTS = ("reopen", "settle", "take", "comment", "resolve-comment", "sign-trust", "mark-ready", "approve")


def _answer_id(answers: dict, row) -> str | None:
    """The row's own id, or for a page exported before answers had one, an id made from who answered what and when."""
    if not isinstance(row, dict):
        return None
    if "id" in row:
        return row["id"] if isinstance(row["id"], str) and row["id"] else None
    said = [answers.get("by"), answers.get("role"), answers.get("plan_sha256"), row]
    return "old-" + hashlib.sha256(_canonical(said).encode("utf-8", "backslashreplace")).hexdigest()[:24]


def apply_responses(plan: dict, answers: dict, on: str) -> tuple[dict, list[str]]:
    """Apply a PLAN.html export in one step: every answer is accepted, or none is."""
    import copy
    if not isinstance(answers, dict) or answers.get("schema") != "plan-responses/v1":
        return plan, ["not a plan-responses/v1 file"]
    rows = answers.get("responses")
    if not isinstance(rows, list) or not rows:
        return plan, ["no responses in the file"]
    done = plan.get("applied_responses") or []
    ids = [_answer_id(answers, row) for row in rows]
    if all(i is not None and i in done for i in ids):     # said first: applying may have changed the hash
        return plan, ["these answers were already applied; reopen PLAN.html to answer anything new"]
    if answers.get("plan_sha256") != plan_hash(plan):
        return plan, ["the plan changed after this page was opened; reopen PLAN.html and answer again"]
    draft = copy.deepcopy(plan)
    applied = set(plan.get("applied_responses") or [])         # outside the hash, so it never undoes an approval
    for i, row in enumerate(rows, 1):
        rid = ids[i - 1]
        if isinstance(row, dict) and rid is None:
            return plan, [f"response {i}: id must be text; export the answers again from PLAN.html"]
        if rid in applied:
            continue
        if not isinstance(row, dict) or row.get("event") not in RESPONSE_EVENTS:
            return plan, [f"response {i}: event must be one of {', '.join(RESPONSE_EVENTS)}"]
        refused = apply_event(draft, {**row, "by": answers.get("by"), "role": answers.get("role"), "on": on})
        if refused:
            return plan, [f"response {i} ({row['event']}): {r}" for r in refused]
        applied.add(rid)
        _own(draft, "applied_responses").append(rid)
    return draft, []


# --- state -----------------------------------------------------------------

def effective_state(plan: dict) -> str:
    """draft / ready / approved, from approvals and the current plan hash."""
    events = plan.get("approvals") or []
    if not events:
        return "draft"
    latest = events[-1]
    if not isinstance(latest, dict) or latest.get("plan_sha256") != plan_hash(plan):
        return "draft"
    if "source_commit" in latest and latest["source_commit"] != plan.get("source_commit"):
        return "draft"                # moving the baseline needs a new approval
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


CODE_SUFFIXES = {".py", ".ts", ".tsx", ".mts", ".cts", ".js", ".mjs", ".cjs", ".jsx", ".rs", ".go", ".java", ".kt", ".c", ".h", ".cc", ".cpp",
                 ".cs", ".rb", ".php", ".swift", ".scala", ".sql", ".tla", ".dfy", ".lean"}
STRENGTH = {"not_applicable": 0, "trusted": 1, "tested": 2, "proven": 3}
PLANNED = {"not_applicable": "not_applicable", "trust": "trusted", "test": "tested", "prove": "proven"}


def _git(root: pathlib.Path, *args: str) -> tuple[int, str]:
    import subprocess
    try:
        proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return 128, str(exc)
    return proc.returncode, proc.stdout if proc.returncode == 0 else proc.stderr


def changed_files(root: pathlib.Path, base: str) -> tuple[list[str], str]:
    """Files under root that differ from base, including uncommitted and untracked ones, relative to root."""
    code, out = _git(root, "diff", "--name-only", "--relative", "-z", base, "--", ".")
    if code != 0:
        return [], f"plan: source_commit {base[:12]} could not be compared: {out.strip()[:200]}"
    _, extra = _git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", ".")
    return sorted({p for p in (out + "\0" + extra).split("\0") if p}), ""


def _listed(plan: dict) -> set[str]:
    return {f for r in plan.get("requirements") or [] if isinstance(r, dict) for f in (r.get("files") or [])}


def unplanned_changes(plan: dict, root: pathlib.Path, base: str) -> tuple[list[str], str]:
    """Changed code files in scope that no requirement lists. scope is a list of globs; the default is
    every directory that holds a listed file. A file listed by another approved plan is planned."""
    import fnmatch
    changed, error = changed_files(root, base)
    if error:
        return [], error
    listed = _listed(plan)
    for other in sorted((root / "verification").glob("**/PLAN.json")):
        try:
            data = load_plan(other.parent)
        except PlanError:
            continue
        if effective_state(data) == "approved":
            listed |= _listed(data)
    scope = plan.get("scope") or sorted({(pathlib.PurePosixPath(f).parent / "*").as_posix() for f in _listed(plan)})
    return [f for f in changed if pathlib.PurePosixPath(f).suffix in CODE_SUFFIXES and f not in listed
            and any(fnmatch.fnmatch(f, g) for g in scope)], ""


def load_approvers(root: pathlib.Path, base: str | None) -> list[dict] | None:
    """verification/approvers.json. With a base ref it is read from there, so a change cannot add its own approver."""
    rel = "verification/approvers.json"
    if base:
        code, prefix = _git(root, "rev-parse", "--show-prefix")
        code, text = _git(root, "show", f"{base}:{prefix.strip() if code == 0 else ''}{rel}")
        if code != 0:
            return None
    else:
        path = root / rel
        if not path.exists():
            return None
        text = path.read_text()
    try:
        people = json.loads(text).get("people")
    except (json.JSONDecodeError, AttributeError):
        return []
    return [p for p in people if isinstance(p, dict) and p.get("name")] if isinstance(people, list) else []


def review_identity(approver: str, people: list[dict], reviews: list[dict], head: str, author: str,
                    root: pathlib.Path, plan_rel: str) -> str:
    """'' when the approver's own GitHub account approved this exact plan on the pull request, else why not."""
    login = next((str(p.get("github") or "") for p in people if p.get("name") == approver), "")
    if not login:
        return f"{approver} has no github login in approvers.json"
    if login.lower() == author.lower():
        return f"{login} opened the pull request and cannot also attest it"
    latest = None
    for r in reviews:
        user = r.get("user") or {}
        if str(user.get("login") or "").lower() == login.lower() and user.get("type") == "User" \
                and r.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest = r
    if not latest or latest["state"] != "APPROVED":
        return f"no approving pull request review by {login}"
    commit = str(latest.get("commit_id") or "")
    if commit != head and _git(root, "diff", "--quiet", commit, head, "--", plan_rel)[0] != 0:
        return f"{login} approved {commit[:12]}, but the plan changed after that"
    return ""


def plan_gate(plan: dict | None, findings: list[str], requirements: list[dict],
              passing_formal: list[dict], root: pathlib.Path, head: str | None,
              base: str | None = None, pr: dict | None = None, require_identity: bool = False,
              plan_rel: str = "") -> dict:
    """Plan gate result for proof_pack.py: failures (NOT PROVEN), partial (PARTLY PROVEN), summary."""
    failures: list[str] = []
    partial: list[str] = []
    summary: dict = {
        "state": None, "approver": None, "approved_on": None, "open_decisions": [],
        "review_families": [], "requirements": 0, "traced": 0, "identity": "unattested",
        "objections": [], "open_comments": [], "trust": [], "review": "none",
    }
    if plan is None:
        failures.append("plan: PLAN.json missing")
        return {"failures": failures, "partial": partial, "summary": summary}
    failures.extend(f"plan: {f}" for f in findings)
    if plan_shape.problems(plan):              # the findings say what; nothing below can read it
        return {"failures": failures, "partial": partial, "summary": summary}

    state = effective_state(plan)
    summary["state"] = state
    approved = [e for e in plan.get("approvals") or [] if isinstance(e, dict) and e.get("event") == "approved"]
    if approved:
        summary["approver"] = approved[-1].get("by")
        summary["approved_on"] = approved[-1].get("on")
    if state != "approved":
        failures.append(f"plan: state is {state}; evidence needs an approved plan")

    # Who: names must be on a list the change itself cannot edit; a pull request review attests the person.
    people = load_approvers(root, base)
    if people is None:
        partial.append("plan: verification/approvers.json missing" + (f" at {base}" if base else "")
                       + "; approver names are unchecked text")
    else:
        names = {p["name"] for p in people}
        signers = {str(summary["approver"])} if approved else set()
        signers |= {str(d["settled"].get("by")) for d in plan.get("decisions") or []
                    if isinstance(d, dict) and d.get("status") == "settled" and isinstance(d.get("settled"), dict)}
        signers |= {w for t in trust_items(plan) for w in t["accepted_by"]}
        for who in sorted(signers - names):
            failures.append(f"plan: '{who}' settled, approved or signed off but is not in verification/approvers.json")
    if pr is not None and approved:
        why_not = review_identity(str(summary["approver"]), people or [], pr["reviews"], pr["head"], pr["author"],
                                  root, plan_rel)
        summary["identity"] = "unattested" if why_not else "github_review"
        if why_not:
            (failures if require_identity else partial).append(f"plan: approval not attested: {why_not}")
    elif require_identity:
        failures.append("plan: approval identity is required but no pull request reviews were supplied")
    attested = summary["identity"] == "github_review"
    if approved and not attested:
        import approve                               # it imports this file, so not at the top
        if not approve.is_typed(plan):
            partial.append("plan: the approval was not typed by a person on this computer, and no GitHub review attests it; "
                           "type /formal-verification:formalize-approve <name> <code>, with the code shown on the brief")

    tracked = set()
    proved: dict[tuple, dict] = {}
    for f in passing_formal:
        tracked.update((f.get("source_hashes") or {}).keys())
        for fn in f.get("functions") or []:
            proved[(fn.get("file"), fn.get("name"))] = fn
    tracked = sorted(t for t in tracked if not t.endswith("PLAN.json"))
    plan_reqs = [r for r in plan.get("requirements") or [] if isinstance(r, dict)]
    plan_ids_req = {str(r.get("id")): r for r in plan_reqs}
    evidence = {str(r.get("id")): r for r in requirements if isinstance(r, dict)}
    summary["requirements"] = len(plan_reqs)

    for rid in sorted(set(evidence) - set(plan_ids_req)):
        failures.append(f"plan: evidence requirement {rid} is not in the plan (unplanned requirement)")
    for rid, r in sorted(plan_ids_req.items()):
        planned = PLANNED.get(r.get("disposition"), "proven")
        if planned == "not_applicable":
            continue
        got = evidence.get(rid)
        if got is None:
            failures.append(f"plan: requirement {rid} has no evidence requirement")
        else:
            summary["traced"] += 1
            status = str(got.get("status") or "").strip().lower().replace(" ", "_").replace("-", "_")
            if status == "not_applicable":
                failures.append(f"plan: requirement {rid} is planned as {r.get('disposition')} but evidence says not applicable")
            elif STRENGTH.get(status, 0) < STRENGTH[planned]:
                partial.append(f"plan: requirement {rid} is planned as {r.get('disposition')} but only {status}")
            if " ".join(str(got.get("statement") or "").split()) != " ".join(str(r.get("statement") or "").split()):
                failures.append(f"plan: requirement {rid} evidence describes a different statement than the approved plan")
            if bool(got.get("critical")) != bool(r.get("critical")):
                failures.append(f"plan: requirement {rid} critical flag differs from the approved plan")
        entry = r.get("entrypoint") or {}
        rel, symbol = entry.get("file"), entry.get("symbol")
        if rel and r.get("disposition") == "prove":
            if rel not in tracked:
                failures.append(
                    f"plan: requirement {rid} entrypoint file {rel} is not in the passing formal evidence "
                    "(the entrypoint was not proved as itself)")
            elif pathlib.PurePosixPath(rel).suffix in (".py", ".ts", ".tsx"):
                fn = proved.get((rel, symbol))
                if fn is None or fn.get("status") not in ("proved", "confirmed"):
                    failures.append(f"plan: requirement {rid} entrypoint {rel}::{symbol} has no proved contract in the evidence")
                elif fn["status"] == "confirmed":
                    partial.append(f"plan: requirement {rid} was confirmed by symbolic execution, not by a deductive proof")
        for did in r.get("decisions") or []:
            d = next((x for x in plan.get("decisions") or [] if isinstance(x, dict) and x.get("id") == did), None)
            if d and d.get("status") in ("open", "reopened"):
                msg = f"plan: requirement {rid} depends on open decision {did} (assumed, not approved)"
                if msg not in partial:
                    partial.append(msg)
                if did not in summary["open_decisions"]:
                    summary["open_decisions"].append(did)
    listed = _listed(plan)
    for rel in tracked:
        if rel not in listed:
            failures.append(f"plan: {rel} changed but is listed by no requirement (unplanned change)")

    acknowledged = " ".join(str(x) for x in plan.get("trusted_inputs") or [])
    for key in sorted({a.get("id") for f in passing_formal for a in f.get("assumptions") or []}):
        if f"{key}:" not in acknowledged:
            partial.append(f"plan: the proof assumes '{key}', which trusted_inputs does not name")

    trust = trust_items(plan)
    summary["trust"] = [{"id": t["id"], "state": trust_mark(t)} for t in trust]
    for t in trust:
        if t["rejected_by"] or not t["accepted_by"]:
            partial.append(f"plan: trusted input {t['id']} is {trust_mark(t)}")

    for did, who in open_objections(plan):
        summary["objections"].append(f"{did} by {who}")
        partial.append(f"plan: unanswered objection to {did} by {who}")
    summary["open_comments"] = [c.get("id") for c in plan.get("comments") or [] if not c.get("resolved")]
    if summary["open_comments"]:
        partial.append(f"plan: unresolved comments: {', '.join(map(str, summary['open_comments']))}")

    # Reviews count only for the plan content they saw; the latest verdict of each reviewer stands.
    latest: dict[str, dict] = {}
    for rv in (plan.get("readiness") or {}).get("reviews") or []:
        if isinstance(rv, dict) and rv.get("plan_sha256") == plan_hash(plan):
            latest[str(rv.get("reviewer"))] = rv
    for who, rv in sorted(latest.items()):
        if rv.get("verdict") != "approve":
            partial.append(f"plan: reviewer {who} has unresolved findings")
    families = sorted({str(rv.get("model_family")) for rv in latest.values()
                       if rv.get("verdict") == "approve" and rv.get("model_family")})
    summary["review_families"] = families
    # Anyone can type a review into the plan, so it is shown as a claim. A GitHub review comes from a person's own account.
    claimed = f"claimed by {', '.join(families) or 'no model family'}"
    summary["review"] = (f"GitHub review by {summary['approver']}" if attested else "none") + (f"; {claimed}, not counted" if families else "")
    if not attested:
        partial.append(f"plan: no independent review ({claimed}, which is only typed text); the approver must approve the pull request on GitHub")

    source_commit = plan.get("source_commit")
    if approved and source_commit and "source_commit" not in approved[-1]:
        partial.append("plan: approval predates source_commit binding; approve the plan again")
    if base or source_commit:
        extra, error = unplanned_changes(plan, root, base or source_commit)
        if error:
            failures.append(error)
        failures.extend(f"plan: {f} changed since {str(base or source_commit)[:12]} but no requirement lists it "
                        "(unplanned change)" for f in extra)
    else:
        partial.append("plan: no source_commit, so unplanned changes cannot be detected")

    return {"failures": failures, "partial": partial, "summary": summary}


# --- boundary cases ---------------------------------------------------------

def boundaries(plan_dir: pathlib.Path, check: bool) -> int:
    """Write boundaries.json from the input limits, or with check, compare it with what would be written."""
    import plan_inputs
    path = plan_dir / "boundaries.json"
    try:
        data = load_plan(plan_dir)
    except PlanError as exc:
        print(json.dumps({"ok": False, "refusals": [str(exc)]}, indent=2))
        return 1
    findings = validate(data)
    if findings:
        print(json.dumps({"ok": False, "refusals": findings}, indent=2))
        return 1
    content = plan_inputs.cases(data)
    expected = (json.dumps(content, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    # a plan with no inputs needs no file, but one left from earlier inputs has to be emptied
    needed = bool(content["requirements"]) or path.exists()
    if check:
        if needed and (not path.exists() or path.read_bytes() != expected):
            state = "stale" if path.exists() else "missing"
            print(json.dumps({"ok": False, "refusals": [f"boundaries.json is {state}: {path}"]}, indent=2))
            return 1
    elif needed:
        path.write_bytes(expected)
    print(json.dumps({"ok": True, "requirements": len(content["requirements"])}))
    return 0


# --- CLI (validate / gate) -------------------------------------------------

def refresh_views(plan_dir: pathlib.Path, data: dict) -> None:
    """Rewrite the generated views that exist, so none of them shows an older state than PLAN.json."""
    for name, build in (("INTENT_ARTIFACT.md", render_markdown), ("PLAN.html", lambda p: render_html(p, plan_dir)),
                        ("DECISIONS.json", lambda p: json.dumps(render_decisions_compat(p), indent=2, ensure_ascii=False) + "\n"),
                        (f"plans/{data.get('name') or 'plan'}.md", export_pdd)):
        if (plan_dir / name).exists():
            (plan_dir / name).write_text(build(data))


def _plan_dir(arg: str) -> pathlib.Path:
    return pathlib.Path(arg).resolve()


def main() -> int:
    try:
        return _main()
    except Exception as exc:                   # a plain refusal, never a traceback
        print(json.dumps({"ok": False, "refusals": [f"plan.py could not finish; check PLAN.json and try again "
                                                    f"({type(exc).__name__}: {exc})"]}, indent=2))
        return 1


def _shaped(plan_dir: pathlib.Path) -> dict:
    """The plan, for a command that reads all of it."""
    data = load_plan(plan_dir)
    wrong = plan_shape.problems(data)
    if wrong:
        raise PlanError("; ".join(wrong))
    return data


def _main() -> int:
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
    bounds = sub.add_parser("boundaries", help="write boundaries.json from the input limits")
    bounds.add_argument("--check", action="store_true", help="fail if boundaries.json is missing or stale")
    sub.add_parser("brief", help="one page to read before approving a plan")
    diff = sub.add_parser("diff")
    diff.add_argument("--since", default="approved")
    for view in ("render", "export-pdd", "html"):
        v = sub.add_parser(view)
        v.add_argument("--out")
    gate = sub.add_parser("gate")
    gate.add_argument("--root", required=True)
    gate.add_argument("--evidence", required=True)
    gate.add_argument("--head")
    gate.add_argument("--base")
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
    comment = person("comment")
    comment.add_argument("--anchor", required=True, help="plan, requirement:R1, decision:DC-1 or diagram:flow")
    comment.add_argument("--text", required=True)
    trust = person("sign-trust")
    trust.add_argument("--trust", required=True, help="the id before the colon, or T1, T2 by position")
    trust.add_argument("--stance", required=True, choices=TRUST_STANCES)
    trust.add_argument("--note", default="")
    person("resolve-comment").add_argument("--comment", required=True)
    apply = sub.add_parser("apply", help="apply answers exported from PLAN.html")
    apply.add_argument("--responses", required=True)
    apply.add_argument("--on", default=datetime.date.today().isoformat())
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
        import plan_build
        import plan_inputs
        shaped = not plan_shape.problems(data)
        print(json.dumps({"ok": not findings, "findings": findings, "warnings": plan_inputs.warnings(data) + plan_build.warnings(data) if shaped else [],
                          "state": effective_state(data) if shaped else "draft", "plan_sha256": plan_hash(data) if shaped else None}, indent=2))
        return 0 if not findings else 1

    if args.command == "boundaries":
        return boundaries(plan_dir, args.check)

    if args.command == "brief":
        import plan_build
        try:
            print(plan_build.brief(load_plan(plan_dir), plan_dir.name), end="")
        except PlanError as exc:
            print(f"Not ready. {exc}")
            return 1
        return 0

    if args.command == "diff":
        print(diff_since(_shaped(plan_dir), args.since))
        return 0

    if args.command in ("render", "export-pdd", "html"):
        try:
            data = _shaped(plan_dir)
        except PlanError as exc:
            print(json.dumps({"ok": False, "refusals": [str(exc)]}, indent=2))
            return 1
        if args.command == "render":
            (args.out and pathlib.Path(args.out) or plan_dir / "INTENT_ARTIFACT.md").write_text(render_markdown(data))
            if not args.out:
                (plan_dir / "DECISIONS.json").write_text(json.dumps(render_decisions_compat(data), indent=2, ensure_ascii=False) + "\n")
        elif args.command == "export-pdd":
            target = pathlib.Path(args.out) if args.out else plan_dir / "plans" / f"{data.get('name') or 'plan'}.md"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(export_pdd(data))
        else:
            (pathlib.Path(args.out) if args.out else plan_dir / "PLAN.html").write_text(render_html(data, plan_dir))
        print(json.dumps({"ok": True, "view": args.command, "state": effective_state(data)}))
        return 0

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
        import proof_pack                            # it imports this file, so not at the top
        formal = {p.stem: json.loads(p.read_text()) for p in [ev / "proof.json", ev / "model_check.json", ev / "trace_replay.json",
                                                              *sorted(ev.glob("proof.*.json"))] if p.exists()}
        passing = [formal[k] for k in proof_pack.passing_evidence(formal)]
        refused = [f for k, data in formal.items() for f in proof_pack.check_formal_file(k, data)]
        findings = [load_error] if load_error else validate(data)
        res = plan_gate(data, findings, requirements, passing, root, args.head or _git_head(root),
                        base=args.base)
        res["failures"] += refused                   # the same evidence rule as proof_pack.py
        res["ok"] = not res["failures"]
        print(json.dumps(res, indent=2))
        return 0 if res["ok"] else 1

    try:
        data = _shaped(plan_dir)
    except PlanError as exc:
        print(json.dumps({"ok": False, "refusals": [str(exc)]}, indent=2))
        return 1
    if args.command == "apply":
        try:
            answers = json.loads(pathlib.Path(args.responses).read_text())
        except (OSError, json.JSONDecodeError) as exc:
            print(json.dumps({"ok": False, "refusals": [f"responses unreadable: {exc}"]}, indent=2))
            return 1
        updated, refusals = apply_responses(data, answers, args.on)
        if refusals:
            print(json.dumps({"ok": False, "refusals": refusals}, indent=2))
            return 1
        save_plan(plan_dir, updated)
        (plan_dir / "PLAN.html").write_text(render_html(updated, plan_dir))
        refresh_views(plan_dir, updated)
        print(json.dumps({"ok": True, "applied": len(updated["applied_responses"]) - len(data.get("applied_responses") or []), "by": answers["by"],
                          "state": effective_state(updated)}, indent=2))
        return 0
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
    refresh_views(plan_dir, data)
    print(json.dumps({"ok": True, "event": args.command, "state": effective_state(data)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
