#!/usr/bin/env python3
"""Code-quality checks for Python and TypeScript: size and complexity limits, layer rules and import cycles.

Agents tend to grow files and functions, and to import across layers. These checks are fast, give the
same answer every time and tell the agent how to fix what they find. They say nothing about whether
the code is correct.

  quality.py check                  limits, layers and cycles; exits 1 on a finding
  quality.py check --since main     fail only on what is new or worse since this branch left main
  quality.py check --history FILE   also append this run, for trends
  quality.py trends --history FILE  what keeps failing, what never fails, and which way the sizes go

A project sets its rules in verification/quality.json; every key is optional:
  {"include": ["src/*"], "exclude": ["*/generated/*"], "cycles": true,
   "limits": {"max-file-lines": 400, "max-function-lines": 80, "max-args": 6, "max-cyclomatic": 15},
   "layers": [{"name": "core-stays-pure", "from": ["src/core/*"], "forbid": ["src/web/*", "requests"], "why": "..."}]}
In a pattern, * also matches "/". "forbid" matches the imported file, or the imported name when it is
not a file of the project. With --since, the rules are read from that commit when it has them, so a
change cannot loosen the rules that judge it.

An exception goes on the function's first lines, or alone on the line above, and stays visible in the report:
  # sensor-suppress: max-args -- mirrors the wire format      (// in TypeScript)

TypeScript is read by a small scanner, not the compiler: .tsx, .js and path aliases are not covered. Files in
dependency folders (vendor, venv, node_modules) are left out; the report says how many.
"""
from __future__ import annotations

import argparse
import ast
import fnmatch
import io
import json
import os
import pathlib
import posixpath
import re
import subprocess
import sys
import tarfile
import tokenize

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import DEPENDENCIES  # noqa: E402
from ts_scan import read_typescript  # noqa: E402

CONFIG = "verification/quality.json"
SOURCES = (".py", ".ts", ".mts", ".cts")
UNREAD = (".tsx", ".jsx", ".js", ".mjs", ".cjs")
LIMITS = {"max-file-lines": 400, "max-function-lines": 80, "max-args": 6, "max-cyclomatic": 15}
EXCLUDE = ["*.d.ts", "*.d.mts", "*.d.cts", "tests/*", "*/tests/*", "test/*", "*/test/*", "*__tests__/*",
           "test_*.py", "*/test_*.py", "*_test.py", "*.test.*", "*.spec.*"]
GUIDANCE = {
    "max-file-lines": "Split this file by responsibility.",
    "max-function-lines": "Move one clear job into its own function.",
    "max-args": "Group arguments that belong together into one object, or drop those that callers never vary.",
    "max-cyclomatic": "Return early, or move a branch into its own function.",
    "import-cycle": "Move what these files share into a file that imports none of them.",
    "syntax-error": "This file does not parse, so nothing in it was checked.",
    "suppress-reason": "Say why: sensor-suppress: <rule> -- <reason>.",
}
SUPPRESS = re.compile(r"sensor-suppress:\s*([\w-]*)(?:\s*--\s*(.*?))?\s*(?:\*/)?\s*$")


class CannotRun(Exception):
    """The check could not do its job. Never report that as a pass."""


# --- reading Python ---------------------------------------------------------------------------

BRANCHES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp, ast.match_case) if hasattr(ast, "match_case") \
    else (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.IfExp)


def types_only(node: ast.If) -> list:
    """The branch of "if TYPE_CHECKING" that never runs."""
    test, flip = node.test, False
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        test, flip = test.operand, True
    if getattr(test, "id", None) == "TYPE_CHECKING" or getattr(test, "attr", None) == "TYPE_CHECKING":
        return node.orelse if flip else node.body
    return []


