#!/usr/bin/env python3
"""Which well-covered files have tests that check too little? (Python and TypeScript)

Coverage says a line ran, not that anyone looked at the result. This runs the project's tests once to
measure line coverage, then again on copies of the code with one small change each. A change no test
notices is a survivor. High coverage with survivors is the gap to close.

  test_gap.py --root . --file src/cart.py --file src/cart.ts \
      --tests "python3 -m unittest discover -s tests" --tests "node --test tests/cart.test.ts"

Changes are the ones prove.py uses: comparisons, arithmetic, and/or, and whole numbers. A survivor may be
an equivalent change, so read it before writing a test. Standard library only. Node 22.18+ for TypeScript.
Python coverage is read through PYTHONPATH, so a test command must not overwrite that variable.

Before pruning tests, save a report with --out. After pruning, pass it as --baseline with a different --out.
A LOST line is the signal that a catch was lost: a new survivor, or a line or file the tests no longer run.
Exit 1 alone is not, since a file no test loads, --fail-on-gap and failing tests give it too. Exit 2 means
the two runs cannot be compared. With the same source, --max-mutants and run lines, the same changes are
tried, also above --max-mutants. Tests that run new lines can change which ones are sampled there.
"""
from __future__ import annotations

import argparse
import ast
import collections
import concurrent.futures
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

import prove
from common import NEXT_START, CopyError, copy_env, escaped, hidden_module, run_bounded, sha256_file, tail, workspace_copy, write_json

TRACER = NEXT_START + '''
import atexit, json, os, sys, threading
_want, _hit, _called = set(json.loads(os.environ["FV_GAP_FILES"])), {}, {}
def _line(frame, event, arg):
    if event == "line":
        _hit[frame.f_code.co_filename].add(frame.f_lineno)
    return _line
_real = {}
def _call(frame, event, arg):
    name = frame.f_code.co_filename
    if name not in _real:
        _real[name] = os.path.realpath(name)
    if _real[name] not in _want:
        return None
    _hit.setdefault(name, set()).add(frame.f_lineno)
    _called.setdefault(name, set()).add((frame.f_code.co_firstlineno, frame.f_code.co_name))
    return _line
def _save():
    sys.settrace(None)
    if _hit:
        with open(os.path.join(os.environ["FV_GAP_OUT"], "py-%d.json" % os.getpid()), "w") as f:
            json.dump({_real[k]: [sorted(v), sorted(_called.get(k, ()))] for k, v in _hit.items()}, f)
atexit.register(_save)
threading.settrace(_call)
sys.settrace(_call)
'''


