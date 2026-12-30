"""Input limits declared on requirements, and the boundary cases they produce.

A requirement may carry ``inputs``: {name: {"min": int, "max": int, "at": [int]}}, each key optional but
at least one present. The cases go to boundaries.json beside PLAN.json, which the tests in every language
read. Integers are not bounded: a JavaScript reader loses precision above 2^53. Standard library only.
"""
from __future__ import annotations

import itertools
import json
import math

SCHEMA = "boundaries/v1"
KEYS = ("min", "max", "at")
CASE_LIMIT = 1000


def _requirements(plan: dict) -> list[dict]:
    """The requirements that declare inputs."""
    reqs = plan.get("requirements")
    return [r for r in reqs if isinstance(r, dict) and "inputs" in r] if isinstance(reqs, list) else []


def _is_int(value) -> bool:
    return type(value) is int          # bool is a subclass of int, and is not a limit


def _spec_problems(spec) -> list[str]:
    if not isinstance(spec, dict):
        return ["is not an object"]
    out = [f"has an unknown key {k}" for k in spec if k not in KEYS]
    out += [f"has a {k} that is not an integer" for k in ("min", "max") if k in spec and not _is_int(spec[k])]
    at = spec.get("at", [])
    if not isinstance(at, list) or not all(_is_int(v) for v in at):
        out.append("has an at that is not a list of integers")
    if out:
        return out
    low, high = spec.get("min"), spec.get("max")
    if low is None and high is None and not at:
        return ["needs min, max or at"]
    if low is not None and high is not None and low > high:
        return ["has min above max"]
    if any((low is not None and v < low) or (high is not None and v > high) for v in at):
        return ["has a threshold outside its range"]
    return []


def _accepted(spec: dict) -> list[int]:
    """Each limit and threshold with its neighbours, ascending, keeping those inside the range."""
    points = [spec[k] for k in ("min", "max") if k in spec] + spec.get("at", [])
    low, high = spec.get("min", -math.inf), spec.get("max", math.inf)
    return sorted({v for p in points for v in (p - 1, p, p + 1) if low <= v <= high})


def _refused(inputs: dict) -> list[dict]:
    """One input just outside its range, the others at their lowest allowed value."""
    lowest = {name: spec.get("min", _accepted(spec)[0]) for name, spec in inputs.items()}
    return [{**lowest, name: spec[key] + step}
            for name, spec in inputs.items()
            for key, step in (("min", -1), ("max", 1)) if key in spec]


def _requirement_problems(inputs) -> list[str]:
    if not isinstance(inputs, dict):
        return ["inputs is not an object"]
    if not inputs:
        return ["inputs is empty"]
    out = [f"input {name} {p}" for name, spec in inputs.items() for p in _spec_problems(spec)]
    if out:
        return out
    # counted before the cases are built: the product grows too fast to build and then measure
    count = math.prod(len(_accepted(spec)) for spec in inputs.values()) + len(_refused(inputs))
    return [f"more than {CASE_LIMIT} boundary cases"] if count > CASE_LIMIT else []


def _bound(spec: dict, key: str, word: str) -> str:
    return f"{word} {spec[key]}" if key in spec else f"no {word}"


def _describe_input(name: str, spec: dict) -> str:
    out = [_bound(spec, "min", "minimum"), _bound(spec, "max", "maximum")]
    at = [str(v) for v in spec.get("at", [])]
    if len(at) == 1:
        out.append(f"threshold {at[0]}")
    elif at:
        out.append(f"thresholds {', '.join(at[:-1])} and {at[-1]}")
    return f"{name}: {', '.join(out)}"


def describe(inputs) -> str:
    """The limits in plain words, for the views an approver reads. The text is not escaped."""
    if not isinstance(inputs, dict) or not inputs or any(_spec_problems(s) for s in inputs.values()):
        return "not valid: " + json.dumps(inputs, sort_keys=True, ensure_ascii=False)
    return "; ".join(_describe_input(name, spec) for name, spec in inputs.items())


def findings(plan: dict) -> list[str]:
    return [f"{r.get('id') or '?'}: {p}" for r in _requirements(plan) for p in _requirement_problems(r["inputs"])]


def warnings(plan: dict) -> list[str]:
    reqs = plan.get("requirements")
    return [f"{r.get('id') or '?'}: a prove requirement with no inputs gets no boundary cases"
            for r in (reqs if isinstance(reqs, list) else [])
            if isinstance(r, dict) and r.get("disposition") == "prove" and "inputs" not in r]


def cases(plan: dict) -> dict:
    """The content of boundaries.json. A requirement with findings is left out."""
    out = []
    for r in _requirements(plan):
        inputs = r["inputs"]
        if _requirement_problems(inputs):
            continue
        entry = r.get("entrypoint")
        out.append({
            "id": r.get("id"),
            "symbol": entry.get("symbol") if isinstance(entry, dict) else None,
            "accept": [dict(zip(inputs, values))
                       for values in itertools.product(*(_accepted(s) for s in inputs.values()))],
            "refuse": _refused(inputs),
        })
    return {"schema": SCHEMA, "plan": plan.get("name"), "requirements": out}
