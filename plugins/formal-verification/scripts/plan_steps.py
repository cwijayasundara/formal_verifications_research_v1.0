"""What each diagram step in PLAN.html rests on: its decisions, requirements, trusted inputs and proof status.

Links come from the plan. A node may list "requirements" and "trust" ids. A flow step that lists no
requirements shows the ones citing the decisions anchored to it. Status comes from VERDICT.json, and only
while the plan and every checked file are unchanged since it was computed.
"""
from __future__ import annotations

import hashlib
import html
import json
import pathlib

import plan as core
import plan_inputs
import plan_shape

UNCHECKED, STALE, UNCONFIRMED = "not checked yet", "out of date", "not confirmed"
GOOD = ("proven", "tested")
KNOWN = (*GOOD, "trusted", "not applicable")


def esc(value) -> str:
    return html.escape(plan_shape.visible(str(value if value is not None else "")), quote=True)


def _read(path: pathlib.Path):
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _changed_file(root: pathlib.Path, hashes: dict) -> str | None:
    for rel, recorded in sorted(hashes.items()):
        path = root / rel
        if path.name == "PLAN.json":        # the plan is compared by its content hash instead
            continue
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != recorded:
            return rel
    return None


def load_status(plan: dict, plan_dir: pathlib.Path) -> dict:
    """{"note": why, "rows": {requirement id: status}} for a plan kept in <root>/verification/<name>."""
    ids = [str(r.get("id")) for r in plan.get("requirements") or [] if isinstance(r, dict)]

    def all_are(word: str, note: str) -> dict:
        return {"note": note, "rows": {i: word for i in ids}}

    verdict = _read(plan_dir / "VERDICT.json")
    if verdict is None:
        return all_are(UNCHECKED, "No verdict has been computed for this plan yet.")
    modules = [v for v in verdict.get("verdicts") or [] if isinstance(v, dict)]
    if verdict.get("plan_sha256") != core.plan_hash(plan):
        return all_are(STALE, "The plan changed after the last verdict. Run the checks again.")
    root = plan_dir.resolve().parents[1]
    hashes = dict((_read(plan_dir / "evidence" / "oracles.json") or {}).get("source_hashes") or {})
    for v in modules:
        hashes.update(v.get("source_hashes") or {})
    changed = _changed_file(root, hashes)
    if changed:
        return all_are(STALE, f"{changed} changed after the last verdict. Run the checks again.")
    rows = {i: UNCHECKED for i in ids}
    for v in modules:
        for r in v.get("requirements") or []:
            if str(r.get("id")) in rows:
                word = str(r.get("status") or "").strip().lower().replace("_", " ").replace("-", " ")
                rows[str(r.get("id"))] = UNCONFIRMED if v.get("verdict") == "NOT PROVEN" or word not in KNOWN else word
    return {"note": f"Last verdict for the whole plan: {verdict.get('overall')}.", "rows": rows}


def pill(status: str) -> str:
    kind = "settled" if status in GOOD else "ready" if status in ("trusted", "not applicable", UNCHECKED) else "open"
    return f'<span class="pill {kind}">{esc(status)}</span>'


def _summary(rows: list[str]) -> str:
    """At most three counts, so the line fits in a node."""
    counts: dict[str, int] = {}
    for word in rows:
        counts[word] = counts.get(word, 0) + 1
    order = [w for w in (UNCONFIRMED, STALE, *KNOWN, UNCHECKED) if w in counts]
    parts = [f"{counts[w]} {w}" for w in order[:2]]
    rest = sum(counts[w] for w in order[2:])
    return ", ".join(parts + ([f"{rest} other"] if rest else []))


