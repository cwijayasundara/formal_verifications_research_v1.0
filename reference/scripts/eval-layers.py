#!/usr/bin/env python3
"""Seeded-defect layered evaluation for ProofLab.

Applies each seeded defect to a scratch copy and reports whether the empirical
baseline (v1) and the formal layer (v2: Verus or TLA+ trace replay) detect it.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REFERENCE = HERE.parent
ROOT = REFERENCE.parent
TOOLS = ROOT / ".tools"
DEFECTS_JSON = REFERENCE / "evaluation" / "defects.json"
RESULTS_JSON = REFERENCE / "evaluation" / "layer-results.json"
SCRATCH_ROOT = REFERENCE / "evaluation" / "scratch" / "eval-layers"
EVAL_TARGET = REFERENCE / "target" / "eval"
VERUS_TARGET = REFERENCE / "target" / "mutants"

V1_ARGS = [
    "cargo",
    "test",
    "--test",
    "property",
    "--test",
    "differential",
    "--test",
    "auth_tests",
    "--test",
    "trusted_boundary",
]


# The unit examples as they stood before pruning, measured beside v1 but never merged into it.
EXAMPLES_RS = REFERENCE / "evaluation" / "pruned_examples.rs"
EXAMPLES_ARGS = ["cargo", "test", "--test", "pruned_examples"]


def load_defects() -> list[dict]:
    data = json.loads(DEFECTS_JSON.read_text())
    return data["defects"]


def apply_replacement(text: str, find: str, replace: str) -> str:
    count = text.count(find)
    if count != 1:
        raise ValueError(f"defect pattern matched {count} times (expected 1): {find!r}")
    return text.replace(find, replace, 1)


def summarize(results: list[dict]) -> dict:
    return {
        "total": len(results),
        "v1": sum(1 for r in results if r["v1_detected"]),
        "v1_with_examples": sum(1 for r in results if r["v1_detected"] or r["examples_detected"]),
        "formal": sum(1 for r in results if r["formal_detected"]),
        "v2": sum(1 for r in results if r["v2_detected"]),
        "v2_missed": sum(1 for r in results if not r["v2_detected"]),
    }


def copy_crate(dest: pathlib.Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for name in ("Cargo.toml", "Cargo.lock"):
        shutil.copyfile(REFERENCE / name, dest / name)
    for name in ("src", "tests", "verification"):
        shutil.copytree(REFERENCE / name, dest / name, copy_function=shutil.copyfile)
    shutil.copyfile(EXAMPLES_RS, dest / "tests" / EXAMPLES_RS.name)


def verus_dir() -> pathlib.Path:
    for name in ("verus-x86-linux", "verus-arm64-macos"):
        candidate = TOOLS / name
        if (candidate / "verus").exists():
            return candidate
    return TOOLS / "verus-arm64-macos"


def env_for(target: pathlib.Path) -> dict[str, str]:
    env = os.environ.copy()
    env["PATH"] = f"{verus_dir()}{os.pathsep}" + env.get("PATH", "")
    env["CARGO_TARGET_DIR"] = str(target)
    return env


def run_cmd(cmd: list[str], cwd: pathlib.Path, target: pathlib.Path) -> int:
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        env=env_for(target),
        capture_output=True,
        text=True,
        timeout=300,
    )
    return proc.returncode


def formal_cmd(module: str) -> list[str]:
    if module == "pricing":
        return ["cargo", "verus", "verify"]
    return ["cargo", "test", "--test", "trace_replay"]


def run_clean_baseline() -> dict:
    scratch = SCRATCH_ROOT / "_clean"
    copy_crate(scratch)
    v1_rc = run_cmd(V1_ARGS, scratch, EVAL_TARGET)
    examples_rc = run_cmd(EXAMPLES_ARGS, scratch, EVAL_TARGET)
    verus_rc = run_cmd(formal_cmd("pricing"), scratch, VERUS_TARGET)
    replay_rc = run_cmd(formal_cmd("auth"), scratch, EVAL_TARGET)
    return {
        "v1_pass": v1_rc == 0,
        "examples_pass": examples_rc == 0,
        "verus_pass": verus_rc == 0,
        "trace_replay_pass": replay_rc == 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["v1", "v2", "all"], default="all")
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args()

    defects = load_defects()
    if not SCRATCH_ROOT.exists():
        SCRATCH_ROOT.mkdir(parents=True)

    results = []
    for defect in defects:
        scratch = SCRATCH_ROOT / defect["id"]
        copy_crate(scratch)
        target = scratch / defect["file"]
        try:
            mutated = apply_replacement(
                target.read_text(), defect["find"], defect["replace"]
            )
        except (OSError, ValueError) as exc:
            print(f"{defect['id']} | {defect['module']} | UNAPPLICABLE | {exc}", flush=True)
            return 1
        target.write_text(mutated)

        v1_rc = run_cmd(V1_ARGS, scratch, EVAL_TARGET)
        v1_detected = v1_rc != 0
        examples_detected = run_cmd(EXAMPLES_ARGS, scratch, EVAL_TARGET) != 0
        formal_detected = False
        if args.stage != "v1":
            target_dir = VERUS_TARGET if defect["module"] == "pricing" else EVAL_TARGET
            formal_rc = run_cmd(formal_cmd(defect["module"]), scratch, target_dir)
            formal_detected = formal_rc != 0
        v2_detected = v1_detected or formal_detected

        result = {
            "id": defect["id"],
            "module": defect["module"],
            "v1_detected": v1_detected,
            "examples_detected": examples_detected,
            "formal_detected": formal_detected,
            "v2_detected": v2_detected,
            "description": defect["description"],
            "origin": defect["origin"],
        }
        results.append(result)
        print(
            f"{defect['id']} | {defect['module']} | v1={v1_detected} | examples={examples_detected} | "
            f"formal={formal_detected} | v2={v2_detected} | {defect['description']}",
            flush=True,
        )

    summary = summarize(results)
    clean = run_clean_baseline()
    if args.stage == "v1":
        clean.update(verus_pass=None, trace_replay_pass=None)
    print(
        f"eval summary: {summary['v1']}/{summary['total']} detected by v1 empirical, "
        f"{summary['v1_with_examples']}/{summary['total']} with the pruned examples restored, "
        f"{summary['v2']}/{summary['total']} detected by v2 (v1+formal), "
        f"{summary['v2_missed']} missed"
    )
    print(
        "clean baseline: "
        f"v1_pass={clean['v1_pass']} examples_pass={clean['examples_pass']} verus_pass={clean['verus_pass']} "
        f"trace_replay_pass={clean['trace_replay_pass']}"
    )
    if not args.no_write:
        RESULTS_JSON.write_text(
            json.dumps(
                {"summary": summary, "defects": results, "clean_baseline": clean},
                indent=2,
            )
            + "\n"
        )

    clean_ok = clean["v1_pass"] and clean["examples_pass"] and (
        clean["verus_pass"] is not False and clean["trace_replay_pass"] is not False
    )
    return 0 if clean_ok and summary["v2_missed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
