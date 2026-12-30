#!/usr/bin/env python3
"""Run a verification command and record reproducible evidence JSON."""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import sha256_file, tail, write_json  # noqa: E402
from runners import recognise, run_command, tool_path  # noqa: E402

KINDS = ["oracles", "proof", "model_check", "trace_replay", "mutation"]


def default_track(root: pathlib.Path) -> list[str]:
    """The files the plans list; without a plan that lists any, everything under src/."""
    tracked = []
    for path in sorted((root / "verification").glob("*/PLAN.json")):
        try:
            reqs = json.loads(path.read_text()).get("requirements") or []
        except (json.JSONDecodeError, AttributeError):
            continue
        tracked += [f for r in reqs for f in r.get("files") or [] if (root / f).is_file()]
    src = root / "src"
    if src.exists() and not tracked:
        tracked += [p.relative_to(root).as_posix() for p in src.rglob("*") if p.is_file()]
    # The plan is evidence: editing it after capture makes the evidence stale.
    verification = root / "verification"
    if verification.exists():
        tracked += [p.relative_to(root).as_posix() for p in sorted(verification.glob("*/PLAN.json"))]
    return sorted(set(tracked))


def main() -> int:
    argv = sys.argv[1:]
    if "--" not in argv:
        print("usage: capture_evidence.py --kind KIND --out FILE --root DIR [--track FILE]... -- COMMAND [ARGS...]", file=sys.stderr)
        return 2
    split = argv.index("--")
    options, command = argv[:split], argv[split + 1 :]
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--kind", required=True, choices=KINDS)
    parser.add_argument("--out", required=True)
    parser.add_argument("--track", action="append", default=[])
    parser.add_argument("--timeout", type=float, default=300.0)
    parser.add_argument("--note", default="")
    args = parser.parse_args(options)
    if not command:
        parser.error("missing command after --")

    root = pathlib.Path(args.root).resolve()
    out = pathlib.Path(args.out).resolve()
    tracked = args.track or default_track(root)
    source_hashes = {}
    for rel in tracked:
        path = root / rel
        if path.exists() and path.is_file():
            source_hashes[rel] = sha256_file(path)

    started = time.monotonic()
    exit_code = 0
    stdout = ""
    stderr = ""
    note = args.note
    try:
        exit_code, stdout, stderr, found = run_command(command, root, args.timeout)
        if exit_code == 124 and "TIMEOUT after" in stderr:
            note = (note + " timeout").strip()
    except OSError as exc:
        exit_code = 127
        stderr = str(exc)
        found = recognise(command, stderr, exit_code, root)
    duration = round(time.monotonic() - started, 3)

    data = {
        "kind": args.kind,
        "command": command,
        "root": ".",                                  # evidence is often published: keep local paths out
        "exit_code": exit_code,
        "duration_sec": duration,
        "tool": found["tool"],
        "tool_path": tool_path(command, root),
        "counts": {k: found[k] for k in ("passed", "failed", "skipped")},
        "problem": found["problem"],
        "stdout_tail": tail(stdout.replace(str(root), ".")),
        "stderr_tail": tail(stderr.replace(str(root), ".")),
        "source_hashes": source_hashes,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "note": note,
    }
    write_json(out, data)
    print(f"captured {args.kind} -> {out} (exit {exit_code}, {duration}s)" + (f"; it proves nothing: {found['problem']}" if found["problem"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())