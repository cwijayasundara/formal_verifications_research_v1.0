#!/usr/bin/env python3
"""Run every scenario in reference/scenarios and record which layer catches which defect.

A scenario is a directory with a scenario.json (see reference/scenarios/README.md).
Each defect is applied to a temporary copy, then every layer's command is run there.

A layer passes by exiting 0. It reports a defect by exiting non-zero and printing a
line that starts with "VIOLATION:" (a leading "AssertionError: " is fine). Any other
failure is an error, so a typo in a defect cannot be counted as a catch.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

SCENARIOS = pathlib.Path(__file__).resolve().parent.parent / "scenarios"
# Anchored so that a traceback quoting the test's own source does not match.
VIOLATION = re.compile(r"^(?:\w+: )?VIOLATION: *(.+)$", re.MULTILINE)
TIMEOUT_SECONDS = 300


class ScenarioError(Exception):
    pass


def apply_defect(root: pathlib.Path, defect: dict) -> None:
    target = root / defect["file"]
    text = target.read_text()
    count = text.count(defect["find"])
    if count != 1:
        raise ScenarioError(f"{defect['id']}: pattern matched {count} times (expected 1)")
    target.write_text(text.replace(defect["find"], defect["replace"]))


def run_layer(root: pathlib.Path, layer: dict) -> str | None:
    """Return the violation the layer reported, or None if it passed."""
    command = [sys.executable if part == "{python}" else part for part in layer["command"]]
    try:
        proc = subprocess.run(
            command,
            cwd=root,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ScenarioError(f"layer {layer['id']} did not finish: {exc}") from exc
    if proc.returncode == 0:
        return None
    if found := VIOLATION.search(proc.stdout):
        return found[1].strip()
    raise ScenarioError(
        f"layer {layer['id']} failed without a VIOLATION: line:\n{proc.stdout}"
    )


def evaluate(scenario: pathlib.Path) -> dict:
    manifest = json.loads((scenario / "scenario.json").read_text())
    layers, defects = manifest["layers"], manifest["defects"]
    ids = [defect["id"] for defect in defects]
    if len(set(ids)) != len(ids):
        raise ScenarioError("defect ids must be unique")

    def run_all(defect: dict | None) -> dict[str, str | None]:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / scenario.name
            shutil.copytree(scenario, root, ignore=shutil.ignore_patterns("__pycache__"))
            if defect:
                apply_defect(root, defect)
            return {layer["id"]: run_layer(root, layer) for layer in layers}

    for layer_id, problem in run_all(None).items():
        if problem:
            raise ScenarioError(f"clean code fails layer {layer_id}: {problem}")

    results = {defect["id"]: run_all(defect) for defect in defects}
    return {
        "total": len(defects),
        "caught": {
            layer["id"]: sum(r[layer["id"]] is not None for r in results.values())
            for layer in layers
        },
        "missed_by_all": [i for i, r in results.items() if not any(r.values())],
        "defects": results,
    }


def print_table(name: str, result: dict) -> None:
    print(f"\n{name}: clean code passes every layer")
    for defect_id, found in result["defects"].items():
        cells = "  ".join(f"{k}={'caught' if v else 'missed'}" for k, v in found.items())
        print(f"  {defect_id:<34}{cells}")
    print("  " + ", ".join(f"{k} {n}/{result['total']}" for k, n in result["caught"].items()))
    for defect_id in result["missed_by_all"]:
        print(f"  open gap: no layer catches {defect_id}")


def main(argv: list[str] | None = None, root: pathlib.Path = SCENARIOS) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs="*", help="scenario directories (default: all)")
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if results.json is out of date, instead of writing it",
    )
    args = parser.parse_args(argv)

    names = args.names or sorted(p.parent.name for p in root.glob("*/scenario.json"))
    if not names:
        print(f"no scenarios found in {root}", file=sys.stderr)
        return 1

    status = 0
    for name in names:
        try:
            result = evaluate(root / name)
        except (ScenarioError, OSError, KeyError, json.JSONDecodeError) as exc:
            print(f"{name}: ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
            status = 1
            continue
        print_table(name, result)
        path = root / name / "results.json"
        text = json.dumps(result, indent=2) + "\n"
        if not args.check:
            path.write_text(text)
        elif not path.exists() or path.read_text() != text:
            print(f"{name}: results.json is out of date; rerun without --check", file=sys.stderr)
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
