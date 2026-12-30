#!/usr/bin/env python3
"""Prove the Python and TypeScript entrypoints of an approved plan, and test the contracts themselves.

  1. proof     Nagini (contracts from nagini_contracts), CrossHair (docstring contracts) or
               LemmaScript + Dafny (//@ contracts) on every "prove" entrypoint, as shipped.
  2. examples  each settled worked example runs against the real code.
  3. SPOTs     the same example is proved from the contract; each rejected option's example is a
               refuted twin that the verifier must reject.
  4. mutation  small changes to the function bodies must break the proof. A survivor means the
               contract does not notice that change.

Writes verification/<name>/evidence/{proof.python,proof.typescript,examples,spec_mutation,trust,
requirements,oracles}.json. It never marks anything proved that the verifier did not report.
"""
from __future__ import annotations

import argparse
import ast
import concurrent.futures
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import read_json, run_bounded, sha256_file, tail, write_json  # noqa: E402
import plan as plan_mod  # noqa: E402

IGNORE = {".git", "node_modules", ".venv", "venv", "__pycache__", ".tools", "target", "dist", "build",
          ".mypy_cache", ".mypy_cache_strict", ".pytest_cache", "verification", ".lemmascript"}
PY_CONTRACT_CALLS = {"Requires", "Ensures", "Exsures", "Invariant", "Assert", "Fold", "Unfold", "Refute", "Decreases"}


class Tools:
    def __init__(self, root: pathlib.Path, override: str | None):
        places = [pathlib.Path(override)] if override else [p / ".tools/polyglot" for p in (root, *root.parents)]
        self.base = next((p for p in places if p.is_dir()), places[0])
        self.nagini = self.base / "nagini/bin/nagini"
        self.crosshair = self.base / "crosshair/bin/crosshair"
        self.lsc = self.base / "npm/node_modules/.bin/lsc"
        self.dafny = self.base / "dafny"

    def env(self) -> dict:
        env = dict(os.environ)
        env["PATH"] = f"{self.dafny}{os.pathsep}{env.get('PATH', '')}"
        home = pathlib.Path("/opt/homebrew/opt/openjdk@21/libexec/openjdk.jdk/Contents/Home")
        if "JAVA_HOME" not in env and home.is_dir():
            env["JAVA_HOME"] = str(home)
        return env


def execute(cmd: list[str], cwd: pathlib.Path, env: dict, timeout: float) -> tuple[int, str]:
    try:
        code, out, err = run_bounded(cmd, cwd, env, timeout)
        text = out + err
        for place in (os.path.realpath(cwd), str(cwd)):   # evidence is often published: keep local paths out
            if os.path.isabs(place):
                text = text.replace(place + "/", "")
        return code, text
    except OSError as exc:
        return 127, str(exc)


# --- Python -----------------------------------------------------------------

def py_functions(text: str) -> dict[str, dict]:
    """name -> {node, contract, trusted, terminates} for functions and Class.method."""
    tree = ast.parse(text)
    out: dict[str, dict] = {}

    def calls(node, name):
        return [c for c in ast.walk(node) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == name]

    # Names each function may reach, by simple name, so mutual recursion counts as recursion.
    graph: dict[str, set] = {}
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            graph.setdefault(fn.name, set()).update(
                n for c in ast.walk(fn) if isinstance(c, ast.Call)
                for n in (getattr(c.func, "id", None), getattr(c.func, "attr", None)) if n)

    def reach(name):
        seen, todo = set(), list(graph.get(name, ()))
        while todo:
            n = todo.pop()
            if n not in seen:
                seen.add(n)
                todo += graph.get(n, ())
        return seen

    def add(node, prefix=""):
        name = prefix + node.name
        doc = ast.get_docstring(node) or ""
        nagini = bool(calls(node, "Ensures") or calls(node, "Exsures"))
        decorators = {d.id for d in node.decorator_list if isinstance(d, ast.Name)}
        loops = [w for w in ast.walk(node) if isinstance(w, (ast.While, ast.For))]
        recursive = node.name in reach(node.name)
        measured = any(isinstance(s, ast.Expr) and isinstance(s.value, ast.Call) and getattr(s.value.func, "id", None) == "Decreases"
                       and s.value.args and not (isinstance(s.value.args[0], ast.Constant) and s.value.args[0].value is None)
                       for s in node.body) and not loops
        promised = any(calls(r, "MustTerminate") for r in calls(node, "Requires"))
        bounded = promised and all(any(calls(i, "MustTerminate") for i in calls(w, "Invariant")) for w in loops)
        out[name] = {"node": node, "contract": nagini or bool(re.search(r"^\s*post:", doc, re.M)),
                     "trusted": "ContractOnly" in decorators, "terminates": (bounded or measured) if (loops or recursive) else True}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            add(node)
        elif isinstance(node, ast.ClassDef):
            for m in node.body:
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    add(m, node.name + ".")
    return out


