#!/usr/bin/env python3
"""Seeded-defect layered evaluation for ProofLab.

Applies each seeded defect to a scratch copy and reports whether the empirical
baseline (v1), the boundary cases generated from the plan, and the formal layer
(v2: Verus or TLA+ trace replay) detect it.

--defects PATH   score another defect file. The work then happens in a temporary
                 directory outside the repository, which is removed afterwards.
--crate DIR      score another checkout's reference folder.
--counts-only    print counts and nothing about any single defect. For a held-out
                 defect set, use it together with --defects.

With any of the three, the results file is not written. With --defects or
--counts-only, the exit code says whether the scoring finished without errors and
timeouts, not whether every defect was caught.

In every mode a timeout exits 1. Without --defects and --counts-only, a defect
that does not compile exits 1 too. The results file is not written in either case.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
from typing import NamedTuple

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
BUILD_ARGS = ["cargo", "build"]
# Reads the limits generated from the plan. Crates from before 2026-12-30 do not have it.
BOUNDARIES_TEST = pathlib.PurePath("tests", "boundaries.rs")
BOUNDARIES_ARGS = ["cargo", "test", "--test", "boundaries"]

TIME_LIMIT = 300
TIMED_OUT = 124


class Workspace(NamedTuple):
    """Where the scratch copies and their build output go."""

    scratch: pathlib.Path
    eval_target: pathlib.Path
    verus_target: pathlib.Path


@contextlib.contextmanager
def temporary_workspace():
    """A workspace outside the repository, removed on success, failure and SIGTERM."""
    base = pathlib.Path(tempfile.gettempdir()).resolve()
    if base.is_relative_to(ROOT):
        sys.exit("the temporary directory is inside the repository; set TMPDIR to one outside it")
    previous = signal.signal(signal.SIGTERM, lambda *_: sys.exit(128 + signal.SIGTERM))
    try:
        with tempfile.TemporaryDirectory(prefix="prooflab-eval-", dir=base) as name:
            root = pathlib.Path(name)
            yield Workspace(root / "scratch", root / "target", root / "verus-target")
    finally:
        signal.signal(signal.SIGTERM, previous)


def load_defects(path: pathlib.Path = DEFECTS_JSON) -> list[dict]:
    data = json.loads(path.read_text())
    return data["defects"]


def apply_replacement(text: str, find: str, replace: str) -> str:
    count = text.count(find)
    if count != 1:
        raise ValueError(f"defect pattern matched {count} times (expected 1): {find!r}")
    return text.replace(find, replace, 1)


def defective_source(crate: pathlib.Path, defect: dict) -> str:
    """The text of the defect's file with the defect in it."""
    path = (crate / defect["file"]).resolve()
    if not path.is_relative_to(crate.resolve()):
        raise ValueError("the defect's file is outside the crate")
    return apply_replacement(path.read_text(), defect["find"], defect["replace"])


def summarize(results: list[dict]) -> dict:
    """Counts over the defects that compile; timeouts over all. Older results lack some of the keys."""
    viable = [r for r in results if r.get("viable", True)]

    def count(*keys: str) -> int:
        return sum(1 for r in viable if any(r.get(key, False) for key in keys))

    return {
        "total": len(viable),
        "viable": len(viable),
        "unviable": len(results) - len(viable),
        "v1": count("v1_detected"),
        "boundaries": count("boundaries_detected"),
        "empirical": count("v1_detected", "boundaries_detected"),
        "v1_with_examples": count("v1_detected", "examples_detected"),
        "formal": count("formal_detected"),
        "v2": count("v2_detected"),
        "v2_missed": len(viable) - count("v2_detected"),
        "timeouts": sum(r.get("timeouts", 0) for r in results),
    }