def read_python(text: str) -> dict:
    tree = ast.parse(text)
    functions, imports = [], []

    def visit(node, owner, runs):
        for child in ast.iter_child_nodes(node):
            name, now = owner, runs and not (isinstance(node, ast.If) and child in types_only(node))
            if isinstance(child, ast.ClassDef):
                name = owner + child.name + "."
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name, now = owner + child.name + ".", False
                a = child.args
                names = [x.arg for x in a.posonlyargs + a.args]
                count = len(names) + len(a.kwonlyargs) + bool(a.vararg) + bool(a.kwarg) - (names[:1] in (["self"], ["cls"]))
                score = 1 + sum(isinstance(n, BRANCHES) + (len(n.values) - 1 if isinstance(n, ast.BoolOp) else 0) for n in ast.walk(child))
                functions.append({"name": owner + child.name, "line": child.lineno, "end": child.end_lineno,
                                  "head": max(child.lineno, child.body[0].lineno - (child.body[0].lineno > child.lineno)), "args": count, "score": score})
            elif isinstance(child, ast.Import):
                imports.extend({"line": child.lineno, "end": child.end_lineno, "base": a.name, "names": [], "level": 0, "runs": now} for a in child.names)
            elif isinstance(child, ast.ImportFrom):
                imports.append({"line": child.lineno, "end": child.end_lineno, "base": child.module or "", "names": [a.name for a in child.names],
                                "level": child.level, "runs": now})
            visit(child, name, now)
    visit(tree, "", True)
    comments = [(t.start[0], t.string) for t in tokenize.generate_tokens(io.StringIO(text).readline) if t.type == tokenize.COMMENT]
    return {"functions": functions, "imports": imports, "comments": comments}


# --- which file an import means ---------------------------------------------------------------

def folders_of(files: set[str]) -> set[str]:
    out = set()
    for f in files:
        while "/" in f:
            f = posixpath.dirname(f)
            if f in out:
                break
            out.add(f)
    return out


def packages_run(rel: str, target: str, files: set[str]) -> list[str]:
    """Importing p.a from outside p also runs p/__init__.py."""
    out, folder = [], posixpath.dirname(target)
    while folder and target.endswith(".py"):
        start = folder + "/__init__.py"
        if start in files and start != target and not rel.startswith(folder + "/"):
            out.append(start)
        folder = posixpath.dirname(folder)
    return out


def targets(rel: str, item: dict, files: set[str], folders: set[str]) -> list[str]:
    """Files of the project that an import loads; the written name when it is none of them."""
    here = posixpath.dirname(rel)
    if not rel.endswith(".py"):
        base = item["base"]
        if not base.startswith("."):
            return [base]
        path = posixpath.normpath(posixpath.join(here, base))
        swapped = re.sub(r"\.([mc]?)js$", r".\1ts", path)
        for candidate in (path, swapped, *(path + e for e in SOURCES[1:]), *(posixpath.join(path, "index" + e) for e in SOURCES[1:])):
            if candidate in files:
                return [candidate]
        return [path]

    def module(parts: list[str], roots: list[str]) -> str | None:
        for root in roots:
            path = posixpath.normpath(posixpath.join(root, *parts))
            for candidate in (path + ".py", posixpath.join(path, "__init__.py")):
                if candidate in files and candidate != rel:
                    return candidate
            if parts and path in folders:            # a folder without __init__.py
                return path
        return None
    parts = [p for p in item["base"].split(".") if p]
    if item["level"]:
        for _ in range(item["level"] - 1):
            here = posixpath.dirname(here)
        roots = [here]
    else:                                            # the nearest folder that can hold it; inside a package, not the package itself
        roots, folder = [], here
        while True:
            if posixpath.join(folder, "__init__.py") not in files:
                roots.append(folder)
            if not folder:
                break
            folder = posixpath.dirname(folder)
        roots += [posixpath.join(r, "src") for r in list(roots)]
    written = "." * item["level"] + item["base"]
    base = module(parts, roots) if parts or item["level"] else None
    if not item["names"]:
        return [base or written]
    out = [module(parts + [name], roots) or base or (written + ("" if written.endswith(".") else ".") + name if not parts else written) for name in item["names"]]
    return list(dict.fromkeys(out))


def matches(pattern: str, target: str) -> bool:
    return fnmatch.fnmatchcase(target, pattern) or fnmatch.fnmatchcase(target + "/", pattern) or target.startswith((pattern + ".", pattern + "/"))


def cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    """Groups of files that all reach each other."""
    index, low, stack, on, out = {}, {}, [], set(), []
    for root in sorted(graph):
        if root in index:
            continue
        work = [(root, iter(sorted(graph[root])))]
        index[root] = low[root] = len(index)
        stack.append(root)
        on.add(root)
        while work:
            node, rest = work[-1]
            for nxt in rest:
                if nxt not in index:
                    index[nxt] = low[nxt] = len(index)
                    stack.append(nxt)
                    on.add(nxt)
                    work.append((nxt, iter(sorted(graph[nxt]))))
                    break
                if nxt in on:
                    low[node] = min(low[node], index[nxt])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    group = []
                    while not group or group[-1] != node:
                        group.append(stack.pop())
                        on.discard(group[-1])
                    if len(group) > 1 or node in graph[node]:
                        out.append(sorted(group))
    return sorted(out)


