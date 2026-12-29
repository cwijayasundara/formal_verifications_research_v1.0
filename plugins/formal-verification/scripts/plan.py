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




# --- renderers -------------------------------------------------------------

def _md_text(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=False).replace("\n", " ").replace("|", "\\|")


def _fmt(value) -> str:
    if isinstance(value, dict):
        return ", ".join(f"{k}={_fmt(v)}" for k, v in sorted(value.items()))
    if isinstance(value, list):
        return ", ".join(_fmt(v) for v in value)
    return str(value)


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
    lines += ["", "## Assumed, not yet approved", ""]
    open_ids = [d.get("id") for d in plan.get("decisions") or [] if d.get("status") in ("open", "reopened")]
    lines += [f"- **{i}**: {_md_text(next(d.get('question') for d in plan.get('decisions') or [] if d.get('id') == i))}"
              for i in open_ids] or ["None."]
    lines += ["", "## Out of scope", ""] + ([f"- {_md_text(x)}" for x in plan.get("out_of_scope") or []] or ["- None."])
    lines += ["", "## Trusted inputs", ""] + ([f"- {_md_text(x)}" for x in plan.get("trusted_inputs") or []] or ["- None."])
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
                    gherkin = (f"Given {_fmt(ex.get('input'))}\nWhen {r.get('entrypoint', {}).get('symbol') or rid} runs\n"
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
                  f"- **Description:** {_md_text(r.get('statement'))}", "",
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


def render_html(plan: dict) -> str:
    """PLAN.html: one offline page; flow map in inline SVG; every plan string escaped."""
    esc = lambda v: html.escape(str(v if v is not None else ""), quote=True)  # noqa: E731
    name = str(plan.get("name") or "plan")
    state = effective_state(plan)
    nodes = [n for n in (plan.get("flow") or {}).get("nodes") or [] if isinstance(n, dict)]
    by_id = {n.get("id"): n for n in nodes}
    columns = {"input": 40, "step": 320, "output": 600}
    lower = {"external": 40, "trusted": 320}
    pos: dict[str, tuple[int, int]] = {}
    count = {"input": 0, "step": 0, "output": 0, "external": 0, "trusted": 0}
    for n in nodes:
        kind = n.get("kind") if n.get("kind") in columns | lower else "step"
        x = (columns | lower)[kind]
        y = 60 + 70 * count[kind] if kind in columns else 60 + 70 * max(count["input"], count["step"], count["output"]) + 110 + 70 * (count[kind])
        count[kind] += 1
        pos[n.get("id")] = (x, y)
    width = 880
    height = max([p[1] for p in pos.values()] + [60]) + 160
    dec_count: dict[str, int] = {}
    for d in plan.get("decisions") or []:
        node = (d.get("anchor") or {}).get("node")
        if node:
            dec_count[node] = dec_count.get(node, 0) + 1
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" role="img" '
             f'aria-label="Flow map for {esc(name)}">']
    dashed_y = 60 + 70 * max(count["input"], count["step"], count["output"]) + 90
    if count["external"] or count["trusted"]:
        parts.append(f'<rect x="20" y="{dashed_y - 20}" width="{width - 40}" height="200" rx="8" '
                     f'fill="none" stroke="#888" stroke-dasharray="6,4"/>')
        parts.append(f'<text x="32" y="{dashed_y - 4}" font-size="12" fill="#555">external and trusted (not proved)</text>')
    for e in (plan.get("flow") or {}).get("edges") or []:
        a, b = pos.get(e.get("from")), pos.get(e.get("to"))
        if not a or not b:
            continue
        parts.append(f'<line x1="{a[0] + 200}" y1="{a[1] + 18}" x2="{b[0]}" y2="{b[1] + 18}" stroke="#333" '
                     f'marker-end="url(#arrow)"/>')
        if e.get("label"):
            parts.append(f'<text x="{(a[0] + b[0]) // 2 + 100}" y="{min(a[1], b[1]) + 8}" font-size="11" '
                         f'fill="#333">{esc(e.get("label"))}</text>')
    parts.append('<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">'
                 '<path d="M0,0 L8,4 L0,8 z" fill="#333"/></marker></defs>')
    for n in nodes:
        x, y = pos[n.get("id")]
        kind = n.get("kind") or "step"
        fill = {"input": "#eef", "step": "#fff", "output": "#efe", "external": "#fee", "trusted": "#fed"}[kind]
        parts.append(f'<rect x="{x}" y="{y}" width="200" height="36" rx="6" fill="{fill}" stroke="#333"/>')
        parts.append(f'<text x="{x + 10}" y="{y + 23}" font-size="13">{esc(n.get("label") or n.get("id"))}</text>')
        for i, d in enumerate(d for d in plan.get("decisions") or [] if (d.get("anchor") or {}).get("node") == n.get("id")):
            bx = x + 150 - i * 36
            colour = "#b00" if d.get("status") in ("open", "reopened") else "#080"
            parts.append(f'<a href="#card-{esc(d.get("id"))}"><circle cx="{bx}" cy="{y}" r="12" fill="{colour}"/>'
                         f'<text x="{bx - 9}" y="{y + 4}" font-size="11" fill="#fff">{esc(d.get("id")).replace("DC-", "")[:2]}</text></a>')
    parts.append("</svg>")

    approved = [a for a in plan.get("approvals") or [] if a.get("event") == "approved"]
    approver = approved[-1] if approved else None
    open_ids = [d.get("id") for d in plan.get("decisions") or [] if d.get("status") in ("open", "reopened")]
    body = [
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        f"<title>Plan: {esc(name)}</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem;color:#111}"
        "h1,h2{font-weight:600}table{border-collapse:collapse}td,th{border:1px solid #bbb;padding:4px 8px;text-align:left}"
        ".state{display:inline-block;padding:2px 8px;border-radius:6px;background:#eef}"
        ".open{background:#fdd}.settled{background:#dfd}details{margin:.5rem 0}</style></head><body>",
        f"<h1>Plan: {esc(name)}</h1>",
        f'<p>State: <span class="state">{esc(state)}</span>'
        + (f"; approved by {esc(approver.get('by'))} (role {esc(approver.get('role'))}) on {esc(approver.get('on'))}"
           if approver else "; not approved") + "</p>",
        f"<p>Open decisions: {esc(', '.join(str(i) for i in open_ids) or 'none')}</p>",
        f"<p>{esc(plan.get('intent'))}</p>",
        "<h2>Flow map</h2>", *parts,
        "<h2>Decision cards</h2>",
    ]
    for d in plan.get("decisions") or []:
        did = esc(d.get("id"))
        cls = {"open": "open", "reopened": "open", "settled": "settled"}.get(d.get("status"), "")
        body.append(f'<details id="card-{did}" class="{cls}"><summary>{did} — {esc(d.get("question"))} '
                     f'[{esc(d.get("status"))}]</summary>')
        body.append(f"<p>{esc(d.get('why_it_matters'))}</p>")
        for o in d.get("options") or []:
            body.append(f"<p><strong>Option {esc(o.get('id'))}: {esc(o.get('label'))}</strong>")
            if o.get("tradeoff"):
                body.append(f" — {esc(o.get('tradeoff'))}")
            body.append("</p><table><tr><th>Input</th><th>Output</th><th>Outcome</th></tr>")
            for ex in o.get("examples") or []:
                body.append(f"<tr><td>{esc(_fmt(ex.get('input')))}</td><td>{esc(_fmt(ex.get('output')))}</td>"
                            f"<td>{esc(ex.get('outcome') or 'accepts')}</td></tr>")
            body.append("</table>")
        settled = d.get("settled")
        if isinstance(settled, dict) and d.get("status") == "settled":
            body.append(f"<p><em>Settled: option {esc(settled.get('option'))} by {esc(settled.get('by'))} "
                        f"(role {esc(settled.get('role'))}) on {esc(settled.get('on'))}. Why: {esc(settled.get('why'))}</em></p>")
        for t in d.get("takes") or []:
            body.append(f"<p>Take by {esc(t.get('by'))}: <strong>{esc(t.get('stance'))}</strong> {esc(t.get('note'))}</p>")
        body.append("<p>History: " + "; ".join(
            f"{esc(h.get('event'))} by {esc(h.get('by'))} on {esc(h.get('on'))}" for h in d.get("history") or []) + "</p>")
        body.append("</details>")
    body += ["<h2>Spec landscape</h2>", "<table><tr><th>Requirement</th><th>Statement</th><th>Disposition</th>"
              "<th>Critical</th><th>Entrypoint</th><th>Decisions</th></tr>"]
    for r in plan.get("requirements") or []:
        entry = r.get("entrypoint") or {}
        body.append(f"<tr><td>{esc(r.get('id'))}</td><td>{esc(r.get('statement'))}</td><td>{esc(r.get('disposition'))}</td>"
                    f"<td>{'yes' if r.get('critical') else 'no'}</td><td>{esc(entry.get('symbol') or '—')}</td>"
                    f"<td>{esc(', '.join(r.get('decisions') or []))}</td></tr>")
    body.append("</table>")
    body.append("<h2>Assumed, not yet approved</h2>")
    body += [f"<p><strong>{esc(i)}</strong>: {esc(next(d.get('question') for d in plan.get('decisions') or [] if d.get('id') == i))}</p>"
             for i in open_ids] or ["<p>None.</p>"]
    body.append("<h2>Approval history</h2><table><tr><th>Event</th><th>By</th><th>Role</th><th>On</th><th>Plan hash</th></tr>")
    for a in plan.get("approvals") or []:
        body.append(f"<tr><td>{esc(a.get('event'))}</td><td>{esc(a.get('by'))}</td><td>{esc(a.get('role'))}</td>"
                    f"<td>{esc(a.get('on'))}</td><td>{esc(str(a.get('plan_sha256'))[:12])}</td></tr>")
    body.append("</table>")
    body.append(f"<p>Generated by <code>plan.py</code> from <code>PLAN.json</code>. Do not edit by hand.</p></body></html>")
    return "\n".join(body)