def py_local_imports(root: pathlib.Path, rel: str) -> list[str]:
    """Local modules this file imports. Nagini trusts their contracts without checking the bodies."""
    here = (root / rel).parent
    out = []
    for node in ast.walk(ast.parse((root / rel).read_text())):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
            [node.module or ""] + [f"{node.module + '.' if node.module else ''}{a.name}" for a in node.names] \
            if isinstance(node, ast.ImportFrom) else []
        base = here
        for _ in range(max(getattr(node, "level", 0) - 1, 0)):
            base = base.parent
        for name in names:
            for start in (base, root):
                target = start / (name.replace(".", "/") + ".py")
                if name and not name.startswith("nagini_contracts") and target.is_file() and root in target.resolve().parents:
                    out.append(target.resolve().relative_to(root).as_posix())
                    break
    return sorted(set(out))


def run_nagini(tools: Tools, work: pathlib.Path, rel: str, timeout: float) -> dict:
    env = tools.env()
    env.pop("PYTHONPATH", None)                      # the run-time stand-in must not hide the real contract library
    code, out = execute([str(tools.nagini), "--base-dir", ".", rel], work, env, timeout)
    name = pathlib.PurePosixPath(rel).name
    lines = [int(n) for n in re.findall(rf"\({re.escape(name)}@(\d+)\.\d+(?:--[\d.]+)?\)", out)]
    status = "proved" if code == 0 and "Verification successful" in out else \
        "failed" if "Verification failed" in out else "timeout" if code == 124 else "error"
    return {"status": status, "lines": lines, "output": out}


def run_crosshair(tools: Tools, work: pathlib.Path, rel: str, timeout: float) -> dict:
    code, out = execute([str(tools.crosshair), "check", "--report_all", "--per_condition_timeout", "20", rel],
                        work, tools.env(), timeout)
    marks = {int(n): t for n, t in re.findall(r":(\d+): info: (Confirmed over all paths|Not confirmed)", out)}
    errors = [int(n) for n in re.findall(r":(\d+): error:", out)]
    status = "failed" if errors else "error" if code not in (0, 1) else \
        "confirmed" if marks and all(t.startswith("Confirmed") for t in marks.values()) else "unknown"
    return {"status": status, "lines": errors, "marks": marks, "output": out}


def uses_nagini(text: str) -> bool:
    return bool(re.search(r"^\s*(from|import)\s+nagini_contracts", text, re.M))


def prove_python(tools: Tools, root: pathlib.Path, rel: str, timeout: float) -> dict:
    text = (root / rel).read_text()
    nagini = uses_nagini(text)
    with scratch_copy(root, [rel]) as work:          # the verifiers leave caches behind
        res = (run_nagini if nagini else run_crosshair)(tools, work, rel, timeout)
    fns, assumptions = [], []
    for name, f in py_functions(text).items():
        lo, hi = f["node"].lineno, f["node"].end_lineno
        hit = any(lo <= n <= hi for n in res["lines"])
        if not f["contract"]:
            status = "no_contract"
        elif f["trusted"]:
            status = "trusted"
        elif nagini:
            status = "failed" if hit else res["status"] if res["status"] != "failed" else "proved"
        else:
            marks = [t for n, t in res["marks"].items() if lo <= n <= hi]
            status = "failed" if hit else "confirmed" if marks and all(t.startswith("Conf") for t in marks) else "unknown"
        fns.append({"file": rel, "name": name, "line": lo, "status": status})
        if nagini and not f["terminates"]:       # also for helpers without a contract: others may rest on them
            assumptions.append({"id": f"terminates-{name}", "file": rel,
                                "text": f"{name} terminates. The verifier only checks results of runs that finish; "
                                        "add MustTerminate to the precondition and to every loop invariant to prove it."})
    if nagini:
        assumptions.append({"id": "python-types", "file": rel,
                            "text": "callers pass values of the annotated types; check them where untyped data enters."})
    return {"file": rel, "backend": "nagini" if nagini else "crosshair", "result": res, "functions": fns,
            "assumptions": assumptions, "imports": py_local_imports(root, rel) if nagini else []}


# --- TypeScript -------------------------------------------------------------

# A slash starts a regular expression only after a sign that cannot end a value; elsewhere it divides.
LITERALS = re.compile(r"//[^\n]*|/\*.*?\*/|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`"
                      r"|(?:(?<=[(,=:\[!&|?{;+>])|(?<=\breturn))\s*/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\[\n])+/[a-z]*", re.S)


def code_mask(text: str) -> str:
    """Same length as text, with comments, strings, templates and regular expressions blanked."""
    return LITERALS.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


