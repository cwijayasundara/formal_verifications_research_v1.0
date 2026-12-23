"""CLI for the polyglot contract prover."""

import argparse
import json
import sys
from pathlib import Path

from proverlib import py_frontend, ts_bridge
from proverlib.checker import check_functions
from proverlib.ir import REPORT_SCHEMA, Diagnostic


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="proofcheck", description="Agent-friendly contract/VC prover for a pure Python/TypeScript subset")
    parser.add_argument("files", nargs="+", help="verified-subset .py or .ts files")
    parser.add_argument("--unfold", default="", help="comma-separated callee names to unfold (controlled unfolding)")
    parser.add_argument("--cache-dir", default=None, help="declaration cache directory")
    parser.add_argument("--no-cache", action="store_true", help="disable declaration cache")
    parser.add_argument("--json", action="store_true", help="emit deterministic JSON report")
    parser.add_argument("--z3", default=None, help="path to Z3 binary")
    parser.add_argument("--timeout", type=int, default=10, help="timeout in seconds per solver or checker run")
    parser.add_argument("--certify", action="store_true", help="also require an independently checked proof certificate for every obligation (ignores the cache)")
    parser.add_argument("--cert-tools", default=None, help="directory with the pinned cvc5, ethos and rule files (default: .tools/cert)")
    return parser


def _frontend_for(path: Path):
    if path.suffix == ".py":
        return py_frontend.parse_file
    if path.suffix == ".ts":
        return ts_bridge.parse_file
    return None


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    unfold_names = [name.strip() for name in args.unfold.split(",") if name.strip()]
    parsed_modules = []
    diagnostics: list[dict] = []

    for raw_path in args.files:
        path = Path(raw_path)
        if not path.exists():
            print(f"error: file not found: {raw_path}", file=sys.stderr)
            return 2
        frontend = _frontend_for(path)
        if frontend is None:
            print(f"error: unsupported file extension: {raw_path}", file=sys.stderr)
            return 2
        functions, diags = frontend(str(path), raw_path)
        parsed_modules.append((path, functions))
        diagnostics.extend(d.to_dict() if isinstance(d, Diagnostic) else dict(d) for d in diags)

    all_function_names = {fn["name"] for _, functions in parsed_modules for fn in functions}
    for name in unfold_names:
        if name not in all_function_names:
            diagnostics.append(
                {
                    "code": "unknown_unfold",
                    "message": f"cannot unfold unknown function: {name}",
                    "file": "",
                    "line": 0,
                }
            )

    results: list[dict] = []
    for _, functions in parsed_modules:
        file_results, module_diags = check_functions(
            functions,
            [],
            unfold=unfold_names,
            cache_dir=args.cache_dir,
            z3_path=args.z3,
            timeout_s=args.timeout,
            use_cache=not args.no_cache,
            certify=args.certify,
            cert_tools_dir=args.cert_tools,
        )
        results.extend(file_results)
        diagnostics.extend(module_diags)

    results.sort(key=lambda r: (r["file"], r["line"], r["name"]))
    diagnostics.sort(key=lambda d: (d.get("file", ""), d.get("line", 0), d.get("code", ""), d.get("message", "")))

    summary = {
        "proved": sum(1 for r in results if r["status"] == "proved"),
        "counterexample": sum(1 for r in results if r["status"] == "counterexample"),
        "unknown": sum(1 for r in results if r["status"] == "unknown"),
        "error": sum(1 for r in results if r["status"] == "error"),
        "diagnostics": len(diagnostics),
    }

    report = {
        "schema": REPORT_SCHEMA,
        "results": results,
        "diagnostics": diagnostics,
        "summary": summary,
    }

    if args.json:
        sys.stdout.write(json.dumps(report, sort_keys=True, indent=2) + "\n")
    else:
        for result in results:
            line = f"{result['file']}:{result['line']} {result['name']}: {result['status']}"
            if result["certificate_checked"]:
                line += " (certificate-checked)"
            if result.get("counterexample"):
                ce = ", ".join(f"{k}={v}" for k, v in sorted(result["counterexample"].items()))
                line += f" counterexample: {ce}"
            print(line)
            for diag in result.get("diagnostics", []):
                print(f"  {diag['code']}: {diag['message']}")
        for diag in diagnostics:
            loc = f"{diag.get('file', '')}:{diag.get('line', 0)}"
            print(f"{loc} {diag.get('code', '')}: {diag.get('message', '')}")
        print(
            "summary: "
            f"proved={summary['proved']} counterexample={summary['counterexample']} "
            f"unknown={summary['unknown']} error={summary['error']} diagnostics={summary['diagnostics']}"
        )

    ok = (
        bool(results)
        and summary["proved"] == len(results)
        and summary["diagnostics"] == 0
        and all(not r.get("diagnostics") for r in results)
    )
    return 0 if ok else 1