# --- the checks -------------------------------------------------------------------------------

def settings(data: dict) -> dict:
    """A misspelt key would switch a rule off without a word, so refuse it."""
    if not isinstance(data, dict):
        raise CannotRun("the rules must be a JSON object")
    unknown = sorted(set(data) - {"include", "exclude", "limits", "layers", "cycles"})
    limits = data.get("limits", {})
    if not isinstance(limits, dict) or not isinstance(data.get("layers", []), list):
        raise CannotRun("limits must be an object and layers a list")
    unknown += [f"limits.{k}" for k in sorted(set(limits) - set(LIMITS))]
    for i, rule in enumerate(data.get("layers", [])):
        if not isinstance(rule, dict) or not all(isinstance(rule.get(k), list) and rule[k] for k in ("from", "forbid")) or not rule.get("name"):
            raise CannotRun(f"layers[{i}] needs a name and lists for from and forbid")
        unknown += [f"layers[{i}].{k}" for k in sorted(set(rule) - {"name", "from", "forbid", "why"})]
    if unknown:
        raise CannotRun("unknown settings: " + ", ".join(unknown))
    bad = [k for k, v in limits.items() if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 1)]
    if bad:
        raise CannotRun("a limit is a whole number above 0, or null for no limit: " + ", ".join(bad))
    return {"include": data.get("include") or ["*"], "exclude": data.get("exclude", EXCLUDE), "limits": {**LIMITS, **limits},
            "layers": data.get("layers", []), "cycles": data.get("cycles", True)}


def chosen(rel: str, conf: dict) -> bool:
    return any(fnmatch.fnmatchcase(rel, p) for p in conf["include"]) and not any(fnmatch.fnmatchcase(rel, p) for p in conf["exclude"])


class Report:
    """What was found in one file, with the exceptions its comments ask for."""

    def __init__(self, rel: str, comments: list[tuple[int, str]], lines: list[str]):
        self.rel, self.findings, self.suppressed, self.allowed = rel, [], [], []
        for line, comment in comments:
            alone = lines[line - 1].strip().startswith(comment.split("\n")[0].strip()) if line <= len(lines) else False
            m = SUPPRESS.search(comment)
            if m and m.group(1) and (m.group(2) or "").strip():
                self.allowed.append({"line": line, "rule": m.group(1), "reason": m.group(2).strip(), "alone": alone, "used": False})
            elif m:
                self.findings.append(finding("suppress-reason", rel, line, m.group(1), "no reason given"))

    def add(self, item: dict, last: int) -> None:
        for entry in self.allowed:
            if entry["rule"] == item["rule"] and (item["line"] <= entry["line"] <= last or entry["alone"] and entry["line"] == item["line"] - 1):
                entry["used"] = True
                self.suppressed.append({**item, "reason": entry["reason"]})
                return
        self.findings.append(item)

    def unused(self) -> list[str]:
        return [f"{self.rel}:{e['line']}: sensor-suppress {e['rule']} is not needed" for e in self.allowed if not e["used"]]


def finding(rule: str, rel: str, line: int, symbol: str, value, limit="", guidance: str = "") -> dict:
    return {"rule": rule, "file": rel, "line": line, "symbol": symbol, "value": value, "limit": limit, "guidance": guidance or GUIDANCE[rule]}


def check_sizes(report: Report, code: dict, lines: int, limits: dict, worst: dict) -> None:
    sizes = [("max-file-lines", lines, 1, lines, "")]
    for f in code["functions"]:
        sizes += [(rule, value, f["line"], f["head"], f["name"]) for rule, value in
                  (("max-function-lines", f["end"] - f["line"] + 1), ("max-args", f["args"]), ("max-cyclomatic", f["score"]))]
    for rule, value, first, last, symbol in sizes:
        worst[rule] = max(worst[rule], value)
        if limits[rule] is not None and value > limits[rule]:
            report.add(finding(rule, report.rel, first, symbol, value, limits[rule]), last)


