"""The shape of PLAN.json, checked before anything reads it, and plan text made safe to show.

A field may be absent or null, except decisions when present and the entries of a list. Anything else of the wrong
shape is a finding, so no view or check has to guard against it, and none can skip what it cannot read. Keys not
named here may hold anything. Standard library only.
"""
from __future__ import annotations

import unicodedata

HIDDEN = ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")       # control, format and unprintable characters


def visible(text: str) -> str:
    """The text with every character a reader cannot see written out as its code point. Line breaks and tabs stay."""
    return "".join(c if c in "\n\r\t" or unicodedata.category(c) not in HIDDEN else f"(U+{ord(c):04X})" for c in text)


TEXT, TEXTS = str, [str]                       # a dict is an object with these fields, a one-item list is a list of that
ENTRY = {"file": TEXT, "symbol": TEXT}
PERSON = {"by": TEXT, "role": TEXT, "on": TEXT}
BINDING = {**ENTRY, "args": TEXTS, "result": TEXT}
NODE = {"id": TEXT, "kind": TEXT, "label": TEXT, "fields": TEXTS}       # plan_steps.findings checks a node's links
DIAGRAM = {"id": TEXT, "kind": TEXT, "title": TEXT, "nodes": [NODE], "edges": [{"from": TEXT, "to": TEXT, "label": TEXT}]}
OPTION = {"id": TEXT, "label": TEXT, "tradeoff": TEXT, "examples": [{"outcome": TEXT}]}
DECISION = {"id": TEXT, "question": TEXT, "status": TEXT, "recommended": TEXT, "anchor": {"node": TEXT}, "options": [OPTION],
            "settled": {**PERSON, "option": TEXT, "why": TEXT}, "takes": [{**PERSON, "stance": TEXT, "note": TEXT}],
            "history": [{**PERSON, "event": TEXT}]}
REQUIREMENT = {"id": TEXT, "statement": TEXT, "disposition": TEXT, "entrypoint": ENTRY, "files": TEXTS, "decisions": TEXTS}
SNAPSHOT = {"requirements": {None: {}}, "decisions": {None: {}}}          # None: every key of the object
PLAN = {"name": TEXT, "intent": TEXT, "request": TEXT, "author": TEXT, "source_commit": TEXT,
        "requirements": [REQUIREMENT], "decisions": [DECISION], "flow": DIAGRAM, "diagrams": [DIAGRAM],
        "approvals": [{**PERSON, "event": TEXT, "plan_sha256": TEXT, "source_commit": TEXT, "via": TEXT, "snapshot": SNAPSHOT}],
        "approval_history": [{}], "comments": [{**PERSON, "id": TEXT, "anchor": TEXT, "text": TEXT, "resolved": PERSON}],
        "trusted_inputs": TEXTS, "trust_signoffs": [{**PERSON, "trust": TEXT, "text": TEXT, "stance": TEXT, "note": TEXT}],
        "out_of_scope": TEXTS, "scope": TEXTS, "applied_responses": TEXTS,
        "readiness": {"reviews": [{**PERSON, "reviewer": TEXT, "model_family": TEXT, "verdict": TEXT, "plan_sha256": TEXT}]}}
# what a node, edge or entry cannot do without
NEEDED = {"nodes": ("id",), "edges": ("from", "to")}


def _wrong(value, shape, at: str, key: str) -> list[str]:
    if shape is TEXT:
        return [] if isinstance(value, str) else [f"plan: {at} must be text"]
    if isinstance(shape, list):
        if not isinstance(value, list):
            return [f"plan: {at} must be a list"]
        return [p for i, v in enumerate(value) for p in _wrong(v, shape[0], f"{at}.{i}", key)]
    if not isinstance(value, dict):
        return [f"plan: {at} must be an object"]
    out = [f"plan: {at}.{k} is missing" for k in NEEDED.get(key, ()) if value.get(k) is None]
    for k, v in value.items():
        inner = shape.get(k, shape.get(None))
        if inner is not None and v is not None:
            out += _wrong(v, inner, f"{at}.{k}" if at else str(k), k)
    return out


def problems(plan: dict) -> list[str]:
    out = _wrong(plan, PLAN, "", "")
    if "decisions" in plan and plan["decisions"] is None:      # a missing list must not read as "nothing is open"
        out.append("plan: decisions must be a list")
    if isinstance(plan.get("decisions"), list):                # binding is one object or a list of them
        for i, d in enumerate(plan["decisions"]):
            b = d.get("binding") if isinstance(d, dict) else None
            if b is not None:
                out += _wrong(b, [BINDING] if isinstance(b, list) else BINDING, f"decisions.{i}.binding", "binding")
    return out
