#!/usr/bin/env python3
"""Deterministic maintainability sensors for ProofLab.

Stdlib-only demonstration of the empirical sensor loop described in
docs/verifying-agent-code-at-scale.md:

- lint thresholds for typical AI shortcomings (file/function size, args,
  cyclomatic complexity) with self-correction guidance and reasoned suppressions;
- dependency/layer rules over Python imports;
- coverage-vs-mutation gap reporting (synthetic fixture);
- cargo-mutants outcome querying without dumping raw reports into context;
- sensor state history and trend diagnostics.

Scope: lint/dependency sensors scan reference/python/prooflab/*.py only.
"""

import argparse
import ast
import hashlib
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
DEFAULT_ROOT = HERE.parent
DEFAULT_CONFIG = DEFAULT_ROOT / "evaluation" / "sensors-config.json"
DEFAULT_GAP_FIXTURE = DEFAULT_ROOT / "evaluation" / "sensor-fixtures" / "coverage-mutation-gap.json"
DEFAULT_GAP_DATA = DEFAULT_ROOT / "evaluation" / "coverage-gap.json"      # written by test-gap.sh
DEFAULT_MUTATION_OUTCOMES = DEFAULT_ROOT / "evaluation" / "mutants.out" / "outcomes.json"

SUPPRESS_RE = re.compile(r"#\s*sensor-suppress:\s*([A-Za-z0-9_-]+)(?:\s*--\s*(.*))?$")
DECISION_NODES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp)


def load_config(path=None):
    config_path = pathlib.Path(path) if path else DEFAULT_CONFIG
    return json.loads(config_path.read_text())


def _rel(path, root):
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def _suppressions(lines):
    out = []
    for index, line in enumerate(lines, start=1):
        if "sensor-suppress:" not in line:
            continue
        stripped = line.rstrip("\n")
        match = SUPPRESS_RE.search(stripped)
        if not match:
            out.append({"line": index, "rule": "", "reason": "", "valid": False, "raw": stripped})
            continue
        rule = match.group(1)
        reason = (match.group(2) or "").strip()
        out.append({"line": index, "rule": rule, "reason": reason, "valid": bool(reason), "raw": stripped})
    return out


def _cyclomatic(node):
    score = 1
    for child in ast.walk(node):
        if isinstance(child, DECISION_NODES):
            score += 1
        elif isinstance(child, ast.BoolOp):
            score += len(child.values) - 1
    return score


def _arg_count(node):
    args = []
    for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
        args.append(arg.arg)
    if args and args[0] in ("self", "cls"):
        args = args[1:]
    count = len(args)
    if node.args.vararg:
        count += 1
    if node.args.kwarg:
        count += 1
    return count