def check_layers(report: Report, item: dict, loaded: list[str], layers: list[dict]) -> None:
    for rule in layers:
        if any(matches(p, report.rel) for p in rule["from"]):
            for target in loaded:
                if any(matches(p, target) for p in rule["forbid"]):
                    why = rule.get("why") or "This layer must not import that one. Move the code, or pass what it needs in as an argument."
                    report.add(finding(rule["name"], report.rel, item["line"], target, target, "forbidden", why), item["end"])


def analyse(texts: dict[str, str], conf: dict) -> dict:
    picked = {rel: text for rel, text in sorted(texts.items()) if rel.endswith(SOURCES) and chosen(rel, conf)}
    known = {rel for rel in texts if rel.endswith(SOURCES)}
    folders = folders_of(set(texts))
    findings, suppressed, notes, graph = [], [], [], {rel: set() for rel in picked}
    worst = {rule: 0 for rule in LIMITS}
    for rel, text in picked.items():
        try:
            lines = text.split("\n")
            code = (read_python if rel.endswith(".py") else read_typescript)(text)
        except (SyntaxError, ValueError, tokenize.TokenError, RecursionError) as exc:
            findings.append(finding("syntax-error", rel, getattr(exc, "lineno", None) or 1, "", str(exc)[:200]))
            continue
        report = Report(rel, code["comments"], lines)
        check_sizes(report, code, len(text.splitlines()), conf["limits"], worst)
        for item in code["imports"]:
            loaded = targets(rel, item, known, folders)
            check_layers(report, item, loaded, conf["layers"])
            if item["runs"]:
                graph[rel].update(t for target in loaded for t in (target, *packages_run(rel, target, known)) if t in graph)
        findings += report.findings
        suppressed += report.suppressed
        notes += report.unused()
    if conf["cycles"]:
        findings += [finding("import-cycle", group[0], 1, " <-> ".join(group), len(group)) for group in cycles(graph)]
    notes += [f"layer rule {rule['name']} matches no file, so it checks nothing" for rule in conf["layers"]
              if not any(matches(p, rel) for p in rule["from"] for rel in picked)]
    unread = sum(rel.endswith(UNREAD) and chosen(rel, conf) for rel in texts)
    if unread:
        notes.append(f"{unread} .tsx or JavaScript files were not checked")
    return {"files": len(picked), "findings": findings, "suppressed": suppressed, "notes": notes, "worst": worst,
            "rules": [*LIMITS, *(r["name"] for r in conf["layers"]), *(["import-cycle"] if conf["cycles"] else []), "suppress-reason", "syntax-error"]}


def split_new(now: list[dict], before: list[dict], renamed: dict[str, str]) -> tuple[list[dict], list[dict]]:
    """Findings that are new or worse, and those that were already there. renamed maps old file names to new ones."""
    rings = [{renamed.get(f, f) for f in b["symbol"].split(" <-> ")} for b in before if b["rule"] == "import-cycle"]
    old: dict[tuple, list] = {}

    def key(f, rel):
        same_only = isinstance(f["value"], int) or f["rule"] == "syntax-error"       # its text holds a line number
        return (f["rule"], rel, "" if same_only else f["value"], f["symbol"])
    for f in before:
        old.setdefault(key(f, renamed.get(f["file"], f["file"])), []).append(f["value"])
    fresh, known = [], []
    for f in sorted(now, key=lambda f: -f["value"] if isinstance(f["value"], int) else 0):
        if f["rule"] == "import-cycle":
            there = any(set(f["symbol"].split(" <-> ")) <= ring for ring in rings)
        else:
            have = old.get(key(f, f["file"]), [])
            fit = [v for v in have if not isinstance(v, int) or v >= f["value"]]
            there = bool(fit)
            if fit:
                have.remove(min(fit))
        (known if there else fresh).append(f)
    order = {id(f): i for i, f in enumerate(now)}
    return sorted(fresh, key=lambda f: order[id(f)]), sorted(known, key=lambda f: order[id(f)])


# --- files, now and at a commit ---------------------------------------------------------------

def wanted(rel: str) -> bool:
    return rel.endswith(SOURCES + UNREAD)


def installed(rel: str) -> bool:
    return bool(set(rel.split("/")[:-1]) & set(DEPENDENCIES))


def git(root: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True)


