#!/usr/bin/env python3
"""Run an evaluator agent over the 12 seeded defects, plus clean controls.

Each review is a fresh `claude -p` process with no tools and no project context.
It sees the intent artifact (plain-language intent and decision cards) and the
module as a new-file change. It never sees tests, Verus contracts, REVIEW.md,
the defect list, or any hint that a defect was planted.

This calls a paid model and is not deterministic, so it is not part of CI.
Raw reviews are saved; whether a finding describes the seeded defect is graded
separately, because reviewers may also raise unrelated findings.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import importlib.util
import json
import pathlib
import re
import subprocess
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
REFERENCE = HERE.parent
RAW_JSON = REFERENCE / "evaluation" / "reviewer-raw.json"

SYSTEM = (
    "You are a code reviewer. Review the change against the stated intent. "
    "You did not write this code. Report what you find; if the change is "
    "correct, approve it with no findings."
)

PROMPT = """## Intent

{intent}

## Plan

Add the {module} module implementing the intent above.

## Change (new file: {file})

```rust
{code}
```

Review this change. Give each finding a severity:
- important: functional bug, security flaw or broken requirement. Blocks merge.
- nit: anything non-blocking.
Verdict is request_changes if there is any important finding, otherwise approve.
"""

SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["approve", "request_changes"]},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "severity": {"type": "string", "enum": ["important", "nit"]},
                    "function": {"type": "string"},
                    "summary": {"type": "string"},
                },
                "required": ["severity", "function", "summary"],
            },
        },
    },
    "required": ["verdict", "findings"],
}


def load_layers():
    spec = importlib.util.spec_from_file_location("eval_layers", HERE / "eval-layers.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def strip_contracts(code: str) -> str:
    """Remove Verus syntax so the reviewer is not handed the formal answer."""
    code = code.replace("use vstd::prelude::*;\n\nverus! {\n\n", "")
    code = re.sub(r"\n\}\n*\Z", "\n", code) if "ensures" in code else code
    code = re.sub(r"-> \(result: u64\)\n.*?\n\{\n", "-> u64 {\n", code, flags=re.S)
    code = re.sub(r"    assert\([^\n]*by \(nonlinear_arith\)\n.*?\n    ;\n", "", code, flags=re.S)
    return code


def intent_for(module: str) -> str:
    text = (REFERENCE / "verification" / "intent" / f"{module}-intent.md").read_text()
    return text.split("## Spec Landscape")[0].strip()


def build_cases() -> list[dict]:
    layers = load_layers()
    cases = []
    for module in ("pricing", "auth"):
        file = f"src/{module}.rs"
        cases.append({"id": f"clean-{module}", "module": module, "file": file,
                      "code": strip_contracts((REFERENCE / file).read_text())})
    for d in layers.load_defects():
        source = (REFERENCE / d["file"]).read_text()
        cases.append({"id": d["id"], "module": d["module"], "file": d["file"],
                      "code": strip_contracts(layers.apply_replacement(source, d["find"], d["replace"]))})
    return cases


def review(case: dict, model: str, run: int) -> dict:
    prompt = PROMPT.format(intent=intent_for(case["module"]), **{k: case[k] for k in ("module", "file", "code")})
    cmd = ["claude", "-p", "--model", model, "--safe-mode", "--strict-mcp-config",
           "--tools", "", "--no-session-persistence", "--system-prompt", SYSTEM,
           "--output-format", "json", "--json-schema", json.dumps(SCHEMA)]
    out = {"case": case["id"], "model": model, "run": run}
    try:
        with tempfile.TemporaryDirectory() as cwd:
            proc = subprocess.run(cmd, input=prompt, cwd=cwd, capture_output=True, text=True, timeout=600)
        data = json.loads(proc.stdout)
        out.update(review=data["structured_output"], cost_usd=data.get("total_cost_usd"),
                   models_used=sorted(data.get("modelUsage", {})))
    except Exception as exc:  # recorded, never counted as a miss
        out["error"] = f"{type(exc).__name__}: {exc}"
        if "proc" in locals():
            out["error"] += " | " + (proc.stdout + proc.stderr)[-500:]
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", default=["claude-opus-5-6", "claude-sonnet-5-6"])
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--only", nargs="+", help="case ids")
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--out", type=pathlib.Path, default=RAW_JSON)
    args = parser.parse_args()

    done = json.loads(args.out.read_text()) if args.out.exists() else []
    done = [r for r in done if "error" not in r]
    seen = {(r["case"], r["model"], r["run"]) for r in done}
    jobs = [(c, m, n) for n in range(1, args.runs + 1) for m in args.models for c in build_cases()
            if (not args.only or c["id"] in args.only) and (c["id"], m, n) not in seen]
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for fut in concurrent.futures.as_completed([pool.submit(review, *j) for j in jobs]):
            r = fut.result()
            done.append(r)
            args.out.write_text(json.dumps(sorted(done, key=lambda r: (r["case"], r["model"], r["run"])), indent=2) + "\n")
            print(r["case"], r["model"], r["run"], r.get("error") or r["review"]["verdict"], flush=True)
    errors = sum("error" in r for r in done)
    print(f"{len(done)} reviews, {errors} errors, cost ${sum(r.get('cost_usd') or 0 for r in done):.2f}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