def ts_body(text: str, name: str) -> tuple[int, int] | None:
    """Offsets of the braces of function or const-arrow name."""
    mask = code_mask(text)
    m = re.search(rf"\bfunction\s+{re.escape(name)}\b|\bconst\s+{re.escape(name)}\b", mask)
    if not m:
        return None
    depth, start = 0, None
    for i in range(m.end(), len(mask)):
        ch = mask[i]
        if ch in "([" or (ch == "{" and depth):
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif ch == "{" and depth == 0:
            before = mask[m.end():i].rstrip()
            if before.endswith((":", "|", "&", "<")):      # an object type in the return annotation
                depth += 1
                continue
            start = i
            break
        elif ch == "}" and depth > 0:
            depth -= 1
    if start is None:
        return None
    depth = 0
    for i in range(start, len(mask)):
        depth += {"{": 1, "}": -1}.get(mask[i], 0)
        if depth == 0:
            return start, i + 1
    return None


def run_lsc(tools: Tools, work: pathlib.Path, rel: str, timeout: float) -> dict:
    """work must be a scratch copy: lsc writes .dfy files beside the source."""
    env, dfy = tools.env(), (work / rel).with_suffix(".dfy")
    prepared = execute([str(tools.lsc), "regen" if dfy.exists() else "gen", "--backend=dafny", rel], work, env, timeout)
    if prepared[0] != 0:
        return {"status": "error", "lines": [], "names": [], "output": prepared[1]}
    code, out = execute([str(tools.lsc), "check", "--backend=dafny", rel], work, env, timeout)
    done = re.search(r"finished with (\d+) verified, (\d+) error", out)
    status = "timeout" if code == 124 or re.search(r"\d+ time out", out) else "error" if not done else \
        "proved" if code == 0 and int(done.group(2)) == 0 else "failed"
    names = []
    if dfy.exists():
        source = dfy.read_text().splitlines()
        for n in re.findall(rf"^{re.escape(dfy.name)}\((\d+),\d+\): Error", out, re.M):
            for i in range(min(int(n), len(source)) - 1, -1, -1):
                m = re.match(r"\s*(?:ghost\s+)?(?:function|method|lemma|predicate)\s+(?:\{[^}]*\}\s*)*(\w+)", source[i])
                if m:
                    names.append(re.sub(r"_ensures$", "", m.group(1)))
                    break
            else:
                names.append("?")
    return {"status": status, "lines": [], "names": names, "output": out,
            "dafny": dfy.read_text() if dfy.exists() else ""}


def prove_typescript(tools: Tools, root: pathlib.Path, rel: str, timeout: float) -> dict:
    text = (root / rel).read_text()
    with scratch_copy(root, [rel]) as work:
        res = run_lsc(tools, work, rel, timeout)
        _, info = execute([str(tools.lsc), "info", "--typed", "--axioms", rel], work, tools.env(), timeout)
    try:
        info = json.loads(info[info.index("{"):])
    except ValueError:
        info = {}
        res["status"] = "error" if res["status"] == "proved" else res["status"]
        res["output"] += "\nlsc info gave no readable model"
    fns, assumptions = [], []
    lost = "?" in res["names"]
    for f in info.get("functions") or []:
        name = f.get("name")
        at = re.search(rf"\b(?:function|const)\s+{re.escape(str(name))}\b", code_mask(text))
        status = "no_contract" if not f.get("ensures") else "failed" if name in res["names"] or (lost and res["status"] == "failed") \
            else "proved" if res["status"] == "failed" else res["status"]
        fns.append({"file": rel, "name": name, "line": text.count("\n", 0, at.start()) + 1 if at else None, "status": status})
    if any(re.search(r"\bnumber\b", str(p.get("tsType"))) for f in info.get("functions") or [] for p in f.get("params") or []):
        assumptions.append({"id": "js-number", "file": rel,
                            "text": "every number is a whole number inside the safe integer range. The proof uses unbounded integers; "
                                    "reject other values at the boundary and test that."})
    if re.search(r"^\s*//@ type\b", text, re.M):
        assumptions.append({"id": "type-override", "file": rel, "text": "each //@ type annotation matches the values at run time."})
    imports, axioms = {}, [a.get("name") for a in (info.get("dafny") or {}).get("axioms") or []]
    for names, source in re.findall(r"import\s*(?:type\s*)?\{([^}]*)\}\s*from\s*[\"']([^\"']+)[\"']", text):
        for n in names.split(","):
            imports[n.split(" as ")[-1].strip()] = source
    local = []
    for name in axioms:
        source = imports.get(name, "")
        target = next((c for c in ((root / rel).parent / source, (root / rel).parent / (source + ".ts"),
                                   (root / rel).parent / re.sub(r"\.js$", ".ts", source)) if source.startswith(".") and c.is_file()), None)
        if target and root in target.resolve().parents:
            local.append(target.resolve().relative_to(root).as_posix())
        else:
            assumptions.append({"id": f"axiom-{name}", "file": rel, "text": f"the declared contract of {name} is true; its body was not checked."})
    return {"file": rel, "backend": "lemmascript", "result": res, "functions": fns, "assumptions": assumptions,
            "imports": sorted(set(local))}