def _links(value) -> list[str]:
    """The ids a node names. findings() reports anything else, and the page is still drawn."""
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def steps(plan: dict, diagram: dict, number: int, status: dict) -> dict:
    """Per node id: what it rests on. A node with nothing linked appears only on the flow map, as a visible gap."""
    is_flow = diagram.get("id") == "flow"
    live = [d for d in plan.get("decisions") or [] if isinstance(d, dict) and d.get("status") != "discarded"]
    reqs = [r for r in plan.get("requirements") or [] if isinstance(r, dict)]
    trust = {t["id"]: t for t in core.trust_items(plan)}
    out = {}
    for k, node in enumerate(n for n in diagram.get("nodes") or [] if isinstance(n, dict)):
        here = [d for d in live if is_flow and (d.get("anchor") or {}).get("node") == node.get("id")]
        named = _links(node.get("requirements"))
        dids = {d.get("id") for d in here}
        linked = [r for r in reqs if (r.get("id") in named if named else dids & set(r.get("decisions") or []))]
        trusted = [trust[t] for t in _links(node.get("trust")) if t in trust]
        if not (is_flow or linked or trusted):
            continue
        words = [status["rows"].get(str(r.get("id")), UNCHECKED) for r in linked]
        out[node.get("id")] = {
            "anchor": f"step-{number}-{k}", "label": str(node.get("label") or node.get("id")), "decisions": here,
            "requirements": list(zip(linked, words)), "derived": not named, "trust": trusted, "line": _summary(words),
            "cls": "sok" if words and all(w in GOOD for w in words) else "swarn"}
    return out


def _panel(step: dict, note: str, back: str) -> str:
    body = [f'<section class="step" id="{step["anchor"]}"><h3>{esc(step["label"])}</h3>']
    if step["decisions"]:
        body.append("<h4>Decisions</h4><ul>")
        for d in step["decisions"]:
            chosen = (d.get("settled") or {}).get("option") if d.get("status") == "settled" else None
            label = next((o.get("label") for o in d.get("options") or [] if chosen and o.get("id") == chosen), "")
            body.append(f'<li><a href="#card-{esc(d.get("id"))}">{esc(d.get("id"))}</a> {esc(d.get("question"))} '
                        f'<strong>{esc(label)}</strong> <span class="pill {esc(d.get("status"))}">{esc(d.get("status"))}</span></li>')
        body.append("</ul>")
    if step["requirements"]:
        title = "Requirements that rest on these decisions" if step["derived"] else "Requirements"
        body.append(f"<h4>{title}</h4><ul>")
        body += [f'<li><a href="#req-{esc(r.get("id"))}">{esc(r.get("id"))}</a> {esc(r.get("statement"))} {pill(word)}'
                 + (f'<br>Input limits: {esc(plan_inputs.describe(r["inputs"]))}' if "inputs" in r else "") + "</li>"
                 for r, word in step["requirements"]]
        body.append(f'</ul><p class="soft">{esc(note)}</p>')
    if step["trust"]:
        body.append("<h4>Trusted, not proved</h4><ul>")
        body += [f'<li><a href="#trust-{esc(t["id"])}">{esc(t["id"])}</a> {esc(t["text"])} '
                 f'<span class="pill">{esc(core.trust_mark(t))}</span></li>' for t in step["trust"]]
        body.append("</ul>")
    if not (step["decisions"] or step["requirements"] or step["trust"]):
        body.append("<p>The plan links no decision, requirement or trusted input to this step.</p>")
    return "".join(body) + f'<p class="act"><a href="#{back}">Close</a></p></section>'


def panels(found: dict, note: str, back: str) -> str:
    return "".join(_panel(s, note, back) for s in found.values())


def findings(plan: dict) -> list[str]:
    """Links on diagram nodes must name requirements and trusted inputs that exist."""
    known = {"requirements": {r.get("id") for r in plan.get("requirements") or [] if isinstance(r, dict)},
             "trust": {t["id"] for t in core.trust_items(plan)}}
    out = []
    for g in [{"id": "flow", **(plan.get("flow") or {})}, *(plan.get("diagrams") or [])]:
        for n in (g.get("nodes") or []) if isinstance(g, dict) else []:
            for key, ids in known.items():
                links = n.get(key) if isinstance(n, dict) else None
                if links is not None and not isinstance(links, list):
                    out.append(f"diagram {g.get('id')}: node {n.get('id')} {key} must be a list of ids")
                    continue
                out += [f"diagram {g.get('id')}: node {n.get('id')} names unknown {key} id {i}"
                        for i in links or [] if not isinstance(i, str) or i not in ids]
    return out