def read_now(root: pathlib.Path) -> tuple[dict[str, str], int]:
    """The source files, and how many were left out because they lie in a dependency folder."""
    listed = git(root, "ls-files", "-coz", "--exclude-standard", "--", ".")
    if listed.returncode == 0:
        names = listed.stdout.decode(errors="surrogateescape").split("\0")
    else:
        names = []
        for folder, inside, files in os.walk(root):
            inside[:] = [d for d in inside if d not in DEPENDENCIES or d == "vendor"]
            inside[:] = [d for d in inside if not d.startswith(".")]
            names += [(pathlib.Path(folder) / f).relative_to(root).as_posix() for f in files]
    names = sorted({rel for rel in names if rel and wanted(rel) and (root / rel).is_file() and not (root / rel).is_symlink()})
    texts = {rel: (root / rel).read_text(encoding="utf-8-sig", errors="replace") for rel in names if not installed(rel)}
    return texts, len(names) - len(texts)


def base_of(root: pathlib.Path, ref: str) -> str:
    """Where this branch left ref, so that later work on ref is not held against it."""
    if ref.startswith("-") or git(root, "rev-parse", "--verify", "--quiet", ref + "^{commit}").returncode != 0:
        raise CannotRun(f"not a commit here: {ref}")
    found = git(root, "merge-base", ref, "HEAD")
    return found.stdout.decode().strip() if found.returncode == 0 else ref


def read_at(root: pathlib.Path, commit: str) -> dict[str, str]:
    done = git(root, "archive", "--format=tar", commit, "--", ".")
    if done.returncode != 0:
        raise CannotRun(f"cannot read {commit}: " + done.stderr.decode(errors="replace").strip()[:300])
    out = {}
    with tarfile.open(fileobj=io.BytesIO(done.stdout)) as tar:
        for member in tar:
            if member.isfile() and (wanted(member.name) and not installed(member.name) or member.name == CONFIG):
                out[member.name] = tar.extractfile(member).read().decode("utf-8-sig", errors="replace")
    return out


def renames(root: pathlib.Path, commit: str, new: dict[str, str], old: dict[str, str]) -> dict[str, str]:
    """Old file name to new, for files that moved. A moved file that is not staged counts when its text is the same."""
    parts = git(root, "diff", "--relative", "--name-status", "-M", "-z", "--diff-filter=R", commit, "--", ".").stdout.decode(errors="surrogateescape").split("\0")
    moved = {parts[i + 1]: parts[i + 2] for i in range(0, len(parts) - 2, 3)}
    gone = {text: rel for rel, text in old.items() if rel not in new and rel not in moved and text.strip()}
    for rel, text in new.items():
        if rel not in old and text in gone:
            moved[gone.pop(text)] = rel
    return moved


def load_rules(root: pathlib.Path, config: str | None, since: str | None, old: dict[str, str]) -> tuple[dict, str]:
    path = pathlib.Path(config) if config else root / CONFIG
    if config and not path.is_file():
        raise CannotRun(f"no such file: {config}")
    try:
        if not config and CONFIG in old:
            return settings(json.loads(old[CONFIG])), f"{CONFIG} at {since}"
        return (settings(json.loads(path.read_text())), config or CONFIG) if path.is_file() else (settings({}), "defaults")
    except json.JSONDecodeError as exc:
        raise CannotRun(f"the rules are not valid JSON: {exc}")


def check(root: pathlib.Path, config: str | None = None, since: str | None = None) -> dict:
    root = pathlib.Path(root).resolve()
    if not root.is_dir():
        raise CannotRun(f"no such folder: {root}")
    base = base_of(root, since) if since else ""
    old = read_at(root, base) if since else {}
    rules, source = load_rules(root, config, since, old)
    texts, left_out = read_now(root)
    result = {"schema": "quality/v1", "rules_from": source, "since": since, **analyse(texts, rules)}
    if not result["files"]:
        raise CannotRun("no Python or TypeScript file matches the rules, so nothing was checked")
    if left_out:
        result["notes"].append(f"{left_out} files in dependency folders ({', '.join(DEPENDENCIES)}) were not checked")
    result["existing"] = []
    if since:
        before = {rel: text for rel, text in old.items() if rel != CONFIG}
        result["findings"], result["existing"] = split_new(result["findings"], analyse(before, rules)["findings"], renames(root, base, texts, before))
    result["states"] = {rule: "fail" if any(f["rule"] == rule for f in result["findings"]) else "pass" for rule in result.pop("rules")}
    result["status"] = "fail" if result["findings"] else "pass"
    return result