# --- scratch copies ---------------------------------------------------------

def import_closure(root: pathlib.Path, files: list[str]) -> set[str]:
    """files plus every local file they import, so a scratch copy can stand alone."""
    seen, todo = set(), list(files)
    while todo:
        rel = todo.pop()
        if rel in seen or not (root / rel).is_file():
            continue
        seen.add(rel)
        if rel.endswith(".py"):
            try:
                todo += py_local_imports(root, rel)
            except SyntaxError:
                pass
        else:
            for source in re.findall(r"from\s*[\"'](\.[^\"']+)[\"']", (root / rel).read_text()):
                for name in (source, source + ".ts", re.sub(r"\.js$", ".ts", source)):
                    target = ((root / rel).parent / name).resolve()
                    if target.is_file() and root in target.parents:
                        todo.append(target.relative_to(root).as_posix())
    return seen


class scratch_copy:
    """A temporary copy of the workspace without dependencies, evidence or build output."""

    def __init__(self, root: pathlib.Path, files: list[str]):
        self.root, self.files = root, files

    def __enter__(self) -> pathlib.Path:
        self.tmp = tempfile.mkdtemp(prefix="fv-prove-")
        dest = pathlib.Path(self.tmp) / "w"
        tops = {pathlib.PurePosixPath(f).parts[0] for f in import_closure(self.root, self.files)}
        dest.mkdir()
        for item in self.root.iterdir():
            if item.name in IGNORE:
                continue
            if item.is_file() and item.stat().st_size < 2_000_000:
                shutil.copyfile(item, dest / item.name)
            elif item.is_dir() and item.name in tops:
                shutil.copytree(item, dest / item.name, ignore=lambda _d, names: {n for n in names if n in IGNORE})
        return dest

    def __exit__(self, *_exc) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)


# --- worked examples: runtime, SPOTs, refuted twins -------------------------

def worked_examples(plan: dict) -> list[dict]:
    """Bound examples of the settled option (or the agent's recommendation, marked assumed) and of each rejected one."""
    out = []
    for d in plan.get("decisions") or []:
        if d.get("status") == "discarded":
            continue
        settled = d.get("settled") if d.get("status") == "settled" else None
        chosen = (settled or {}).get("option") or d.get("recommended")
        if not chosen:
            continue
        for b, o in ((b, o) for b in plan_mod.bindings(d) for o in d.get("options") or []):
            for i, ex in enumerate(o.get("examples") or []):
                output = ex.get("output")
                out.append({"decision": d["id"], "option": o["id"], "index": i, "role": "spot" if o["id"] == chosen else "twin",
                            "assumed": settled is None, "file": b["file"], "symbol": b["symbol"],
                            "args": [ex["input"][a] for a in b["args"]], "outcome": ex.get("outcome") or "accepts",
                            "expected": output.get(b["result"]) if b.get("result") and isinstance(output, dict) else output})
    return out


PY_RUN = '''
import importlib.util, json, pathlib, sys
job = json.load(sys.stdin)
path = pathlib.Path(job["file"]).resolve()
sys.path[:0] = [str(path.parent), str(pathlib.Path.cwd())]
sys.path.append(job["shim"])
spec = importlib.util.spec_from_file_location(path.stem, path)
mod = importlib.util.module_from_spec(spec); sys.modules[path.stem] = mod; spec.loader.exec_module(mod)
rows = []
for c in job["calls"]:
    fn = mod
    for part in c["symbol"].split("."):
        fn = getattr(fn, part)
    try:
        rows.append({"value": fn(*c["args"])})
    except Exception as exc:
        rows.append({"raised": type(exc).__name__})
print("FV-RESULT" + json.dumps(rows, default=repr))
'''
TS_RUN = '''
import { pathToFileURL } from "node:url";
let text = ""; for await (const part of process.stdin) text += part;
const job = JSON.parse(text), mod = await import(pathToFileURL(job.file).href), rows = [];
for (const c of job.calls) {
  try {
    const args = job.bigint.includes(c.symbol) ? c.args.map(a => typeof a === "number" ? BigInt(a) : a) : c.args;
    let value = await mod[c.symbol](...args);
    rows.push({ value: value === undefined ? null : value });
  } catch (e) { rows.push({ raised: e?.name ?? "Error" }); }
}
console.log("FV-RESULT" + JSON.stringify(rows, (_k, v) => typeof v === "bigint" ? Number(v) : v));
'''


