"""A plan that can drive a build: the extra rules of a plan with "profile": "build", and its one-page brief.

Each requirement says how risky it is, which kinds of evidence it needs and what an example looks like, so tests
can be written before the code. The brief is what a person reads before typing the approval. Standard library only.
"""
from __future__ import annotations

import re

import plan as core
import plan_inputs
import plan_shape

PROFILE = "build"
RISKS = ("low", "medium", "high")
KINDS = ("example", "property", "stateful", "integration", "browser", "model", "proof")
STRONG = ("property", "stateful", "model", "proof")
STATEFUL_LISTS = ("actors", "actions", "invariants")
EXAMPLE = ("given", "when", "then")
TESTS = ("example", "property", "stateful", "integration")
MEASURED = (".py", ".ts")
PAGES = (".html", ".js")                             # measured with the browser tests of a requirement with "ui": true
SPECS = (".tla", ".cfg")
# These can change which tests run, or what they load.
CONFIG = re.compile(r"(?:.*/)?(?:conftest\.py|\.?pytest\.(?:ini|toml)|pyproject\.toml|setup\.cfg|tox\.ini|package\.json|tsconfig[^/]*\.json"
                    r"|playwright\.config\.\w+|Cargo\.toml|\.cargo/config(?:\.toml)?|(?:site|user)customize\.py)")
# Documents and lists of dependencies, which hold no code of the project.
DOCUMENT = re.compile(r"(?:.*/)?(?:[^/]+\.(?:md|txt)|README(?:\.rst)?|LICEN[CS]E|(?:package-lock|npm-shrinkwrap)\.json|pnpm-lock\.yaml|bun\.lockb?"
                      r"|(?:yarn|uv|poetry|Pipfile|Cargo)\.lock)", re.I)
STATE_KEYS = (*STATEFUL_LISTS, "bounds", "single_actor_reason")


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
    else:
        out += [f"example has an unknown key {k}; use only {', '.join(EXAMPLE)}" for e in examples for k in e if k not in EXAMPLE]
    out += [f"{key} must be true or false; leave it out when it does not apply"
            for key in ("ui", "existing") if key in r and not isinstance(r[key], bool)]
    if "stateful" in r:
        state = r["stateful"]
        if not isinstance(state, dict):
            out.append("stateful must have actors, actions and invariants")
        else:
            out += [f"stateful {key} must list at least one, as text" for key in STATEFUL_LISTS if not _texts(state.get(key))]
            out += [f"stateful has an unknown key {k}; use only {', '.join(STATE_KEYS)}" for k in state if k not in STATE_KEYS]
            if not _text(state.get("bounds")):
                out.append("stateful bounds must say, as text, how far the checks go")
            if isinstance(state.get("actors"), list) and len(state["actors"]) == 1 and not _text(state.get("single_actor_reason")):
                out.append("stateful needs two actors, or single_actor_reason saying why one is enough")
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


def capped(plan: dict) -> list[str]:
    """Why the best possible result of this plan is PARTLY VERIFIED. Empty when it can be VERIFIED."""
    out = []
    for r in plan["requirements"]:
        if r.get("ui") is not True and not set(r["checks"]) & {*TESTS, "proof"}:
            out.append(f"{r['id']}: strength not measured, because only a browser check covers it" if "browser" in r["checks"] else
                       f"{r['id']}: the model checks the design, not this code. Add a test that names {r['id']}")
    files = dict.fromkeys(f for r in plan["requirements"] for f in r.get("files") or [])
    paged = {f for r in plan["requirements"] if r.get("ui") is True for f in r.get("files") or [] if f.endswith(PAGES)}
    return out + [f"{f}: test strength cannot be measured for this kind of file, only for Python and TypeScript" + (', and for a page of a requirement with "ui": true' if f.endswith(PAGES) else "")
                  for f in files if f not in paged and not f.endswith((*MEASURED, *SPECS)) and not CONFIG.fullmatch(f) and (f.endswith(".txt") or not DOCUMENT.fullmatch(f))]


# --- the values of the examples ----------------------------------------------

