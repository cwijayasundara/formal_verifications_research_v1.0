"""CLI: run the deterministic boundary fuzzer (`python3 -m prooflab.fuzz_boundary`)."""

import argparse
import sys

from prooflab.fuzz import run_boundary_fuzz


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--iterations", type=int, default=10_000)
    args = parser.parse_args()

    report = run_boundary_fuzz(args.seed, args.iterations)
    print(
        f"fuzz-boundary seed={report.seed} iterations={report.iterations} "
        f"failures={len(report.failures)}"
    )
    for failure in report.failures:
        print(
            f'failure iteration={failure.iteration} invariant="{failure.invariant}" '
            f"input={failure.input!r}"
        )
    return 1 if report.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