def _diff_basis(plan: dict) -> dict:
    """The content `diff` compares: requirements and decision answers, not takes or history."""
    return {
        "requirements": {str(r.get("id")): {"statement": r.get("statement"), "disposition": r.get("disposition"),
                                            "critical": bool(r.get("critical")), "files": r.get("files")}
                         for r in plan.get("requirements") or [] if isinstance(r, dict)},
        "decisions": {str(d.get("id")): {"status": d.get("status"),
                                         "option": (d.get("settled") or {}).get("option")}
                      for d in plan.get("decisions") or [] if isinstance(d, dict)},
    }


def diff_since(plan: dict, event: str = "approved") -> str:
    """Markdown digest of binding changes since the latest `event` approval."""
    events = [a for a in plan.get("approvals") or [] if isinstance(a, dict) and a.get("event") == event]
    now = _diff_basis(plan)
    if not events or "snapshot" not in events[-1]:
        lines = ["No approval with a snapshot yet; every requirement and decision is listed.", ""]
        before = {"requirements": {}, "decisions": {}}
    else:
        before = events[-1]["snapshot"]
        lines = []
    changes = []
    for rid, cur in now["requirements"].items():
        old = before["requirements"].get(rid)
        if old is None:
            changes.append(f"- requirement {rid} added: {cur['statement']}")
        elif old != cur:
            changes.append(f"- requirement {rid} changed ({cur['disposition']})")
    for rid in before["requirements"]:
        if rid not in now["requirements"]:
            changes.append(f"- requirement {rid} removed")
    for did, cur in now["decisions"].items():
        old = before["decisions"].get(did)
        if old is None:
            changes.append(f"- decision {did} added ({cur['status']})")
        elif old != cur:
            changes.append(f"- decision {did} now {cur['status']}"
                           + (f", option {cur['option']}" if cur.get("option") else ""))
    for did in before["decisions"]:
        if did not in now["decisions"]:
            changes.append(f"- decision {did} removed")
    header = "No changes since the last approval." if not changes else ""
    takes = [f"- take by {t.get('by')} on {d.get('id')} ({t.get('stance')}): {t.get('note')}"
             for d in plan.get("decisions") or [] for t in d.get("takes") or []
             if (t.get("on") or "") >= str((events[-1] if events else {}).get("on") or "")]
    return "\n".join([f"## Changes since the last {event}", ""] + ([header] if header else changes)
                      + (["", "Takes since then:"] + takes if takes else []) + [""])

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
             "plan_sha256": plan_hash(plan), "snapshot": _diff_basis(plan)})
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