def check_lint(root, config):
    root = pathlib.Path(root)
    pkg = root / "python" / "prooflab"
    thresholds = config["thresholds"]
    guidance = config["guidance"]
    findings = []
    suppressed = []

    files = sorted(pkg.glob("*.py")) if pkg.is_dir() else []
    for path in files:
        rel = _rel(path, root)
        text = path.read_text()
        lines = text.splitlines()
        suppressions = _suppressions(lines)

        for entry in suppressions:
            if not entry["valid"]:
                findings.append(
                    {
                        "rule": "suppress-reason",
                        "file": rel,
                        "line": entry["line"],
                        "symbol": entry["rule"] or "unknown",
                        "value": entry["raw"].strip(),
                        "threshold": "reason required",
                        "guidance": guidance.get("suppress-reason", ""),
                    }
                )

        def apply(rule, line, symbol, value, threshold, scope_suppressible=True):
            guidance_text = guidance.get(rule, "")
            finding = {
                "rule": rule,
                "file": rel,
                "line": line,
                "symbol": symbol,
                "value": value,
                "threshold": threshold,
                "guidance": guidance_text,
            }
            if not scope_suppressible:
                findings.append(finding)
                return
            for entry in suppressions:
                if entry["valid"] and entry["rule"] == rule:
                    suppressed.append({**finding, "reason": entry["reason"]})
                    return
            findings.append(finding)

        line_count = len(lines)
        if line_count > thresholds["max-file-lines"]:
            apply(
                "max-file-lines",
                1,
                path.name,
                line_count,
                thresholds["max-file-lines"],
            )

        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            apply("syntax-error", exc.lineno or 1, path.name, str(exc), "valid Python")
            continue

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            fn_name = node.name
            fn_lines = node.end_lineno - node.lineno + 1
            args = _arg_count(node)
            cc = _cyclomatic(node)

            def fn_suppressions_allowed(rule):
                # Function-scoped rules: suppression must be on or before def line,
                # on the def line, or inside the body.
                for entry in suppressions:
                    if entry["valid"] and entry["rule"] == rule:
                        if node.lineno - 1 <= entry["line"] <= node.end_lineno:
                            return True
                return False

            def emit(rule, value, threshold):
                guidance_text = guidance.get(rule, "")
                finding = {
                    "rule": rule,
                    "file": rel,
                    "line": node.lineno,
                    "symbol": fn_name,
                    "value": value,
                    "threshold": threshold,
                    "guidance": guidance_text,
                }
                if fn_suppressions_allowed(rule):
                    reason = next(
                        entry["reason"]
                        for entry in suppressions
                        if entry["valid"]
                        and entry["rule"] == rule
                        and node.lineno - 1 <= entry["line"] <= node.end_lineno
                    )
                    suppressed.append({**finding, "reason": reason})
                else:
                    findings.append(finding)

            if fn_lines > thresholds["max-function-lines"]:
                emit("max-function-lines", fn_lines, thresholds["max-function-lines"])
            if args > thresholds["max-args"]:
                emit("max-args", args, thresholds["max-args"])
            if cc > thresholds["max-cyclomatic"]:
                emit("max-cyclomatic", cc, thresholds["max-cyclomatic"])

    return {
        "status": "fail" if findings else "pass",
        "findings": findings,
        "suppressed": suppressed,
        "thresholds": thresholds,
    }