def same(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def run_examples(root: pathlib.Path, examples: list[dict], timeout: float) -> list[dict]:
    rows = []
    for rel in sorted({e["file"] for e in examples}):
        cases = [e for e in examples if e["file"] == rel and e["role"] == "spot"]
        if not cases:
            continue
        job = {"file": str(root / rel), "shim": str(HERE.parent / "runtime"),
               "calls": [{"symbol": c["symbol"], "args": c["args"]} for c in cases]}
        if rel.endswith(".py"):
            cmd = [sys.executable, "-c", PY_RUN]
        else:
            text = (root / rel).read_text()
            job["bigint"] = [c["symbol"] for c in cases if re.search(rf"\b{re.escape(c['symbol'])}\s*\([^)]*bigint", text)]
            cmd = ["node", "--input-type=module", "-e", TS_RUN]
        try:
            _, out, err = run_bounded(cmd, root, None, min(timeout, 30), json.dumps(job))
            line = next((ln for ln in out.splitlines() if ln.startswith("FV-RESULT")), None)
            results = json.loads(line[9:]) if line else None
            problem = tail(err, 600)
        except OSError as exc:
            results, problem = None, str(exc)
        for i, c in enumerate(cases):
            got = results[i] if results else {"error": problem or "no result"}
            if c["outcome"] == "rejects":
                ok = "raised" in got or ("value" in got and got["value"] is None)
            else:
                ok = "value" in got and same(got["value"], c["expected"])
            rows.append({**{k: c[k] for k in ("decision", "option", "file", "symbol", "args", "outcome", "expected", "assumed")},
                         "actual": got, "ok": ok})
    return rows


def is_scalar(v) -> bool:
    return isinstance(v, (bool, int, str)) or v is None


def example_id(c: dict) -> str:
    return f"{c['role'].upper()}-{c['decision']}-{c['option']}-{c['index']}@{c['file']}"


def load_hints(path: pathlib.Path) -> dict[str, list[str]]:
    """proof-hints.json: {example id: [assertion lines]}. A hint only guides the solver: the verifier
    proves each one, so nothing except a single assertion is allowed."""
    hints = read_json(path, {}) or {}
    for key, lines in hints.items():
        for ln in lines:
            if "\n" in ln or ";" in ln or not (re.fullmatch(r"Assert\(.*\)", ln) or re.fullmatch(r"//@ assert .+", ln)):
                raise SystemExit(f"proof-hints.json {key}: only one-line Assert(...) or //@ assert ... is allowed, got: {ln}")
    return hints


def prove_examples(tools: Tools, root: pathlib.Path, examples: list[dict], hints: dict, timeout: float) -> list[dict]:
    """SPOTs and refuted twins, appended to a scratch copy and checked against the contract."""
    rows = []
    for rel in sorted({e["file"] for e in examples}):
        cases = [e for e in examples if e["file"] == rel and e["outcome"] == "accepts" and is_scalar(e["expected"])
                 and "." not in e["symbol"]]
        text = (root / rel).read_text()
        python = rel.endswith(".py")
        if not cases or (python and not uses_nagini(text)):
            continue
        functions = py_functions(text) if python else {}
        names, extra, lines = [], [], {}
        line = text.count("\n") + (0 if text.endswith("\n") else 1) + 1
        for i, c in enumerate(cases):
            name = f"fv_{c['role']}_{i}"
            names.append(name)
            if python:
                params = [ast.unparse(a.annotation) if a.annotation else "" for a in functions[c["symbol"]]["node"].args.args]
                sets = "".join(f"    a{k} = {v!r}" + (f"  # type: {params[k]}" if v == [] and k < len(params) else "") + "\n"
                               for k, v in enumerate(c["args"]))
                args = ", ".join(f"a{k}" for k in range(len(c["args"])))
                block = (f"\ndef {name}() -> None:\n{sets}    fv_r = {c['symbol']}({args})\n"
                         + "".join(f"    {h}\n" for h in hints.get(example_id(c), [])) + f"    Assert(fv_r == {c['expected']!r})\n")
            else:
                big = "bigint" if re.search(rf"\b{re.escape(c['symbol'])}\s*\([^)]*bigint", text) else ""
                lit = lambda v: f"{v}n" if big and isinstance(v, int) and not isinstance(v, bool) else json.dumps(v)  # noqa: E731
                kind = "boolean" if isinstance(c["expected"], bool) else "string" if isinstance(c["expected"], str) else big or "number"
                block = (f"\n//@ ensures \\result === {lit(c['expected'])}\nexport function {name}(): {kind} "
                         "{\n" + "".join(f"  {h}\n" for h in hints.get(example_id(c), []))
                         + f"  return {c['symbol']}({', '.join(lit(a) for a in c['args'])});\n}}\n")
            lines[name] = range(line, line + block.count("\n") + 1)
            line += block.count("\n")
            extra.append(block)
        with scratch_copy(root, [rel]) as work:
            (work / rel).write_text(text + ("" if text.endswith("\n") else "\n") + "".join(extra))
            res = (run_nagini if python else run_lsc)(tools, work, rel, timeout)
        for name, c in zip(names, cases):
            if res["status"] not in ("proved", "failed"):
                state = "error"
            elif python:
                state = "rejected" if any(n in lines[name] for n in res["lines"]) else "held"
            else:
                state = "rejected" if name in res["names"] else "held"
            ok = state == ("held" if c["role"] == "spot" else "rejected")
            rows.append({"id": example_id(c), "decision": c["decision"], "role": c["role"],
                         "file": rel, "symbol": c["symbol"], "args": c["args"], "value": c["expected"], "assumed": c["assumed"],
                         "state": state, "ok": ok, **({"detail": tail(res["output"], 500)} if state == "error" else {})})
    return rows


# --- mutation ---------------------------------------------------------------

SWAPS = {"<": ["<=", ">="], "<=": ["<", ">"], ">": [">=", "<="], ">=": [">", "<"], "==": ["!="], "!=": ["=="],
         "===": ["!=="], "!==": ["==="], "+": ["-"], "-": ["+"], "*": ["+"], "//": ["*"], "/": ["*"], "%": ["*"],
         "and": ["or"], "or": ["and"], "&&": ["||"], "||": ["&&"], "+=": ["-="], "-=": ["+="]}


def _py_mutants(text: str, wanted: set[str]) -> list[tuple[int, int, str, str, int]]:
    """(start, end, replacement, symbol, line). Contract statements are never changed."""
    starts = [0]
    raw = text.encode()
    for ln in raw.splitlines(keepends=True):
        starts.append(starts[-1] + len(ln))
    at = lambda line, col: len(raw[:starts[line - 1] + col].decode())  # noqa: E731
    ops = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!=", ast.Add: "+", ast.Sub: "-",
           ast.Mult: "*", ast.FloorDiv: "//", ast.Div: "/", ast.Mod: "%", ast.And: "and", ast.Or: "or"}
    out = []

    def between(a, b, op, name):
        lo, hi = at(a.end_lineno, a.end_col_offset), at(b.lineno, b.col_offset)
        i = text.find(op, lo, hi)
        if i >= 0:
            out.extend((i, i + len(op), new, name, a.end_lineno) for new in SWAPS[op])

    def walk(node, name):
        if isinstance(node, ast.Expr):
            v = node.value
            if isinstance(v, ast.Constant) or (isinstance(v, ast.Call) and getattr(v.func, "id", None) in PY_CONTRACT_CALLS):
                return
        if isinstance(node, ast.Compare):
            for a, op, b in zip([node.left, *node.comparators], node.ops, node.comparators):
                if type(op) in ops:
                    between(a, b, ops[type(op)], name)
        elif isinstance(node, ast.BinOp) and type(node.op) in ops:
            between(node.left, node.right, ops[type(node.op)], name)
        elif isinstance(node, ast.BoolOp):
            for a, b in zip(node.values, node.values[1:]):
                between(a, b, ops[type(node.op)], name)
        elif isinstance(node, ast.AugAssign) and type(node.op) in (ast.Add, ast.Sub):
            between(node.target, node.value, ops[type(node.op)] + "=", name)
        elif isinstance(node, ast.Constant) and type(node.value) is int:
            out.append((at(node.lineno, node.col_offset), at(node.end_lineno, node.end_col_offset), str(node.value + 1), name, node.lineno))
        for child in ast.iter_child_nodes(node):
            walk(child, name)
    for name, f in py_functions(text).items():
        if name in wanted:
            for stmt in f["node"].body:
                walk(stmt, name)
    return out