def _source_commit_failure(root: pathlib.Path, commit: str, files: list[str]) -> str | None:
    """The plan was written against `commit`; the files its requirements govern must be unchanged since.

    HEAD moves with every commit (including the one that adds the plan), so the check is a diff
    between `commit` and the working tree over the requirement files, not an equality with HEAD.
    """
    import subprocess
    try:
        proc = subprocess.run(["git", "-C", str(root), "diff", "--quiet", commit, "--", *files],
                              capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"plan: source_commit could not be compared ({exc})"
    if proc.returncode == 0:
        return None
    if proc.returncode == 1:
        return f"plan: requirement files changed since source_commit {commit[:12]}"
    return f"plan: source_commit {commit[:12]} could not be compared: {proc.stderr.strip()[:200]}"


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
        failure = _source_commit_failure(root, source_commit, tracked or sorted(listed))
        if failure:
            failures.append(failure)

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
    diff = sub.add_parser("diff")
    diff.add_argument("--since", default="approved")
    for view in ("render", "export-pdd", "html"):
        v = sub.add_parser(view)
        v.add_argument("--out")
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

    if args.command == "diff":
        print(diff_since(load_plan(plan_dir), args.since))
        return 0

    if args.command in ("render", "export-pdd", "html"):
        try:
            data = load_plan(plan_dir)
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
            (pathlib.Path(args.out) if args.out else plan_dir / "PLAN.html").write_text(render_html(data))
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