NUMBER = re.compile(r"(?<![\w.])-?\d+(?:_\d+)*(?:,\d{3})*(?:\.\d+)?(?:[eE][-+]?\d+)?(?=n?(?!\w))")
QUOTED = re.compile(r"(?<!\w)([\"'])((?:(?!\1)[^\n])*)\1(?!\w)|“([^”]*)”|‘([^’]*)’")          # also '', before the next quote can close it
ERROR = re.compile(r"\b[A-Z]\w*(?:Error|Exception)\b")
CALL = re.compile(r"(?:\w|[=,(]\s*|\breturns?\s+)\([^()]*\)|\[[^\[\]]*\]|\{[^{}]*\}")
ADDRESS = re.compile(r"\bhttps?://\S+|(?<!\S)/\S*")
RESULT = re.compile(rf"\breturns?\s+{NUMBER.pattern}|\b(?:is|are|equals?|gives?|status)\s+{NUMBER.pattern}(?=\s*(?:$|[.,;]|and\b))")
PAGE = re.compile(r"\b(?:the|a|web) ?page\b|\bclick(?:s|ed)?\b|\bbuttons?\b", re.I)


def values(said: str) -> list[str]:
    """The quoted texts, numbers and names of errors in a sentence of an example. A test of it must have each one."""
    out = []
    for m in QUOTED.finditer(said):
        text = m[0][1:-1]
        out += values(text) if re.search(r"[\"']", text) else [m[0]]        # such as JSON: the values in it count
    rest = QUOTED.sub(" ", said)
    return list(dict.fromkeys(out + NUMBER.findall(rest) + ERROR.findall(rest)))


def said(example: dict) -> str:
    return f"when {example['when']}, then {example['then']}"


def warnings(plan: dict) -> list[str]:
    """Numbers that stand in prose, such as "2 visitors": a test would need them too, and may have no place for them."""
    out = []
    for r in plan["requirements"] if plan.get("profile") == PROFILE else []:
        for e in r.get("examples") or [] if not _requirement_problems(r) and set(r["checks"]) & set(TESTS) else []:
            loose = []
            for key in ("when", "then"):
                text, before = QUOTED.sub(" ", e[key]), ""
                while text != before:                # the innermost brackets first
                    text, before = CALL.sub(" ", text), text
                loose += NUMBER.findall(RESULT.sub(" ", ADDRESS.sub(" ", text)))
            if loose:
                out.append(f'{r["id"]}: the example "{said(e)}" has a number in prose ({", ".join(loose)}), and the tests must contain it. Write the exact call and the exact result, or put what a person sees in quotes')
    return out


# --- brief ------------------------------------------------------------------

# "\\" first: the others add it. "&" so no entity can stand for a hidden character, "<" and "[" so no comment,
# tag or link can hide text, "`" and "~" so no code fence can swallow the words after it, "|" so no table can rearrange them.
ESCAPES = (("\\", "\\\\"), ("&", "&amp;"), ("<", "&lt;"), ("[", "\\["), ("`", "\\`"), ("~", "\\~"), ("|", "\\|"))


def _shown(text: str) -> str:
    """Plan text as the approver sees it: nothing in it renders as nothing."""
    text = plan_shape.visible(text)
    for old, new in ESCAPES:
        text = text.replace(old, new)
    return text


def _line(value) -> str:
    """Plan text on one line."""
    return _shown(" ".join(plan_shape.visible(core._fmt(value)).split()))


def _items(value) -> list:
    return value if isinstance(value, list) else [] if value is None else [value]