def py_defs(text: str) -> list[dict]:
    """Every function and lambda that does something: where it is, its name, and how Python calls it at run time."""
    out = []

    def walk(node, prefix):
        for child in ast.iter_child_nodes(node):
            inside = prefix
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                inside = f"{prefix}{child.name}."
                real = [s for s in child.body if not isinstance(s, ast.Pass) and not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
                if real:
                    first = min([child.lineno] + [d.lineno for d in child.decorator_list])
                    out.append({"line": first, "end": child.end_lineno, "name": prefix + child.name, "code": child.name, "node": child})
            elif isinstance(child, ast.ClassDef):
                inside = f"{prefix}{child.name}."
            elif isinstance(child, ast.Lambda):
                named = isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                out.append({"line": child.lineno, "end": child.end_lineno, "name": prefix + node.targets[0].id if named else "", "code": "<lambda>", "node": child})
            walk(child, inside)
    walk(ast.parse(text), "")
    return out


# --- line coverage --------------------------------------------------------------------------

def py_statements(text: str) -> list[range]:
    """The lines of each statement; for a compound one, only its header."""
    out = []
    for node in ast.walk(ast.parse(text)):
        if not isinstance(node, ast.stmt) or isinstance(node, (ast.Global, ast.Nonlocal)):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue                                 # a docstring runs no line of its own
        first = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
        body = getattr(node, "body", None)
        last = max(node.lineno, body[0].lineno - 1) if isinstance(body, list) and body else node.end_lineno
        out.append(range(first, last + 1))
    return out


def ts_spans(text: str) -> list[tuple[int, int]]:
    """Top-level blocks that hold code: functions, classes and objects, not types or imports."""
    mask, out, depth, start, since = prove.code_mask(text), [], 0, 0, 0
    for i, ch in enumerate(mask):
        if ch in "{([":
            if depth == 0 and ch == "{":
                start = i
            depth += 1
        elif ch in "})]":
            depth -= 1
            if depth == 0 and ch == "}":
                head = mask[since:start]
                if not re.search(r"^\s*(?:export\s+)?(?:declare\s+)?(?:interface|type|enum|import|export\s*$)\b|^\s*export\s*$", head) \
                        and not head.rstrip().endswith((":", "|", "&", "<")):
                    out.append((start, i + 1))
                    since = i + 1
                elif not head.rstrip().endswith((":", "|", "&", "<")):
                    since = i + 1
        elif ch == ";" and depth == 0:
            since = i + 1
    return out


def ts_lines(text: str) -> list[range]:
    """Code lines inside those blocks. A line of only brackets runs nothing."""
    mask, out = prove.code_mask(text), []
    for a, b in ts_spans(text):
        line = text.count("\n", 0, a) + 1
        for piece in mask[a:b].split("\n"):
            if re.search(r"[\w]", piece) and not re.fullmatch(r"[\s})\];,]*(?:else)?[\s{(\[]*", piece):
                out.append(range(line, line + 1))
            line += 1
    return out


def v8_lines(text: str, functions: list[dict]) -> set[int]:
    """Lines that ran, from V8's nested ranges. Node strips types in place, so offsets match the source."""
    ran = bytearray(b"\x01") * len(text)
    for r in sorted((r for f in functions for r in f["ranges"]), key=lambda r: (r["startOffset"], -r["endOffset"])):
        a, b = max(0, r["startOffset"]), min(len(text), r["endOffset"])
        ran[a:b] = (b"\x01" if r["count"] else b"\x00") * (b - a)
    mask, lines, line = prove.code_mask(text), set(), 1
    for i, ch in enumerate(mask):
        if ch == "\n":
            line += 1
        elif ran[i] and (ch.isalnum() or ch == "_"):
            lines.add(line)
    return lines


def coverage(root: pathlib.Path, work: pathlib.Path, files: list[str], commands: list[str], timeout: float,
             functions: dict[str, list[dict]] | None = None) -> dict[str, set[int] | None]:
    """The lines of each file that the tests ran; None when nothing loaded it.

    functions, when given, is filled with the functions of each loaded file: line, end, name (empty without one) and called.
    """
    calls: dict[str, set] = {}
    seen: dict[str, dict] = {}
    real = {os.path.realpath(work / f): f for f in files}
    hits: dict[str, set[int] | None] = {f: None for f in files}
    with tempfile.TemporaryDirectory() as td:
        (pathlib.Path(td) / "site").mkdir()
        (pathlib.Path(td) / "site" / "sitecustomize.py").write_text(TRACER)
        env = copy_env(root, work)
        env = {**env, "FV_GAP_FILES": json.dumps([p for p, f in real.items() if f.endswith(".py")]), "FV_GAP_OUT": td,
               "PYTHONPATH": os.pathsep.join([td + "/site", env["PYTHONPATH"]]),
               "NODE_V8_COVERAGE": td + "/v8", "PYTHONDONTWRITEBYTECODE": "1"}
        for command in commands:
            code, out, err = run_bounded(["bash", "-c", command], cwd=work, env=env, timeout=timeout)
            if code != 0:
                raise SystemExit(f"the tests must pass before their gaps can be measured: {command} exited {code}\n{tail(out + err, 1500)}\n{hidden_module(env)}".rstrip())
        if escaped(work):
            raise SystemExit(f"cannot measure the tests: {escaped(work)}")
        for path in pathlib.Path(td).glob("py-*.json"):
            for name, (lines, called) in json.loads(path.read_text()).items():
                hits[real[name]] = (hits[real[name]] or set()) | set(lines)
                calls.setdefault(real[name], set()).update(map(tuple, called))
        for path in pathlib.Path(td, "v8").glob("*.json"):
            for script in json.loads(path.read_text()).get("result", []):
                rel = real.get(os.path.realpath(re.sub(r"^file://", "", script["url"])))
                if rel and rel.endswith(".ts"):
                    text = (work / rel).read_text()
                    hits[rel] = (hits[rel] or set()) | v8_lines(text, script["functions"])
                    for f in script["functions"]:
                        a, b = f["ranges"][0]["startOffset"], f["ranges"][0]["endOffset"]
                        if (f["functionName"] or a > 0) and not f["functionName"].startswith("<"):       # the first is the whole file
                            old = seen.setdefault(rel, {}).get((a, b), {"called": False})
                            seen[rel][a, b] = {"line": text.count("\n", 0, a) + 1, "end": text.count("\n", 0, b) + 1, "name": f["functionName"], "span": (a, b),
                                               "called": old["called"] or f["ranges"][0]["count"] > 0}
        if functions is not None:
            for rel in (f for f in files if hits[f] is not None):
                functions[rel] = [seen[rel][k] for k in sorted(seen.get(rel, {}))] if rel.endswith(".ts") else \
                    [{**d, "called": (d["line"], d["code"]) in calls.get(rel, ())} for d in py_defs((work / rel).read_text())]
    return hits


# --- small changes ----------------------------------------------------------------------------

def spec_only(text: str) -> set[str]:
    """@Pure functions that only contracts call. They exist for the proof, so no test can notice a change in them."""
    functions, used = prove.py_functions(text), set()

    def calls(node, owner):
        if isinstance(node, ast.Call):
            if getattr(node.func, "id", None) in prove.PY_CONTRACT_CALLS:
                return
            if getattr(node.func, "id", None) not in (None, owner):
                used.add(node.func.id)
        for child in ast.iter_child_nodes(node):
            calls(child, owner)
    for name, f in functions.items():
        for stmt in f["node"].body:
            calls(stmt, name)
    pure = {n for n, f in functions.items() if any(getattr(d, "id", None) == "Pure" for d in f["node"].decorator_list)}
    contracts = {c.func.id for f in functions.values() for s in f["node"].body for k in ast.walk(s) if isinstance(k, ast.Call)
                 and getattr(k.func, "id", None) in prove.PY_CONTRACT_CALLS for c in ast.walk(k)
                 if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
    return (pure & contracts) - used


def changes(text: str, rel: str, ran: set[int] | None, limit: int) -> list[tuple[int, int, str, str, int]]:
    if rel.endswith(".py"):
        found = prove._py_mutants(text, set(prove.py_functions(text)) - spec_only(text))
    else:
        found = prove.ts_swaps(text, prove.code_mask(text), ts_spans(text), "")
    # A change on a line no test runs cannot be noticed; lines_not_run already reports it.
    found = sorted(c for c in set(found) if ran and c[4] in ran)
    return found if len(found) <= limit else [found[i * len(found) // limit] for i in range(limit)]


def viable(path: pathlib.Path) -> bool:
    """Does the changed file still parse? One that does not would fail every test and prove nothing."""
    if path.suffix == ".py":
        try:
            compile(path.read_text(), str(path), "exec")
            return True
        except SyntaxError:
            return False
    parse = "require('node:module').stripTypeScriptTypes(require('node:fs').readFileSync(process.argv[1], 'utf8'))"
    done = subprocess.run(["node", "--no-warnings", "-e", parse, str(path)], capture_output=True, text=True, timeout=60)
    if done.returncode != 0 and "ERR_INVALID_TYPESCRIPT_SYNTAX" not in done.stderr:
        raise SystemExit("cannot check TypeScript syntax (Node 22.18 or newer is needed): " + tail(done.stderr, 400))
    return done.returncode == 0


def try_change(root: pathlib.Path, rel: str, change: tuple, commands: list[str], timeout: float) -> dict:
    start, end, new, symbol, line = change
    with workspace_copy(root) as work:
        text = (work / rel).read_text()
        where = f"{symbol}, " if symbol else ""
        entry = {"file": rel, "line": line, "change": f"{where}line {line}: {text[start:end]} becomes {new}",
                 "source": text.splitlines()[line - 1].strip()[:120]}
        (work / rel).write_text(text[:start] + new + text[end:])
        if not viable(work / rel):
            return {**entry, "status": "unviable"}
        for command in commands:
            code, _, _ = run_bounded(["bash", "-c", command], cwd=work, env={**copy_env(root, work), "PYTHONDONTWRITEBYTECODE": "1"}, timeout=timeout)
            if escaped(work):
                raise SystemExit(f"cannot measure the tests: {escaped(work)}")
            if code != 0:
                return {**entry, "status": "timeout" if code == 124 else "caught"}
    return {**entry, "status": "survived"}


def measure(root: pathlib.Path, files: list[str], commands: list[str], limit: int = 40, jobs: int = 4, timeout: float = 300.0,
            min_coverage: float = 0.8) -> dict:
    try:
        with workspace_copy(root) as work:
            hits = coverage(root, work, files, commands, timeout)
    except CopyError as exc:
        raise SystemExit(f"cannot measure the tests: {exc}") from None
    rows, survivors = [], []
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        for rel in files:
            text = (root / rel).read_text()
            parts = py_statements(text) if rel.endswith(".py") else ts_lines(text)
            ran = hits[rel]
            share = None if ran is None else 1.0 if not parts else sum(bool(ran & set(p)) for p in parts) / len(parts)
            missed = [] if ran is None else sorted({p[0] for p in parts if not ran & set(p)})
            tried = list(pool.map(lambda c: try_change(root, rel, c, commands, timeout), changes(text, rel, ran, limit)))
            count = {s: sum(t["status"] == s for t in tried) for s in ("caught", "timeout", "survived", "unviable")}
            survivors += [t for t in tried if t["status"] == "survived"]
            rows.append({"file": rel, "commands": commands, "statement_coverage": None if share is None else round(share, 4), "branch_coverage": None,
                         "lines_not_run": missed,
                         "lines_run": sorted(n for n in ran or () if n > 0), "mutants_total": len(tried) - count["unviable"], "mutants_survived": count["survived"],
                         "mutants_timeout": count["timeout"], "mutants_unviable": count["unviable"],
                         "gap": share is not None and share >= min_coverage and count["survived"] > 0})
    return {"schema": "test-gap/v1", "synthetic": False, "commands": commands, "min_statement_coverage": min_coverage,
            "max_mutants_per_file": limit, "files": rows, "survivors": survivors,
            "source_hashes": {f: sha256_file(root / f) for f in files}}


# --- comparison with a saved report -----------------------------------------------------------

def losses(before: dict, after: dict) -> list[dict]:
    """Survivors in `after` that are not in `before`, matched on file, line and change, and counted."""
    known = collections.Counter((s["file"], s["line"], s["change"]) for s in before["survivors"])
    new = []
    for s in after["survivors"]:
        key = (s["file"], s["line"], s["change"])
        if known[key]:
            known[key] -= 1
        else:
            new.append(s)
    return new


def unrun(before: dict, after: dict) -> list[str]:
    """What the tests ran before and no longer run. No change is tried there, so losses() cannot see it."""
    saved, out = {r["file"]: r for r in before["files"]}, []
    for row in after["files"]:
        old = saved[row["file"]]
        if row["statement_coverage"] is None and old["statement_coverage"] is not None:
            out.append(f"{row['file']}: no test loads the file any more")
            continue
        out += [f"{row['file']}: line {n} is no longer run by any test"
                for n in sorted(set(old["lines_run"]) - set(row["lines_run"]))]
    return out


def read_baseline(path: pathlib.Path) -> dict:
    """A saved report, with every field the comparison reads; ValueError says what is wrong."""
    try:
        report = json.loads(path.read_text())
    except (OSError, ValueError) as e:
        raise ValueError(f"cannot read the baseline {path}: {e}") from None
    try:
        ok = (report["schema"] == "test-gap/v1" and isinstance(report["source_hashes"], dict)
              and isinstance(report["max_mutants_per_file"], int)
              and all(isinstance(s["file"], str) and isinstance(s["line"], int) and isinstance(s["change"], str)
                      for s in report["survivors"])
              and all(isinstance(r["statement_coverage"], (int, float, type(None)))
                      and all(isinstance(n, int) for n in r.get("lines_run", [])) for r in report["files"])
              and {r["file"] for r in report["files"]} == set(report["source_hashes"]))
    except (KeyError, TypeError):
        ok = False
    if not ok:
        raise ValueError(f"the baseline {path} is not a test_gap report")
    if any("lines_run" not in r for r in report["files"]):
        raise ValueError(f"the baseline {path} does not record which lines ran; measure the baseline again")
    return report


def differences(before: dict, after: dict) -> list[str]:
    """Why the survivors of two reports cannot be compared."""
    old, new = before["source_hashes"], after["source_hashes"]
    out = [f"{f} changed" for f in sorted(set(old) & set(new)) if old[f] != new[f]]
    out += [f"{f} is in only one of the two runs" for f in sorted(set(old) ^ set(new))]
    if before["max_mutants_per_file"] != after["max_mutants_per_file"]:
        out.append("--max-mutants differs")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=".")
    parser.add_argument("--file", action="append", required=True, help="source file to examine; repeatable")
    parser.add_argument("--tests", action="append", required=True, help="test command, run from the root; repeatable")
    parser.add_argument("--max-mutants", type=int, default=40, help="per file, spread over the file")
    parser.add_argument("--min-coverage", type=float, default=0.8)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=300.0, help="seconds per test command")
    parser.add_argument("--out")
    parser.add_argument("--fail-on-gap", action="store_true")
    parser.add_argument("--baseline", metavar="REPORT", help="report saved before a prune; exit 1 if a catch was lost")
    args = parser.parse_args()
    root = pathlib.Path(args.root).resolve()
    bad = [f for f in args.file if not f.endswith((".py", ".ts")) or not (root / f).is_file()]
    if bad:
        print("not a Python or TypeScript file under the root: " + ", ".join(bad), file=sys.stderr)
        return 2
    baseline = None
    if args.baseline:
        if args.out and pathlib.Path(args.out).resolve() == pathlib.Path(args.baseline).resolve():
            print("--out would overwrite the baseline; give it another path", file=sys.stderr)
            return 2
        try:
            baseline = read_baseline(pathlib.Path(args.baseline))
        except ValueError as e:
            print(e, file=sys.stderr)
            return 2
    report = measure(root, args.file, args.tests, args.max_mutants, args.jobs, args.timeout, args.min_coverage)
    if args.out:
        write_json(pathlib.Path(args.out), report)
    for row in report["files"]:
        cover = "not loaded by the tests" if row["statement_coverage"] is None else f"{row['statement_coverage']:.0%} of lines run"
        print(f"{'GAP' if row['gap'] else 'ok '} {row['file']}: {cover}, {row['mutants_survived']} of {row['mutants_total']} changes unnoticed")
    for s in report["survivors"]:
        print(f"  {s['file']}: {s['change']}   | {s['source']}")
    if report["survivors"]:
        print("For each survivor, add a test that would notice it, or note why the change makes no difference.")
    lost = []
    if baseline:
        why = differences(baseline, report)
        if why:
            print("cannot compare with the baseline, measure the baseline again: " + "; ".join(why), file=sys.stderr)
            return 2
        lost = [f"{s['file']}: {s['change']}   | {s.get('source', '')}" for s in losses(baseline, report)] + unrun(baseline, report)
        for line in lost:
            print("LOST " + line)
        if not lost:
            print("Nothing lost since the baseline.")
    unmeasured = [r["file"] for r in report["files"] if r["statement_coverage"] is None]
    if lost:
        return 1
    return 1 if unmeasured or (args.fail_on_gap and any(r["gap"] for r in report["files"])) else 0


if __name__ == "__main__":
    sys.exit(main())