def _ts_mutants(text: str, wanted: set[str]) -> list[tuple[int, int, str, str, int]]:
    mask = code_mask(text)
    return [m for name in sorted(wanted) for m in ts_swaps(text, mask, [ts_body(text, name) or (0, 0)], name)]


def ts_swaps(text: str, mask: str, spans: list[tuple[int, int]], name: str) -> list[tuple[int, int, str, str, int]]:
    out = []
    token = re.compile(r"=>|\+\+|--|===|!==|<=|>=|&&|\|\||[+\-*/%]=|<|>|[+\-*/%]|(?<![\w.])\d+(?![\w.])")
    for span in spans:
        for m in token.finditer(mask, *span):
            tok = m.group(0)
            new = [str(int(tok) + 1)] if tok.isdigit() else SWAPS.get(tok, [])
            out += [(m.start(), m.end(), r, name, text.count("\n", 0, m.start()) + 1) for r in new]
    return out


def mutate(tools: Tools, root: pathlib.Path, targets: dict[str, set[str]], limit: int, jobs: int, timeout: float) -> list[dict]:
    work_items = []
    for rel, symbols in sorted(targets.items()):
        text = (root / rel).read_text()
        python = rel.endswith(".py")
        found = sorted((_py_mutants if python else _ts_mutants)(text, symbols))
        if len(found) > limit:                       # spread the sample over the whole file
            found = [found[i * len(found) // limit] for i in range(limit)]
        for start, end, new, symbol, line in found:
            work_items.append((rel, text, start, end, new, symbol, line))

    def one(item) -> dict:
        rel, text, start, end, new, symbol, line = item
        old = text[start:end]
        col = start - text.rfind("\n", 0, start)
        entry = {"id": f"PM-{rel}:{line}:{col}-{old}->{new}", "file": rel, "symbol": symbol, "line": line,
                 "description": f"{symbol}, line {line}: {old} becomes {new}", "killer": "none", "reason": ""}
        with scratch_copy(root, [rel]) as work:
            (work / rel).write_text(text[:start] + new + text[end:])
            run = (run_nagini if uses_nagini(text) else run_crosshair) if rel.endswith(".py") else run_lsc
            res = run(tools, work, rel, timeout)
        if res["status"] == "failed":
            entry.update(status="killed", killer="verifier")
        elif res["status"] in ("proved", "confirmed", "unknown"):
            entry["status"] = "survived"
        else:                                        # a type error or a timeout says nothing about the contract
            entry.update(status="unviable", reason=res["status"], output_tail=tail(res["output"], 300))
        return entry
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        return list(pool.map(one, work_items))


# --- main -------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--tools", help="default: .tools/polyglot in the root or a parent")
    parser.add_argument("--timeout", type=float, default=180.0, help="seconds per verifier run")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--max-mutants", type=int, default=40, help="per file")
    parser.add_argument("--tests", action="append", default=[], help="test command to record as oracle evidence; repeatable")
    args = parser.parse_args()
    root = pathlib.Path(args.root).resolve()
    vdir = root / "verification" / args.name
    ev = vdir / "evidence"
    plan = plan_mod.load_plan(vdir)
    findings = plan_mod.validate(plan)
    if findings:
        print("plan has findings:\n- " + "\n- ".join(findings), file=sys.stderr)
        return 2
    tools = Tools(root, args.tools)
    reqs = [r for r in plan["requirements"] if r.get("disposition") == "prove"
            and str((r.get("entrypoint") or {}).get("file")).endswith((".py", ".ts"))]
    if not reqs:
        print("no Python or TypeScript entrypoint is planned as prove", file=sys.stderr)
        return 2
    queue = sorted({r["entrypoint"]["file"] for r in reqs})
    needed = {(tools.nagini if uses_nagini((root / f).read_text()) else tools.crosshair) if f.endswith(".py") else tools.lsc for f in queue}
    missing = sorted(str(t) for t in needed if not t.exists())
    if missing:
        print("missing verifier: " + ", ".join(missing) + "\nask a person to approve fetch_provers.py --yes", file=sys.stderr)
        return 2

    results: dict[str, dict] = {}
    while queue:                                     # a proof that leans on another local file needs that file proved too
        rel = queue.pop(0)
        if rel in results:
            continue
        print(f"proving {rel}")
        started = time.monotonic()
        results[rel] = (prove_python if rel.endswith(".py") else prove_typescript)(tools, root, rel, args.timeout)
        results[rel]["seconds"] = round(time.monotonic() - started, 1)
        queue += [i for i in results[rel]["imports"] if i not in results]

    examples = worked_examples(plan)
    ran = run_examples(root, examples, args.timeout)
    spots = prove_examples(tools, root, examples, load_hints(vdir / "proof-hints.json"), args.timeout)
    write_json(ev / "examples.json", {"runtime": ran, "contract": spots,
                                      "ok": all(r["ok"] for r in ran + spots)})
    targets: dict[str, set[str]] = {}
    for r in reqs:
        e = r["entrypoint"]
        if any(f["name"] == e.get("symbol") and f["status"] in ("proved", "confirmed") for f in results[e["file"]]["functions"]):
            targets.setdefault(e["file"], set()).add(e["symbol"])
    print("mutating function bodies")
    mutants = mutate(tools, root, targets, args.max_mutants, args.jobs, args.timeout)
    previous = [m for m in (read_json(ev / "spec_mutation.json", {}) or {}).get("mutants", []) if not str(m.get("id")).startswith("PM-")]
    every = previous + mutants
    count = lambda s: sum(1 for m in every if m.get("status") == s)  # noqa: E731
    write_json(ev / "spec_mutation.json", {"mutants": every, "summary": {
        "total": len(every), "killed": count("killed"), "survived": count("survived"), "unviable": count("unviable"),
        "survivors": [m["id"] for m in every if m.get("status") == "survived"]}})

    all_functions: dict[tuple, str] = {}
    for language, suffix in (("python", ".py"), ("typescript", ".ts")):
        mine = {rel: r for rel, r in results.items() if rel.endswith(suffix)}
        path = ev / f"proof.{language}.json"
        if not mine:
            path.unlink(missing_ok=True)
            continue
        bad = [rel for rel, r in mine.items() if r["result"]["status"] in ("failed", "error", "timeout")]
        functions = [f for r in mine.values() for f in r["functions"]]
        all_functions.update({(f["file"], f["name"]): f["status"] for f in functions})
        write_json(path, {
            "kind": "proof", "command": ["prove.py", "--name", args.name], "exit_code": 1 if bad else 0, "errors": len(bad),
            "backends": sorted({r["backend"] for r in mine.values()}), "functions": functions,
            "assumptions": [a for r in mine.values() for a in r["assumptions"]],
            "files": {rel: {"backend": r["backend"], "status": r["result"]["status"], "seconds": r["seconds"],
                            "output_tail": tail(r["result"]["output"], 1500)} for rel, r in mine.items()},
            "source_hashes": {rel: sha256_file(root / rel) for rel in mine}})

    for command in args.tests:
        subprocess.run([sys.executable, str(HERE / "capture_evidence.py"), "--root", str(root), "--kind", "oracles",
                        "--timeout", str(args.timeout), "--out", str(ev / "oracles.json"), *[x for rel in sorted(plan_mod._listed(plan)) for x in ("--track", rel)],
                        "--", *shlex.split(command)], check=True)
        last = read_json(ev / "oracles.json", {})
        if last.get("exit_code") != 0 or last.get("problem"):
            break                                    # keep the failing run, or one that tested nothing, as the evidence
    oracles = read_json(ev / "oracles.json", {}) or {}
    config = vdir / "trust-config.json"
    extra = [p for rel in results if (p := str(pathlib.PurePosixPath(rel).with_suffix(".dfy"))) and (root / p).exists()]
    write_json(config, {"verified_sources": [{"path": rel, "sha256": sha256_file(root / rel)} for rel in sorted(results)],
                        "scan_files": sorted(results) + extra,
                        "trusted_roots": sorted({pathlib.PurePosixPath(f).parent.as_posix() for f in plan_mod._listed(plan)})})
    trust = subprocess.run([sys.executable, str(HERE / "trust_gate.py"), "--root", str(root), "--config", str(config),
                            "--out", str(ev / "trust.json")], capture_output=True, text=True)

    rows = []
    for r in plan["requirements"]:
        e, how = r.get("entrypoint") or {}, r.get("disposition")
        state = all_functions.get((e.get("file"), e.get("symbol")))
        if how == "prove":
            status = "proven" if state in ("proved", "confirmed") else "tested" if oracles.get("exit_code") == 0 else "trusted"
        else:
            status = {"test": "tested" if oracles.get("exit_code") == 0 else "trusted", "trust": "trusted"}.get(how, "not_applicable")
        rows.append({"id": r["id"], "module": r.get("module") or args.name, "statement": r["statement"], "critical": bool(r.get("critical")),
                     "status": status, "evidence": f"{results[e['file']]['backend']}: {state}" if how == "prove" and e.get("file") in results else str(r.get("evidence") or "")})
    write_json(ev / "requirements.json", rows)

    for f in (f for r in results.values() for f in r["functions"]):
        print(f"  {f['file']}::{f['name']}: {f['status']}")
    for r in ran:
        if not r["ok"]:
            print(f"  EXAMPLE {r['decision']} {r['symbol']}{r['args']}: expected {r['expected']}, got {r['actual']}")
    for r in spots:
        print(f"  {r['id']}: {r['state']}" + ("" if r["ok"] else "  <- the contract is too weak to decide this example, or the solver needs a hint (proof-hints.json)"
                                             if r["role"] == "spot" and r["state"] == "rejected" else "  <- wrong"))
    for m in mutants:
        if m["status"] == "survived":
            print(f"  SURVIVED {m['description']}")
    print(f"examples {sum(r['ok'] for r in ran)}/{len(ran)} at run time, {sum(r['ok'] for r in spots)}/{len(spots)} from the contract; "
          f"mutants {sum(m['status'] == 'killed' for m in mutants)} killed, {sum(m['status'] == 'survived' for m in mutants)} survived, "
          f"{sum(m['status'] == 'unviable' for m in mutants)} unviable")
    if trust.returncode:
        print(trust.stderr.strip())
    ok = all(r["result"]["status"] in ("proved", "confirmed") for r in results.values()) and all(r["ok"] for r in ran + spots) \
        and trust.returncode == 0 and not any(m["status"] == "survived" for m in mutants)
    print("next: proof_pack.py computes the verdict")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
