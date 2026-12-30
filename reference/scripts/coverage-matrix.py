#!/usr/bin/env python3
"""One defect x layer table merged from the benchmark results already in this repo.

Inputs (defaults, all relative to reference/):
  evaluation/layer-results.json          the 12 seeded module defects: v1_detected (durable empirical
                                          layer: property, differential, auth, trusted-boundary tests)
                                          and formal_detected (Verus proof, TLA+ trace replay)
  scenarios/order_payment/results.json   the 6 cross-service defects: local, simulation, exhaustive
  evaluation/reviewer-raw-corrected-intent.json
                                          the evaluator-agent reviews of the 12 defects and 2 clean modules,
                                          run after the rounding intent was corrected

Layers: local (scenario local tests), property (the v1 durable empirical layer), boundaries (the
cases generated from the plan's input limits; not evaluated in results from before they existed),
formal (proof or model check), simulation (scenario simulation OR exhaustive), evaluator (the evaluator agent).
None means that layer was not evaluated for that defect. A defect that does not compile is left
out. A layer catches a defect only on its own
success criterion: scenario layer caught = a non-null violation string (an exit-0/failed run is
not a catch); evaluator caught = every recorded review of that case has verdict request_changes
with at least one important finding.

Grading limit: the evaluator's catch is at verdict level. The raw reviews do not carry a field
saying which seeded defect a finding describes; the README's 2026-12-26 run reports 11 of 12
caught on the same verdict-level rule. No number here is claimed beyond that.
"""
from __future__ import annotations

import argparse
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
REFERENCE = HERE.parent
LAYERS = ("local", "property", "boundaries", "formal", "simulation", "evaluator")


def _scenario_caught(value) -> bool:
    if value is None or value is False:
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return False
    return bool(value)


def _evaluator_caught(case_id: str, reviews: list) -> bool | None:
    rows = [r for r in reviews if r.get("case") == case_id and "error" not in r]
    if not rows:
        return None
    for r in rows:
        rv = r.get("review") or {}
        important = any(f.get("severity") == "important" for f in rv.get("findings") or [])
        if rv.get("verdict") != "request_changes" or not important:
            return False
    return True


def coverage_matrix(results: dict) -> dict:
    rows = []
    for d in results.get("layers", {}).get("defects", []):
        if not d.get("viable", True):
            continue
        rows.append({
            "id": d["id"],
            "module": d.get("module", "module"),
            "layers": {"local": None, "property": bool(d.get("v1_detected")),
                       "boundaries": d.get("boundaries_detected"),
                       "formal": bool(d.get("formal_detected")), "simulation": None,
                       "evaluator": _evaluator_caught(d["id"], results.get("reviewer", []))},
        })
    for did, entry in results.get("scenario", {}).get("defects", {}).items():
        entry = entry if isinstance(entry, dict) else {}
        rows.append({
            "id": did,
            "module": "scenario",
            "layers": {"local": _scenario_caught(entry.get("local")),
                       "property": None, "boundaries": None, "formal": None,
                       "simulation": _scenario_caught(entry.get("simulation")) or _scenario_caught(entry.get("exhaustive")),
                       "evaluator": None},
        })
    for r in rows:
        caught = [name for name in LAYERS if r["layers"][name] is True]
        r["unique_layer"] = caught[0] if len(caught) == 1 else None
    return {
        "rows": rows,
        "summary": {
            "defects": len(rows),
            "single_layer_catchers": [r["id"] for r in rows if r["unique_layer"]],
            "uncaught": [r["id"] for r in rows if not any(v is True for v in r["layers"].values())],
            "layers_not_evaluated": [n for n in LAYERS if all(r["layers"][n] is None for r in rows)],
        },
    }


def render_markdown(matrix: dict) -> str:
    lines = ["| Defect | Module | " + " | ".join(LAYERS) + " | Unique layer |",
             "| --- | --- | " + " | ".join("---" for _ in LAYERS) + " | --- |"]
    marks = {True: "caught", False: "missed", None: "—"}
    for r in matrix["rows"]:
        lines.append(f"| {r['id']} | {r['module']} | " +
                     " | ".join(marks[r["layers"][n]] for n in LAYERS) +
                     f" | {r['unique_layer'] or '—'} |")
    s = matrix["summary"]
    lines += ["", f"- Defects: **{s['defects']}**; caught by exactly one layer: "
              f"**{len(s['single_layer_catchers'])}** ({', '.join(s['single_layer_catchers']) or 'none'}); "
              f"caught by no layer: **{len(s['uncaught'])}** ({', '.join(s['uncaught']) or 'none'})."]
    return "\n".join(lines) + "\n"


def load_defaults() -> dict:
    return {
        "layers": json.loads((REFERENCE / "evaluation" / "layer-results.json").read_text()),
        "scenario": json.loads((REFERENCE / "scenarios" / "order_payment" / "results.json").read_text()),
        "reviewer": json.loads((REFERENCE / "evaluation" / "reviewer-raw-corrected-intent.json").read_text()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--md", action="store_true", help="print the Markdown table instead of JSON")
    args = parser.parse_args()
    matrix = coverage_matrix(load_defaults())
    print(render_markdown(matrix) if args.md else json.dumps(matrix, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())