#!/usr/bin/env python3
"""Print certificate sizes and wall times for the pricing examples as JSON.

Run from the repository root after prover/scripts/fetch-cert-tools.sh:
    python3 prover/scripts/measure-certificates.py [--runs 10]
"""

import argparse
import json
import platform
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

PROVER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROVER))

from proverlib import py_frontend, ts_bridge  # noqa: E402
from proverlib.certificate import certify_query, load_tools  # noqa: E402
from proverlib.smt import build_query, call_obligations  # noqa: E402

EXAMPLES = {
    "python": (py_frontend.parse_file, PROVER / "examples" / "python" / "pricing.py"),
    "typescript": (ts_bridge.parse_file, PROVER / "examples" / "ts" / "pricing.ts"),
}


def measure_proofs(parse, path: Path) -> list[dict]:
    tools = load_tools()
    functions, _ = parse(str(path), path.name)
    by_name = {f["name"]: f for f in functions}
    rows = []
    for fn in functions:
        for obligation in [*call_obligations(fn, by_name), None]:
            query = build_query(fn, by_name, set(), obligation).script
            proof = certify_query(query, tools, 10)  # raises unless Ethos says `correct`
            rules = re.findall(r"^\(step.* :rule ([^ )]+)", proof, re.M)
            rows.append(
                {
                    "function": fn["name"],
                    "obligation": f"call {obligation.callee}" if obligation else "postcondition",
                    "query_bytes": len(query),
                    "proof_bytes": len(proof),
                    "steps": len(rules),
                    "distinct_rules": len(set(rules)),
                    "multiplication_rules": sorted({r for r in rules if r.startswith("arith_mult")}),
                    "trust_steps": rules.count("trust"),
                }
            )
    return rows


def measure_times(path: Path, runs: int) -> dict:
    samples: dict[str, list[float]] = {"--no-cache": [], "--certify": []}
    for _ in range(runs):
        for flag, values in samples.items():  # interleaved, so drift affects both
            start = time.perf_counter()
            subprocess.run([sys.executable, str(PROVER / "proofcheck.py"), str(path), flag], check=True, capture_output=True)
            values.append(time.perf_counter() - start)
    return {
        flag: {"median_s": round(statistics.median(v), 3), "min_s": round(min(v), 3), "max_s": round(max(v), 3)}
        for flag, v in samples.items()
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=10)
    runs = parser.parse_args().runs
    report = {"machine": platform.platform(), "python": platform.python_version(), "runs": runs, "languages": {}}
    for language, (parse, path) in EXAMPLES.items():
        report["languages"][language] = {"obligations": measure_proofs(parse, path), "wall_time": measure_times(path, runs)}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