def _requirement_lines(r: dict) -> list[str]:
    out = [f"### {_line(r.get('id'))}: {_line(r.get('statement'))}", "",
           f"- Risk: {_line(r.get('risk'))}",
           f"- Checks: {', '.join(_line(c) for c in _items(r.get('checks')))}",
           f"- May change: {', '.join(_line(f) for f in _items(r.get('files'))) or 'no file'}"]
    for e in _items(r.get("examples")):
        out.append("- Example: " + ("; ".join(f"{k} {_line(e.get(k))}" for k in EXAMPLE) if isinstance(e, dict) else _line(e)))
    needed = dict.fromkeys(v for e in _items(r.get("examples")) for v in values(said(e))) if not _requirement_problems(r) and set(r["checks"]) & set(TESTS) else {}
    if needed:
        out.append(f"- The tests must contain: {', '.join(_line(v) for v in needed)}")
    state = r.get("stateful")
    if isinstance(state, dict):
        out += [f"- {key.capitalize().replace('_', ' ')}: {', '.join(_line(v) for v in _items(state[key]))}"
                for key in STATE_KEYS if key in state]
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


def _unsettled(plan: dict) -> list[str]:
    """Comments nobody resolved and objections nobody answered. They do not stop an approval, so the approver reads them."""
    out = [f"- Comment by {_line(c.get('by'))} on {_line(c.get('anchor'))}: {_line(c.get('text'))}"
           for c in plan.get("comments") or [] if not c.get("resolved")]
    for did, who in core.open_objections(plan):
        d = next((d for d in _decisions(plan) if str(d.get("id")) == did), {})
        notes = [t.get("note") for t in d.get("takes") or [] if str(t.get("by")) == who and t.get("stance") == "objects"]
        out.append(f"- {_line(who)} objects to {_line(did)}" + (f": {_line(notes[-1])}" if notes and notes[-1] else "."))
    return out


def _body(plan: dict) -> list[str]:
    reqs = plan.get("requirements") or []
    out = ["## Request", ""]
    request = str(plan.get("request") or "").replace("\r\n", "\n").replace("\r", "\n")
    out += [("> " + _shown(line)).rstrip() for line in request.split("\n")] if request else ["None."]
    out += ["", "## Requirements", ""]
    for r in reqs:
        out += _requirement_lines(r)
    out += ["## Decisions", ""] + ([_decision_line(d) for d in _decisions(plan) if d.get("status") != "discarded"] or ["None."])
    limits = [f"- {_line(r.get('id'))}: {_line(plan_inputs.describe(r['inputs']))}" for r in reqs if "inputs" in r]
    out += ["", "## Limits", ""] + (limits or ["None."])
    out += ["", "## Out of scope", ""] + ([f"- {_line(x)}" for x in plan.get("out_of_scope") or []] or ["None."])
    out += ["", "## Trusted, not checked", ""]
    out += [f"- {_line(t['text'])} ({_line(core.trust_mark(t))})" for t in core.trust_items(plan)] or ["None."]
    out += ["", "## Unresolved comments and objections", ""] + (_unsettled(plan) or ["None."])
    return out


def brief(plan: dict, name: str | None = None) -> str:
    """One page of Markdown. name is the plan's folder under verification/, which the approval command takes."""
    name = str(name or plan.get("name") or "")
    wrong = plan_shape.problems(plan)
    out = [f"# Plan: {_line(name)}", ""] + ([] if wrong else _body(plan))     # a badly shaped plan is not read further
    out += ["", "## Approve", ""]
    why = wrong or core.validate(plan) + blocking(plan)
    if not re.fullmatch(r"[\w-]+", name):
        why.append("the plan name may only have letters, digits, _ and -; rename its folder")
    if why:
        out += ["Not ready. Fix these, then read the brief again:", ""] + [f"- {_line(w)}" for w in why]
    else:
        best = capped(plan) + [f'{r["id"]} reads like a page, and only a requirement with "ui": true is checked for tests that notice a broken page. If it is one, add "ui": true' for r in plan["requirements"]
                               if r.get("ui") is not True and PAGE.search(" ".join([r["statement"], *(said(e) for e in r["examples"])]))]
        out += [f"Best possible result: {'PARTLY VERIFIED, because:' if best else 'VERIFIED, when every check passes.'}", "", *(f"- {_line(b)}" for b in best), *([""] if best else [])]
        out += ["If this is what you want, type:", "",
                f"    /formal-verification:formalize-approve {name} {core.plan_hash(plan)[:8]}"]
    return "\n".join(out) + "\n"
