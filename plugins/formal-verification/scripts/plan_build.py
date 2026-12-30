"""A plan that can drive a build: the extra rules of a plan with "profile": "build", and its one-page brief.

Each requirement says how risky it is, which kinds of evidence it needs and what an example looks like, so tests
can be written before the code. The brief is what a person reads before typing the approval. Standard library only.
"""
from __future__ import annotations

import re

import plan as core
import plan_inputs

PROFILE = "build"
RISKS = ("low", "medium", "high")
KINDS = ("example", "property", "stateful", "integration", "browser", "model", "proof")
STRONG = ("property", "stateful", "model", "proof")
STATEFUL_LISTS = ("actors", "actions", "invariants")
EXAMPLE = ("given", "when", "then")


def _text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _texts(value) -> bool:
    return isinstance(value, list) and bool(value) and all(_text(v) for v in value)


def _requirement_problems(r: dict) -> list[str]:
    out = []
    if r.get("risk") not in RISKS:
        out.append(f"risk must be one of {', '.join(RISKS)}")
    checks = r.get("checks")
    if not isinstance(checks, list) or not checks or not all(c in KINDS for c in checks):
        out.append(f"checks must list at least one of {', '.join(KINDS)}")
        checks = []
    elif r.get("disposition") != ("prove" if "proof" in checks else "test"):
        out.append("disposition must be prove when checks has proof, and test otherwise")
    examples = r.get("examples")
    if not isinstance(examples, list) or not examples \
            or not all(isinstance(e, dict) and all(_text(e.get(k)) for k in EXAMPLE) for e in examples):
        out.append("examples needs at least one example, each with given, when and then as text")
    out += [f"{key} must be true or false; leave it out when it does not apply"
            for key in ("ui", "existing") if key in r and not isinstance(r[key], bool)]
    if "stateful" in r:
        state = r["stateful"]
        if not isinstance(state, dict):
            out.append("stateful must have actors, actions and invariants")
        else:
            out += [f"stateful {key} must list at least one, as text" for key in STATEFUL_LISTS if not _texts(state.get(key))]
            if "bounds" in state and not isinstance(state["bounds"], str):
                out.append("stateful bounds must be text")
            if isinstance(state.get("actors"), list) and len(state["actors"]) < 2 and not _text(state.get("bounds")):
                out.append("stateful needs two actors, or bounds that say why one is enough")
        if not {"stateful", "model"} & set(checks):
            out.append("stateful behaviour needs stateful or model in checks")
    if r.get("risk") == "high" and not set(STRONG) & set(checks):
        out.append(f"high risk needs at least one of {', '.join(STRONG)} in checks")
    if r.get("ui") is True and "browser" not in checks:
        out.append("a user interface needs browser in checks")
    if "inputs" in r and not {"property", "example"} & set(checks):
        out.append("integer inputs need property or example in checks")
    return out


def findings(plan: dict) -> list[str]:
    if "profile" not in plan:
        return []
    if plan["profile"] != PROFILE:
        return [f"plan: profile must be {PROFILE}, or be left out"]
    out = [] if _text(plan.get("request")) else ["plan: request is missing; put the person's words there, unchanged"]
    reqs = plan.get("requirements")
    out += [f"{r.get('id') or '?'}: {p}" for r in (reqs if isinstance(reqs, list) else []) if isinstance(r, dict)
            for p in _requirement_problems(r)]
    return out


def _decisions(plan: dict) -> list[dict]:
    decs = plan.get("decisions")
    return [d for d in decs if isinstance(d, dict)] if isinstance(decs, list) else []


def blocking(plan: dict) -> list[str]:
    """Every open or reopened decision, cited by a requirement or not."""
    return [f"{d.get('id')} is still {d.get('status')}: {d.get('question')}" for d in _decisions(plan)
            if d.get("status") in ("open", "reopened")]


# --- brief ------------------------------------------------------------------

def _line(value) -> str:
    """Plan text on one line. "<" is escaped so that no text can hide what follows it."""
    return " ".join(core._fmt(value).split()).replace("<", "&lt;")


def _items(value) -> list:
    return value if isinstance(value, list) else [] if value is None else [value]


def _requirement_lines(r: dict) -> list[str]:
    out = [f"### {_line(r.get('id'))}: {_line(r.get('statement'))}", "",
           f"- Risk: {_line(r.get('risk'))}",
           f"- Checks: {', '.join(_line(c) for c in _items(r.get('checks')))}"]
    for e in _items(r.get("examples")):
        out.append("- Example: " + ("; ".join(f"{k} {_line(e.get(k))}" for k in EXAMPLE) if isinstance(e, dict) else _line(e)))
    state = r.get("stateful")
    if isinstance(state, dict):
        out += [f"- {key.capitalize()}: {', '.join(_line(v) for v in _items(state[key]))}"
                for key in (*STATEFUL_LISTS, "bounds") if key in state]
    if r.get("ui") is True:
        out.append("- Has a user interface.")
    if r.get("existing") is True:
        out.append("- Already there: its tests may pass before the build.")
    return out + [""]


def _decision_line(d: dict) -> str:
    head = f"- {_line(d.get('id'))}: {_line(d.get('question'))} "
    settled = d.get("settled")
    if d.get("status") != "settled" or not isinstance(settled, dict):
        return head + f"Status: {_line(d.get('status'))}."
    label = next((o.get("label") for o in _items(d.get("options")) if isinstance(o, dict) and o.get("id") == settled.get("option")),
                 settled.get("option"))
    return head + f"Chosen: **{_line(label)}**. Why: {_line(settled.get('why'))}"


def brief(plan: dict, name: str | None = None) -> str:
    """One page of Markdown. name is the plan's folder under verification/, which the approval command takes."""
    name = str(name or plan.get("name") or "")
    reqs = [r for r in _items(plan.get("requirements")) if isinstance(r, dict)]
    out = [f"# Plan: {_line(name)}", "", "## Request", ""]
    out += [("> " + line.replace("<", "&lt;")).rstrip() for line in str(plan.get("request") or "").splitlines()] or ["None."]
    out += ["", "## Requirements", ""]
    for r in reqs:
        out += _requirement_lines(r)
    out += ["## Decisions", ""] + ([_decision_line(d) for d in _decisions(plan) if d.get("status") != "discarded"] or ["None."])
    limits = [f"- {_line(r.get('id'))}: {_line(plan_inputs.describe(r['inputs']))}" for r in reqs if "inputs" in r]
    out += ["", "## Limits", ""] + (limits or ["None."])
    out += ["", "## Out of scope", ""] + ([f"- {_line(x)}" for x in _items(plan.get("out_of_scope"))] or ["None."])
    out += ["", "## Approve", ""]
    try:
        why = core.validate(plan) + blocking(plan)
    except Exception as exc:               # a shape the checks cannot read is not ready, never a traceback
        why = [f"PLAN.json could not be checked, so fix its shape ({type(exc).__name__}: {exc})"]
    if not re.fullmatch(r"[\w-]+", name):
        why.append("the plan name may only have letters, digits, _ and -; rename its folder")
    if why:
        out += ["Not ready. Fix these, then read the brief again:", ""] + [f"- {_line(w)}" for w in why]
    else:
        out += ["If this is what you want, type:", "",
                f"    /formal-verification:formalize-approve {name} {core.plan_hash(plan)[:8]}"]
    return "\n".join(out) + "\n"
