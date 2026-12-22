"""CLI: replay a deterministic DST scenario (`python3 -m prooflab.dst_replay`)."""

import argparse
import sys

from prooflab.dst import run_seed, run_sweep


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--steps", type=int, default=100)
    parser.add_argument("--sweep", nargs=2, type=int, metavar=("START", "COUNT"))
    args = parser.parse_args()

    if args.sweep is not None:
        start, count = args.sweep
        r = run_sweep(start, count, args.steps)
        print(
            f"dst-sweep seeds={r.seeds} steps={r.steps_per_seed} "
            f"write_failures={r.write_failures} reloads={r.reloads} "
            f"violations={len(r.violations)}"
        )
        for seed, violation in r.violations:
            print(f"violation seed={seed}: {violation}", file=sys.stderr)
        return 1 if r.violations else 0

    r = run_seed(args.seed, args.steps)
    print(
        f"dst-replay seed={r.seed} steps={r.steps} "
        f"trace_hash={r.trace_hash:016x} final_digest={r.final_digest:016x} "
        f"write_failures={r.write_failures} reloads={r.reloads} "
        f"violations={len(r.violations)}"
    )
    for violation in r.violations:
        print(f"violation seed={args.seed}: {violation}", file=sys.stderr)
    return 1 if r.violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