# --- history ----------------------------------------------------------------------------------

def read_history(path: pathlib.Path) -> list[dict]:
    entries = []
    if path.exists():
        for number, line in enumerate(path.read_text().splitlines(), 1):
            if line.strip():
                try:
                    entry = json.loads(line)
                    entries.append({"run": int(entry["run"]), "states": dict(entry["states"]), "worst": dict(entry.get("worst", {}))})
                except (ValueError, KeyError, TypeError):
                    raise CannotRun(f"{path}:{number} is not a history entry")
    return entries


def append_history(path: pathlib.Path, states: dict, worst: dict) -> dict:
    entries = read_history(path)
    previous = entries[-1]["states"] if entries else {}
    run = entries[-1]["run"] + 1 if entries else 1
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as out:
        out.write(json.dumps({"run": run, "states": states, "worst": worst}, sort_keys=True) + "\n")
    return {"run": run, "now_failing": sorted(k for k, v in states.items() if v == "fail" and previous.get(k) == "pass"),
            "now_passing": sorted(k for k, v in states.items() if v == "pass" and previous.get(k) == "fail")}


def trends(path: pathlib.Path) -> dict:
    entries, rules = read_history(path), {}
    for rule in sorted({r for e in entries for r in e["states"]}):
        seen = [e["states"][rule] for e in entries if rule in e["states"]]
        sizes = [e["worst"][rule] for e in entries if rule in e["worst"]]
        failed = seen.count("fail")
        flags = ["fails often: improve the instructions, or the rule"] if len(seen) >= 3 and failed / len(seen) >= 0.5 else \
            ["never failed: is it worth keeping?"] if len(seen) >= 10 and not failed else []
        if len(sizes) >= 3 and sizes[-1] > sizes[0]:
            flags.append("growing")
        rules[rule] = {"runs": len(seen), "failures": failed, "first": sizes[0] if sizes else None, "last": sizes[-1] if sizes else None, "flags": flags}
    return {"runs": len(entries), "rules": rules}


# --- command line -----------------------------------------------------------------------------

def show(result: dict) -> None:
    for f in result["findings"]:
        name = f" {f['symbol']}" if f["symbol"] else ""
        size = f": {f['value']}, limit {f['limit']}" if isinstance(f["limit"], int) else f": {f['value']}" if f["rule"] in ("syntax-error", "suppress-reason") else ""
        print(f"{f['file']}:{f['line']}: {f['rule']}{name}{size}\n    {f['guidance']}")
    for f in result["suppressed"]:
        print(f"allowed: {f['file']}:{f['line']}: {f['rule']} {f['symbol']} -- {f['reason']}")
    for note in result["notes"]:
        print("note: " + note)
    new = f" new since {result['since']}" if result["since"] else ""
    already = f", {len(result['existing'])} already there" if result["since"] else ""
    print(f"quality: {result['status']} ({len(result['findings'])} findings{new}{already}, {len(result['suppressed'])} allowed, "
          f"{result['files']} files, rules from {result['rules_from']})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("check")
    one.add_argument("--root", default=".")
    one.add_argument("--config", help=f"default: {CONFIG} under the root")
    one.add_argument("--since", help="a commit or branch; fail only on what is new or worse than it")
    one.add_argument("--history", help="append this run to a .jsonl file")
    two = sub.add_parser("trends")
    two.add_argument("--history", required=True)
    for p in (one, two):
        p.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "trends":
            if not pathlib.Path(args.history).is_file():
                raise CannotRun(f"no such file: {args.history}")
            result = trends(pathlib.Path(args.history))
            if args.json:
                print(json.dumps(result, indent=2))
            else:
                print(f"{result['runs']} runs")
                for rule, row in result["rules"].items():
                    size = f", largest {row['first']} -> {row['last']}" if row["last"] is not None else ""
                    print(f"  {rule}: failed {row['failures']} of {row['runs']}{size}" + "".join("; " + f for f in row["flags"]))
            return 0
        result = check(pathlib.Path(args.root), args.config, args.since)
        if args.history:
            result["history"] = append_history(pathlib.Path(args.history), result["states"], result["worst"])
    except CannotRun as exc:
        print(f"quality: cannot run: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2)) if args.json else show(result)
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
