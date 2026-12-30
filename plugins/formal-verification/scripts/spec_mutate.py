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
from common import CopyError, copy_env, escaped, link_dependencies, tail, write_json  # noqa: E402
from runners import recognise, run_command  # noqa: E402

IGNORE = {
    ".git", "target", "node_modules", ".venv", "venv", "dist", "build",
    "__pycache__", ".mypy_cache", ".pytest_cache", ".tools", ".superpowers",
    "plugins",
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
    link_dependencies(src, dest)


def check(command: list[str], workspace: pathlib.Path, root: pathlib.Path, timeout: float) -> tuple[int, str, dict]:
    """Run the command in root, a copy of the workspace."""
    try:
        code, out, err, found = run_command(command, root, timeout, copy_env(workspace, root))
    except OSError as exc:
        code, out, err, found = 127, "", str(exc), {**recognise(command, str(exc), 127, root), "lost": 0}
    if code == 124 and "TIMEOUT after" in err:
        found["problem"] = "timeout"
    elif found["tool"]:
        found["escaped"] = escaped(root, python=found["tool"] in ("pytest", "unittest") and code != 127)
        found["problem"] = found["escaped"] or found["problem"]
    return code, out + err, found


def baseline(command: list[str], workspace: pathlib.Path, scratch: pathlib.Path, timeout: float) -> tuple[str | None, str]:
    """(tool, why this command can kill nothing): it must pass on the unchanged code, or its failures say nothing about a mutant."""
    first = recognise(command, "", 0, workspace)     # a full path into the project is not inside the copy
    if first["tool"] is None:
        return None, first["problem"]
    if not scratch.exists():
        try:
            copy_workspace(workspace, scratch)
        except CopyError as exc:
            shutil.rmtree(scratch, ignore_errors=True)
            return first["tool"], str(exc)
    code, _, found = check(command, workspace, scratch, timeout)
    if found.get("escaped"):
        return found["tool"], found["escaped"]
    if found["tool"] is None:                        # refused only in the copy
        return None, found["problem"]
    if code == 0 and found["passed"] and not found["failed"] and not found["problem"]:
        return found["tool"], ""
    return found["tool"], f"the command does not pass on the unchanged code: {found['problem'] or str(found['failed']) + ' failed'}"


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

    results, first = [], {}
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
            key = json.dumps(command)
            if key not in first:
                first[key] = baseline(command, workspace, scratch_root / "unchanged", args.timeout)
            entry["tool"], entry["reason"] = first[key]
            if entry["reason"]:
                results.append(entry)
                continue
            scratch = scratch_root / f"m{index}"
            copy_workspace(workspace, scratch)
            target = scratch / file_rel
            try:
                if not target.resolve().is_relative_to(scratch.resolve()):
                    raise ValueError("the file is an installed dependency or outside the project, so it was not changed")
                original = target.read_text()
                mutated = apply_mutation(original, mutant["find"], mutant["replace"])
            except (OSError, KeyError, ValueError) as exc:
                entry["reason"] = str(exc)
                results.append(entry)
                continue
            target.write_text(mutated)
            code, output, found = check(command, workspace, scratch, args.timeout)
            entry.update(tool=found["tool"], exit_code=code, output_tail=tail(output, 1200))
            if found["tool"] is None or found["problem"] == "timeout" or found.get("escaped"):     # what it exits with says nothing about the contract
                entry["reason"] = found["problem"]
            elif code == 0:
                entry["status"] = "survived"
            elif found["failed"] > found["lost"]:
                entry.update(status="killed", killer="verifier")
            elif found["lost"]:
                entry["reason"] = "the changed code could not be loaded, so nothing was checked"
            else:                                    # it did not compile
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
