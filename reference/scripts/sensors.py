#!/usr/bin/env python3
"""Deterministic maintainability sensors for ProofLab.

Stdlib-only version of the empirical sensor loop described in
docs/verifying-agent-code-at-scale.md:

- size and complexity limits, layer rules, import cycles and history, for Python and TypeScript: "run" and
  "trends" call the plugin's quality.py with the rules in reference/verification/quality.json;
- measured coverage beside the code changes no test noticed;
- cargo-mutants outcome querying without dumping raw reports into context.
"""

import argparse
import hashlib
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
DEFAULT_ROOT = HERE.parent
sys.path.insert(0, str(DEFAULT_ROOT.parent / "plugins" / "formal-verification" / "scripts"))
import quality  # noqa: E402

DEFAULT_CONFIG = DEFAULT_ROOT / "evaluation" / "sensors-config.json"
DEFAULT_GAP_FIXTURE = DEFAULT_ROOT / "evaluation" / "sensor-fixtures" / "coverage-mutation-gap.json"
DEFAULT_GAP_DATA = DEFAULT_ROOT / "evaluation" / "coverage-gap.json"      # written by test-gap.sh
DEFAULT_MUTATION_OUTCOMES = DEFAULT_ROOT / "evaluation" / "mutants.out" / "outcomes.json"


def load_config(path=None):
    config_path = pathlib.Path(path) if path else DEFAULT_CONFIG
    return json.loads(config_path.read_text())


def gap_report(fixture_path=None, config=None):
    config = config or load_config()
    path = pathlib.Path(fixture_path) if fixture_path else DEFAULT_GAP_DATA
    data = json.loads(path.read_text())
    gap_cfg = config.get("coverage_gap", {})
    min_cov = gap_cfg.get("min_statement_coverage", 0.8)
    min_surv = gap_cfg.get("min_survivors", 1)
    files = []
    flagged = []
    for entry in data.get("files", []):
        gap = (entry["statement_coverage"] or 0) >= min_cov and entry["mutants_survived"] >= min_surv
        row = {
            "file": entry["file"],
            "statementCoverage": entry["statement_coverage"],
            "branchCoverage": entry["branch_coverage"],
            "mutantsTotal": entry["mutants_total"],
            "mutantsSurvived": entry["mutants_survived"],
            "gap": gap,
        }
        files.append(row)
        if gap:
            flagged.append(entry["file"])
    stale = sorted(
        name for name, digest in data.get("source_hashes", {}).items()
        if not (DEFAULT_ROOT / name).is_file()
        or hashlib.sha256((DEFAULT_ROOT / name).read_bytes()).hexdigest() != digest
    )
    return {
        "stale": stale,
        "survivors": data.get("survivors", []),
        "synthetic": bool(data.get("synthetic", False)),
        "thresholds": {"minStatementCoverage": min_cov, "minSurvivors": min_surv},
        "files": files,
        "flagged": flagged,
        "guidance": config.get("guidance", {}).get("coverage-mutation-gap", ""),
    }


def mutation_report(outcomes_path=None, config=None):
    config = config or load_config()
    path = pathlib.Path(outcomes_path) if outcomes_path else DEFAULT_MUTATION_OUTCOMES
    data = json.loads(path.read_text())
    entries = data.get("outcomes", [])
    total = {"tested": 0, "caught": 0, "missed": 0, "timeout": 0, "unviable": 0}
    files = {}
    hotspots = []
    for entry in entries:
        scenario = entry.get("scenario")
        if not isinstance(scenario, dict) or "Mutant" not in scenario:
            continue
        mutant = scenario["Mutant"]
        file = mutant.get("file", "unknown")
        summary = entry.get("summary", "")
        if summary == "CaughtMutant":
            bucket = "caught"
        elif summary == "Unviable":
            bucket = "unviable"
        elif summary == "Timeout":
            bucket = "timeout"
        else:
            bucket = "missed"
        total["tested"] += 1
        total[bucket] += 1
        row = files.setdefault(
            file, {"tested": 0, "caught": 0, "missed": 0, "timeout": 0, "unviable": 0}
        )
        row["tested"] += 1
        row[bucket] += 1
        if bucket == "missed":
            hotspots.append(
                {
                    "file": file,
                    "line": mutant.get("span", {}).get("start", {}).get("line"),
                    "function": mutant.get("function", {}).get("function_name"),
                    "name": mutant.get("name", ""),
                }
            )
    zero = [f for f in config.get("mutation_files", []) if f not in files]
    return {
        "total": total,
        "files": files,
        "missedHotspots": hotspots,
        "zeroMutantFiles": zero,
    }


def cmd_gap(args):
    report = gap_report(args.fixture, load_config(args.config))
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        label = "synthetic fixture" if report["synthetic"] else "coverage data"
        print(f"coverage-mutation gap ({label}): flagged={len(report['flagged'])}/{len(report['files'])}")
        for row in report["files"]:
            mark = "GAP" if row["gap"] else "ok"
            print(
                f"  {row['file']}: statement={row['statementCoverage']} "
                f"branch={row['branchCoverage']} survivors={row['mutantsSurvived']}/{row['mutantsTotal']} {mark}"
            )
        for s in report["survivors"]:
            print(f"    unnoticed: {s['file']}: {s['change']}")
        if report["stale"]:
            print("  changed since it was measured, run test-gap.sh again: " + ", ".join(report["stale"]))
        if report["flagged"] and report["guidance"]:
            print(f"guidance: {report['guidance']}")
    return 0


def cmd_mutation_report(args):
    try:
        report = mutation_report(args.outcomes, load_config(args.config))
    except (OSError, json.JSONDecodeError, ValueError, KeyError) as exc:
        print(f"mutation-report: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        t = report["total"]
        print(
            f"mutation report: tested={t['tested']} caught={t['caught']} missed={t['missed']} "
            f"timeout={t['timeout']} unviable={t['unviable']}"
        )
        for file, row in sorted(report["files"].items()):
            print(
                f"  {file}: tested={row['tested']} caught={row['caught']} missed={row['missed']} "
                f"timeout={row['timeout']} unviable={row['unviable']}"
            )
        for file in report["zeroMutantFiles"]:
            print(f"  {file}: 0 mutants generated (mutator blind spot or no file)")
        for hotspot in report["missedHotspots"]:
            print(
                f"  missed: {hotspot['file']}:{hotspot['line']} {hotspot['function']} — {hotspot['name']}"
            )
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="Deterministic ProofLab maintainability sensors")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("run", help="limits, layers and cycles: quality.py check", add_help=False)
    sub.add_parser("trends", help="run history: quality.py trends", add_help=False)

    gap = sub.add_parser("gap", help="report high-coverage files with surviving mutants")
    gap.add_argument("--fixture", default=None)
    gap.add_argument("--config", default=None)
    gap.add_argument("--json", action="store_true")
    gap.set_defaults(func=cmd_gap)

    mr = sub.add_parser("mutation-report", help="summarize cargo-mutants outcomes")
    mr.add_argument("--outcomes", default=None)
    mr.add_argument("--config", default=None)
    mr.add_argument("--json", action="store_true")
    mr.set_defaults(func=cmd_mutation_report)

    return parser


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["run"]:                          # later options win, so --root and --config still work
        return quality.main(["check", "--root", str(DEFAULT_ROOT), *argv[1:]])
    if argv[:1] == ["trends"]:
        return quality.main(argv)
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