def check_dependencies(root, config):
    root = pathlib.Path(root)
    pkg = root / "python" / "prooflab"
    rules = config.get("dependency_rules", [])
    findings = []
    seen = set()
    files = sorted(pkg.glob("*.py")) if pkg.is_dir() else []
    for path in files:
        rel = _rel(path, root)
        try:
            tree = ast.parse(path.read_text())
        except SyntaxError:
            continue
        imports = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append((node.lineno, alias.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    continue
                if node.module:
                    imports.append((node.lineno, node.module))
        for line, imported in imports:
            for rule in rules:
                if path.name not in rule.get("from", []):
                    continue
                for forbidden in rule.get("forbid", []):
                    if imported == forbidden or imported.startswith(forbidden + "."):
                        key = (rel, line, imported, rule["name"])
                        if key in seen:
                            continue
                        seen.add(key)
                        findings.append(
                            {
                                "rule": rule["name"],
                                "file": rel,
                                "line": line,
                                "imported": imported,
                                "guidance": rule.get("guidance", config["guidance"].get("dependency-rules", "")),
                            }
                        )
    return {"status": "fail" if findings else "pass", "findings": findings}


def _delta(previous, current):
    if previous is None:
        return "none"
    worse = any(previous.get(k) == "pass" and current.get(k) == "fail" for k in current)
    better = any(previous.get(k) == "fail" and current.get(k) == "pass" for k in current)
    if worse:
        return "worse"
    if better:
        return "better"
    return "same"


def _read_history(path):
    path = pathlib.Path(path)
    entries = []
    if not path.exists():
        return entries
    for line_no, raw in enumerate(path.read_text().splitlines(), start=1):
        if not raw.strip():
            continue
        entry = json.loads(raw)
        if not isinstance(entry, dict) or "run" not in entry or "states" not in entry:
            raise ValueError(f"invalid history entry at line {line_no}")
        entries.append(entry)
    return entries


def append_history(path, states):
    path = pathlib.Path(path)
    entries = _read_history(path)
    previous = entries[-1]["states"] if entries else None
    run = (entries[-1]["run"] + 1) if entries else 1
    entry = {"run": run, "states": dict(states)}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
    return {"run": run, "previous": previous, "delta": _delta(previous, states)}


def run_sensors(root, config, history_path=None):
    root = pathlib.Path(root)
    lint = check_lint(root, config)
    deps = check_dependencies(root, config)
    states = {"lint": lint["status"], "dependencies": deps["status"]}
    suppressions = len(lint["suppressed"])
    if history_path:
        snap = append_history(history_path, states)
        snapshot = {"previous": snap["previous"], "delta": snap["delta"]}
        run = snap["run"]
    else:
        snapshot = {"previous": None, "delta": "none"}
        run = None
    return {
        "sensors": {"lint": lint, "dependencies": deps},
        "snapshot": snapshot,
        "run": run,
        "suppressions": suppressions,
    }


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


def trends(history_path):
    entries = _read_history(history_path)
    names = sorted({name for entry in entries for name in entry["states"]})
    summary = {}
    for name in names:
        runs = [entry["states"].get(name) for entry in entries]
        failures = sum(1 for state in runs if state == "fail")
        rate = failures / len(runs) if runs else 0.0
        flags = []
        if runs and failures == 0:
            flags.append("never failed: candidate to prune")
        if runs and rate >= 0.5:
            flags.append("frequently failing: improve guide or rule")
        summary[name] = {
            "runs": len(runs),
            "failures": failures,
            "failRate": round(rate, 6),
            "flags": flags,
        }
    return {"runs": len(entries), "sensors": summary}


def _print_findings(entries):
    for finding in entries:
        print(
            f"  {finding['rule']} {finding['file']}:{finding['line']} "
            f"{finding.get('symbol', finding.get('imported', ''))} "
            f"value={finding.get('value', '')} threshold={finding.get('threshold', '')}"
        )
        if finding.get("guidance"):
            print(f"    guidance: {finding['guidance']}")


def cmd_run(args):
    config = load_config(args.config)
    result = run_sensors(args.root, config, args.history)
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        lint = result["sensors"]["lint"]
        deps = result["sensors"]["dependencies"]
        print(f"sensors: lint={lint['status']} dependencies={deps['status']}")
        print(f"suppressed: {result['suppressions']}")
        print(f"snapshot: run={result['run']} delta={result['snapshot']['delta']}")
        if lint["findings"]:
            print("lint findings:")
            _print_findings(lint["findings"])
        if lint["suppressed"]:
            print("visible suppressions:")
            _print_findings(lint["suppressed"])
        if deps["findings"]:
            print("dependency findings:")
            _print_findings(deps["findings"])
    return 1 if any(s["status"] == "fail" for s in result["sensors"].values()) else 0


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


def cmd_trends(args):
    summary = trends(args.history)
    if args.json:
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        print(f"history runs: {summary['runs']}")
        for name, data in summary["sensors"].items():
            flags = "; ".join(data["flags"]) or "ok"
            print(f"  {name}: runs={data['runs']} failures={data['failures']} failRate={data['failRate']} {flags}")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="Deterministic ProofLab maintainability sensors")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run lint thresholds and dependency rules")
    run.add_argument("--root", default=str(DEFAULT_ROOT))
    run.add_argument("--config", default=None)
    run.add_argument("--json", action="store_true")
    run.add_argument("--history", default=None)
    run.set_defaults(func=cmd_run)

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

    tr = sub.add_parser("trends", help="summarize sensor state history")
    tr.add_argument("--history", required=True)
    tr.add_argument("--json", action="store_true")
    tr.set_defaults(func=cmd_trends)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
