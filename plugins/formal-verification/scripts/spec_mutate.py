#!/usr/bin/env python3
"""Clause-flip mutation harness for formal specifications and contracts."""
from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import run_bounded, tail, write_json  # noqa: E402
from runners import recognise  # noqa: E402

IGNORE = {
    ".git", "target", "node_modules", ".venv", "venv", "dist", "build",
    "__pycache__", ".mypy_cache", ".pytest_cache", ".tools", ".superpowers",
    "verification", "plugins",
}


def apply_mutation(text: str, find: str, replace: str) -> str:
    count = text.count(find)
    if count != 1:
        raise ValueError(f"pattern matched {count} times (expected 1)")
    return text.replace(find, replace, 1)


def copy_workspace(src: pathlib.Path, dest: pathlib.Path) -> None:
    shutil.copytree(
        src,
        dest,
        ignore=lambda _d, names: {n for n in names if n in IGNORE},
        copy_function=shutil.copyfile,
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--keep-scratch", action="store_true")
    args = parser.parse_args()

    workspace = pathlib.Path(args.workspace).resolve()
    plan = json.loads(pathlib.Path(args.plan).read_text())
    default_command = plan.get("command")
    mutants = plan.get("mutants", [])
    if not isinstance(mutants, list):
        print("mutation plan must contain a mutants list", file=sys.stderr)
        return 2

    results = []
    scratch_root = pathlib.Path(tempfile.mkdtemp(prefix="fvm-spec-mutate-"))
    try:
        for index, mutant in enumerate(mutants):
            mid = mutant.get("id", f"M{index + 1}")
            description = mutant.get("description", "")
            file_rel = mutant.get("file", "")
            command = mutant.get("command", default_command)
            entry = {
                "id": mid,
                "file": file_rel,
                "description": description,
                "status": "unviable",
                "killer": "none",
                "reason": "",
            }
            if not command or not isinstance(command, list):
                entry["reason"] = "missing command list"
                results.append(entry)
                continue
            scratch = scratch_root / mid
            copy_workspace(workspace, scratch)
            target = scratch / file_rel
            try:
                original = target.read_text()
                mutated = apply_mutation(original, mutant["find"], mutant["replace"])
            except (OSError, KeyError, ValueError) as exc:
                entry["reason"] = str(exc)
                results.append(entry)
                continue
            target.write_text(mutated)
            try:
                code, out, err = run_bounded(command, scratch, None, args.timeout)
            except OSError as exc:
                code, out, err = 127, "", str(exc)
            found = recognise(command, out + err, code)
            entry.update(tool=found["tool"], exit_code=code, output_tail=tail(out + err, 1200))
            if found["tool"] is None:                # what it exits with says nothing about the contract
                entry["reason"] = found["problem"]
            elif code == 124 and "TIMEOUT after" in err:
                entry["reason"] = "timeout"
            elif code == 0:
                entry["status"] = "survived"
            elif found["failed"]:
                entry.update(status="killed", killer="verifier")
            else:                                    # it did not compile, or the tool is missing
                entry["reason"] = found["problem"] or f"{found['tool']} exited {code} without reporting a failed check"
            results.append(entry)
    finally:
        if not args.keep_scratch:
            shutil.rmtree(scratch_root, ignore_errors=True)

    summary = {
        "total": len(results),
        "killed": sum(1 for r in results if r["status"] == "killed"),
        "survived": sum(1 for r in results if r["status"] == "survived"),
        "unviable": sum(1 for r in results if r["status"] == "unviable"),
        "timeout": sum(1 for r in results if r.get("reason") == "timeout"),
        "survivors": [r["id"] for r in results if r["status"] == "survived"],
    }
    data = {"workspace": str(workspace), "mutants": results, "summary": summary}
    write_json(pathlib.Path(args.out), data)

    for r in results:
        print(f"{r['id']} | {r['status']} | {r['killer']} | {'; '.join(filter(None, (r['description'], r['reason'])))}")
    print(
        f"spec mutation: {summary['killed']}/{summary['total']} killed, "
        f"{summary['survived']} survived, {summary['unviable']} unviable"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