def copy_crate(crate: pathlib.Path, dest: pathlib.Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for name in ("Cargo.toml", "Cargo.lock"):
        shutil.copyfile(crate / name, dest / name)
    # verification/ holds the specs, the traces and the plan's boundaries.json, which the crate includes
    for name in ("src", "tests", "verification"):
        shutil.copytree(crate / name, dest / name, copy_function=shutil.copyfile)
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


def run_cmd(cmd: list[str], cwd: pathlib.Path, target: pathlib.Path, limit: float = TIME_LIMIT) -> int:
    """The exit code. A command still running at the limit is stopped, with its children, and counts as failed."""
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env_for(target),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        return proc.wait(timeout=limit)
    except subprocess.TimeoutExpired:
        return TIMED_OUT
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


def formal_cmd(module: str) -> list[str]:
    if module == "pricing":
        return ["cargo", "verus", "verify"]
    return ["cargo", "test", "--test", "trace_replay"]


def run_clean_baseline(crate: pathlib.Path, space: Workspace, stage: str) -> dict:
    """The exit code of each suite on the unchanged crate; None for a suite that is absent or not asked for."""
    scratch = space.scratch / "_clean"
    copy_crate(crate, scratch)

    def code(cmd: list[str], target: pathlib.Path) -> int:
        return run_cmd(cmd, scratch, target)

    formal = stage != "v1"
    return {
        "v1": code(V1_ARGS, space.eval_target),
        "boundaries": code(BOUNDARIES_ARGS, space.eval_target) if (crate / BOUNDARIES_TEST).exists() else None,
        "examples": code(EXAMPLES_ARGS, space.eval_target),
        "verus": code(formal_cmd("pricing"), space.verus_target) if formal else None,
        "trace_replay": code(formal_cmd("auth"), space.eval_target) if formal else None,
    }


def score_defect(
    defect: dict, source: str, crate: pathlib.Path, scratch: pathlib.Path, space: Workspace, stage: str
) -> dict:
    copy_crate(crate, scratch)
    (scratch / defect["file"]).write_text(source)

    timeouts = 0

    def fails(cmd: list[str], target: pathlib.Path) -> bool:
        nonlocal timeouts
        code = run_cmd(cmd, scratch, target)
        timeouts += code == TIMED_OUT
        return code != 0

    viable = not fails(BUILD_ARGS, space.eval_target)
    v1 = viable and fails(V1_ARGS, space.eval_target)
    boundaries = viable and (crate / BOUNDARIES_TEST).exists() and fails(BOUNDARIES_ARGS, space.eval_target)
    examples = viable and fails(EXAMPLES_ARGS, space.eval_target)
    formal_target = space.verus_target if defect["module"] == "pricing" else space.eval_target
    formal = viable and stage != "v1" and fails(formal_cmd(defect["module"]), formal_target)
    return {
        "id": defect["id"],
        "module": defect["module"],
        "viable": viable,
        "v1_detected": v1,
        "boundaries_detected": boundaries,
        "examples_detected": examples,
        "formal_detected": formal,
        "v2_detected": v1 or formal,
        "timeouts": timeouts,
        "description": defect["description"],
        "origin": defect["origin"],
    }


def print_result(result: dict) -> None:
    print(
        f"{result['id']} | {result['module']} | viable={result['viable']} | v1={result['v1_detected']} | "
        f"boundaries={result['boundaries_detected']} | examples={result['examples_detected']} | "
        f"formal={result['formal_detected']} | v2={result['v2_detected']} | timeouts={result['timeouts']} | "
        f"{result['description']}",
        flush=True,
    )


def print_summary(summary: dict, clean: dict, errors: int, stage: str) -> None:
    total = summary["viable"]
    formal = "formal layer not run" if stage == "v1" else (
        f"{summary['v2']}/{total} detected by v2 (v1+formal), {summary['v2_missed']} missed"
    )
    print(
        f"defects: {total} viable, {summary['unviable']} unviable, {errors} errors, "
        f"{summary['timeouts']} timeouts"
    )
    print(
        f"eval summary: {summary['v1']}/{total} detected by v1 empirical, "
        f"{summary['boundaries']}/{total} by the plan's boundary cases, "
        f"{summary['empirical']}/{total} by either, "
        f"{summary['v1_with_examples']}/{total} by v1 with the pruned examples restored, {formal}"
    )
    print("clean baseline: " + " ".join(f"{name}={passed}" for name, passed in clean.items()))
    if summary["timeouts"]:
        # A slow machine must not look like a catch, or like a defect that does not compile.
        print(f"score not reliable: {summary['timeouts']} timeouts")


def evaluate(args: argparse.Namespace, space: Workspace) -> int:
    defects = load_defects(args.defects or DEFECTS_JSON)
    codes = run_clean_baseline(args.crate, space, args.stage)
    broken = [
        name + (f" (timed out after {TIME_LIMIT} s)" if code == TIMED_OUT else "")
        for name, code in codes.items() if code
    ]
    if broken:
        sys.exit(
            f"the unchanged crate fails: {', '.join(broken)}. "
            "A failing suite would score as catching every defect, so nothing was scored."
        )

    clean = {f"{name}_pass": None if code is None else True for name, code in codes.items()}
    results = []
    errors = 0
    for number, defect in enumerate(defects, start=1):
        try:
            source = defective_source(args.crate, defect)
        except (OSError, ValueError, KeyError) as exc:
            if not args.counts_only:
                print(f"{defect['id']} | {defect['module']} | UNAPPLICABLE | {exc}", flush=True)
                return 1
            errors += 1
            continue
        name = f"defect-{number}" if args.defects else defect["id"]
        result = score_defect(defect, source, args.crate, space.scratch / name, space, args.stage)
        results.append(result)
        if not args.counts_only:
            print_result(result)

    summary = summarize(results)
    print_summary(summary, clean, errors, args.stage)
    counts_are_the_result = args.defects or args.counts_only
    if errors or summary["timeouts"]:
        return 1
    if summary["unviable"] and not counts_are_the_result:
        # A known defect that does not compile tests nothing, so the total would be wrong.
        print(f"score not complete: {summary['unviable']} known defects do not compile")
        return 1
    if not (args.no_write or args.counts_only or args.defects or args.crate != REFERENCE):
        RESULTS_JSON.write_text(
            json.dumps({"summary": summary, "defects": results, "clean_baseline": clean}, indent=2) + "\n"
        )
    if counts_are_the_result:
        return 0
    return 0 if summary["v2_missed"] == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--stage", choices=["v1", "v2", "all"], default="all")
    parser.add_argument("--no-write", action="store_true", help="do not write the results file")
    parser.add_argument("--defects", type=pathlib.Path, metavar="PATH")
    parser.add_argument("--crate", type=pathlib.Path, metavar="DIR", default=REFERENCE)
    parser.add_argument("--counts-only", action="store_true")
    args = parser.parse_args(argv)
    args.crate = args.crate.resolve()
    if not (args.crate / "Cargo.toml").is_file():
        parser.error("--crate must be a folder with a Cargo.toml, such as another checkout's reference folder")

    workspace = temporary_workspace() if args.defects else contextlib.nullcontext(
        Workspace(SCRATCH_ROOT, EVAL_TARGET, VERUS_TARGET)
    )
    try:
        with workspace as space:
            return evaluate(args, space)
    except Exception as exc:
        if not args.counts_only:
            raise
        # The message and the traceback could quote the defect.
        print(f"stopped by {type(exc).__name__}; --counts-only hides the details", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
