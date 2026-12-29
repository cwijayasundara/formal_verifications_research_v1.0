#!/usr/bin/env python3
"""Run a verification command and record reproducible evidence JSON."""
from __future__ import annotations

import argparse
import datetime
import pathlib
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import sha256_file, tail, write_json  # noqa: E402

KINDS = ["oracles", "proof", "model_check", "trace_replay", "mutation"]


def default_track(root: pathlib.Path) -> list[str]:
    tracked = []
    src = root / "src"
    if src.exists():
        tracked += [p.relative_to(root).as_posix() for p in src.rglob("*") if p.is_file()]
    # The plan is evidence: editing it after capture makes the evidence stale.
    verification = root / "verification"
    if verification.exists():
        tracked += [p.relative_to(root).as_posix() for p in sorted(verification.glob("*/PLAN.json"))]
    return sorted(tracked)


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
        proc = subprocess.run(
            command,
            cwd=root,
            capture_output=True,
            text=True,
            timeout=args.timeout,
        )
        exit_code = proc.returncode
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        exit_code = 124
        stdout = exc.stdout.decode(errors="ignore") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = (exc.stderr.decode(errors="ignore") if isinstance(exc.stderr, bytes) else (exc.stderr or "")) + f"\nTIMEOUT after {args.timeout}s"
        note = (note + " timeout").strip()
    except FileNotFoundError as exc:
        exit_code = 127
        stderr = str(exc)
    duration = round(time.monotonic() - started, 3)

    data = {
        "kind": args.kind,
        "command": command,
        "root": str(root),
        "exit_code": exit_code,
        "duration_sec": duration,
        "stdout_tail": tail(stdout),
        "stderr_tail": tail(stderr),
        "source_hashes": source_hashes,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "note": note,
    }
    write_json(out, data)
    print(f"captured {args.kind} -> {out} (exit {exit_code}, {duration}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
