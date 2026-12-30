#!/usr/bin/env python3
"""Run known test runners and verifiers, and read what they really reported.

A check names a runner and files, never a command, so nobody can pass "true" off as a proof. Anything that
cannot be read, that ran nothing, or that skipped a test is a failure with a plain reason.
"""
from __future__ import annotations

import ast
import json
import os
import pathlib
import re
import shlex
import shutil
import sys
import tempfile
import time
import tomllib
import zipfile
import xml.etree.ElementTree as ET

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import STANDARD, hidden_module, run_bounded, standard_name, tail  # noqa: E402

TESTS = ("example", "property", "stateful", "integration")
RUNNERS = {"pytest": TESTS, "unittest": TESTS, "node-test": TESTS, "cargo-test": TESTS, "playwright": (*TESTS, "browser"),
           "verus": ("proof",), "tlc": ("model",), "prove": ("proof",)}          # runner -> kinds of evidence it can give
TEST_RUNNERS = {name for name, kinds in RUNNERS.items() if "example" in kinds}
KEYS = {"id", "runner", "kinds", "paths"}
GENERATED = re.compile(r"""^\s*(?:import\b[^;'"]*|[^/\n]*\b(?:require|import)\(\s*)["'](?:fast-check|@fast-check/[\w-]+)["']"""
                       r"""|^\s*(?:pub\s+)?(?:use\s+(?:::)?proptest\b|extern\s+crate\s+proptest\b|(?:::)?proptest::proptest!)""", re.M)
SOURCES = (".py", ".js", ".mjs", ".cjs", ".ts", ".mts", ".cts", ".jsx", ".tsx", ".rs")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
# Settings that make a trusted name start another program, or load other code into it.
SETTINGS = re.compile(r"PATH|PYTHON(?:PATH|HOME)|PYTEST_PLUGINS|NODE_(?:OPTIONS|PATH)|CARGO_(?:HOME|ALIAS_\w+)|RUSTC(?:_\w+)?|JAVA_TOOL_OPTIONS|CLASSPATH")
TLC_VALUES = {f"-{w}" for w in "aril checkpoint config coverage depth dfid dump dumpTrace fp fpbits fpmem inv invlevel lncheck loadTrace maxSetSize metadir postCondition recover seed teSpecOutDir userFile workers".split()}
# Settings from outside must not choose which tests run, load other code, or switch assert off.
DROPPED = re.compile(r"PYTEST_(?:ADDOPTS|PLUGINS|DISABLE_PLUGIN_AUTOLOAD)|NODE_(?:OPTIONS|PATH|TEST_CONTEXT)|PYTHON(?:HOME|OPTIMIZE|INSPECT|STARTUP|SAFEPATH|WARNINGS|BREAKPOINT)"
                     r"|CARGO_ALIAS_\w+|RUST_TEST_\w+|_?JAVA_(?:TOOL_)?OPTIONS|CLASSPATH|PLAYWRIGHT_JSON_OUTPUT\w*")
SHADOWS = STANDARD | {"pytest", "_pytest", "pluggy", "iniconfig", "packaging", "sitecustomize", "usercustomize"}
VERUS_FILTERS = re.compile(r"--(?:verify-(?:root|module|only-module|function)|no-verify|no-lifetime|no-trait-conflicts|no-erasure-check|exclude)\b")
NOT_LOADED = re.compile(r"collection failure|(?:ModuleNotFoundError|ImportError|SyntaxError|IndentationError)\b")

# Writes one outcome per test, with the file it came from and whether it failed only because code could not be loaded.
UNITTEST_REPORT = '''
import importlib, json, os, pathlib, sys, unittest
report, found, rank = os.environ.pop("FV_REPORT"), {}, ["passed", "skipped", "failed"]
def each(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite): yield from each(test)
        else: yield test
def tag(suite, file):                                # an inherited test belongs to the file that collected it
    for test in each(suite): test._fv_file = str(file)
    return suite
def save():
    pathlib.Path(report).write_text(json.dumps([[name, outcome, file, lost, bool(more)] for (name, file), (outcome, lost, *more) in found.items()]))
def note(test, outcome, err=None, asserted=False):
    test = getattr(test, "test_case", test)
    name, module = test.id(), type(test).__module__
    file = getattr(test, "_fv_file", None) or getattr(sys.modules.get(module), "__file__", None) or ""
    lost = module == "unittest.loader" or bool(err) and issubclass(err[0], (ImportError, SyntaxError))
    old = found.get((name, file), ["passed", False])
    found[name, file] = [max(old[0], outcome, key=rank.index), old[1] or lost, *(old[2:] or [True] * asserted)]
class Result(unittest.TextTestResult):
    def addSuccess(self, test): super().addSuccess(test); note(test, "passed")
    def addFailure(self, test, err): super().addFailure(test, err); note(test, "failed", err, True)
    def addError(self, test, err): super().addError(test, err); note(test, "failed", err)
    def addSkip(self, test, reason): super().addSkip(test, reason); note(test, "skipped")
    def addExpectedFailure(self, test, err): super().addExpectedFailure(test, err); note(test, "skipped")
    def addUnexpectedSuccess(self, test): super().addUnexpectedSuccess(test); note(test, "failed", None, True)
    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None: note(test, "failed", err, issubclass(err[0], test.failureException))
class Runner(unittest.TextTestRunner):
    resultclass = Result
    def run(self, test):
        result = super().run(test)
        save()
        return result
'''
# Does what python -m unittest does, and writes the report.
UNITTEST_MAIN = UNITTEST_REPORT + '''
class Loader(unittest.TestLoader):
    def loadTestsFromModule(self, module, **kw):
        return tag(super().loadTestsFromModule(module, **kw), getattr(module, "__file__", None) or "")
try:
    unittest.main(module=None, argv=["python -m unittest", *sys.argv[1:]], testRunner=Runner, testLoader=Loader())
except Exception:                                    # a test file with a syntax error ends unittest before any test
    found["loading the tests", ""] = ["failed", True]
    save()
    raise
'''
# Loads each file by path and puts its folder on sys.path, as pytest does.
UNITTEST_DRIVER = UNITTEST_REPORT + '''
suite, broken = unittest.TestSuite(), []
for given in map(pathlib.Path, sys.argv[1:]):
    for path in sorted(given.rglob("test*.py")) if given.is_dir() else [given]:
        top, parts = path.resolve().parent, [path.stem]
        while (top / "__init__.py").exists():
            parts.insert(0, top.name); top = top.parent
        if str(top) not in sys.path: sys.path.insert(0, str(top))
        try:
            module = importlib.import_module(".".join(parts))
            if pathlib.Path(module.__file__ or "").resolve() != path.resolve():
                raise ImportError("another module has the same name: " + str(module.__file__))
            suite.addTests(tag(unittest.defaultTestLoader.loadTestsFromModule(module), path))
        except unittest.SkipTest:
            found[str(path), str(path)] = ["skipped", False]
        except BaseException as exc:
            found[str(path), str(path)] = ["failed", True]; broken.append(f"cannot load {path}: {type(exc).__name__}: {exc}")
ok = Runner().run(suite).wasSuccessful() and not broken
print("\\n".join(broken), file=sys.stderr)
sys.exit(0 if ok else 1)
'''
# One JSON line per test. Unlike the built-in reports it says what is a suite, so an empty suite is not a test.
NODE_REPORTER = '''const said = (e) => e && (e.code === 'ERR_ASSERTION' || /AssertionError/.test(`${e.name} ${e.message} ${e.stack}`) || said(e.cause));
export default async function* (events) {
  const above = [];
  for await (const { type, data: d } of events) {
    if (type === 'test:start') { above.length = d.nesting; above.push(d.name); }
    else if (type === 'test:pass' || type === 'test:fail') yield JSON.stringify({ names: [...above.slice(0, d.nesting), d.name],
      suite: d.details?.type === 'suite', failed: type === 'test:fail', asserted: Boolean(said(d.details?.error)), file: d.entryFile ?? d.file ?? '',
      skipped: [d.skip, d.todo].some((x) => x === true || typeof x === 'string') }) + '\\n';
    else if (type === 'test:diagnostic' && !d.file && /^tests [0-9]+$/.test(d.message)) yield JSON.stringify({ total: +d.message.slice(6) }) + '\\n';
  }
}
'''


def requirement_ids(text: str) -> list[str]:
    """R1, R2... as whole tokens of letters and digits, so R1 is not found in R10."""
    return list(dict.fromkeys(t for t in re.findall(r"[^\W_]+", text) if re.fullmatch(r"R[0-9]+", t)))


def _shown(command) -> str:
    text = " ".join((shlex.join(map(str, command)) if isinstance(command, list) else str(command)).split())
    return text if len(text) <= 80 else text[:77] + "..."


# --- the check --------------------------------------------------------------

def _files(root: pathlib.Path, paths: list[str]):
    for rel in paths:
        path = root / rel
        yield from (p for p in sorted(path.rglob("*")) if p.suffix in SOURCES and p.is_file()) if path.is_dir() else (path,)


def _generates(path: pathlib.Path) -> bool:
    """Does this test file really use a tool that makes up inputs? A comment or a string that names one does not count."""
    text = path.read_text(errors="replace")
    if path.suffix != ".py":
        return bool(GENERATED.search(re.sub(r"^\s*/\*.*?\*/", "", text, flags=re.S | re.M)))
    try:
        nodes = list(ast.walk(ast.parse(text)))
    except (SyntaxError, ValueError):
        return False
    names = [a.name for n in nodes if isinstance(n, ast.Import) for a in n.names] + [n.module or "" for n in nodes if isinstance(n, ast.ImportFrom)]
    return any(n.split(".")[0] == "hypothesis" for n in names) or any(
        isinstance(n, ast.Call) and ast.unparse(n.func) in ("random.Random", "Random") and n.args and ast.unparse(n.args[0]) != "None" for n in nodes)


def problems(check: dict, root: pathlib.Path) -> list[str]:
    """What is wrong with the shape of one check. Empty when it can be run."""
    if not isinstance(check, dict):
        return ["a check must be an object with id, runner, kinds and paths"]
    root, out = pathlib.Path(root).resolve(), []
    name = check.get("id")
    if not isinstance(name, str) or not name.strip():
        out.append("the check needs an id")
    extra = sorted(map(str, set(check) - KEYS))
    if extra:
        out.append(f"unknown key {', '.join(extra)}: a check has only id, runner, kinds and paths")
    runner, kinds, paths = check.get("runner"), check.get("kinds"), check.get("paths")
    known = isinstance(runner, str) and runner in RUNNERS
    if not known:
        out.append(f"unknown runner {runner!r}: use one of {', '.join(RUNNERS)}")
    if not isinstance(kinds, list) or not kinds:
        out.append("kinds must list at least one kind of evidence")
        kinds = []
    every = {k for given in RUNNERS.values() for k in given}
    for kind in kinds:
        if not isinstance(kind, str) or kind not in every:
            out.append(f"unknown kind {kind!r}: use one of {', '.join(sorted(every))}")
        elif known and kind not in RUNNERS[runner]:
            out.append(f"{runner} cannot give {kind} evidence, only {', '.join(RUNNERS[runner])}")
    if not isinstance(paths, list) or not paths:
        return out + ["paths must list at least one file"]
    bad = len(out)
    for rel in paths:
        if not isinstance(rel, str) or not rel or "\0" in rel:
            out.append(f"{rel!r} is not a path")
        elif pathlib.PurePath(rel).is_absolute():
            out.append(f"{rel} is absolute: write it from the project folder")
        elif rel.startswith("-"):
            out.append(f"{rel} would be read as an option: rename it")
        elif not (root / rel).resolve().is_relative_to(root):
            out.append(f"{rel} leaves the project folder")
        elif not (root / rel).exists():
            out.append(f"{rel} does not exist")
    if len(out) > bad:
        return out
    if {"property", "stateful"} & {k for k in kinds if isinstance(k, str)} and \
            not any(_generates(p) for p in _files(root, paths)):
        out.append("a property or stateful check needs a test file that uses hypothesis, fast-check, proptest or a seeded random.Random(...)")
    if known:
        try:
            command(check, root)
        except ValueError as exc:
            out.append(str(exc))
    return out


def _crate(root: pathlib.Path, paths: list[str]) -> str | None:
    """The one Cargo.toml above every path, from root; None when no path has one."""
    found = {next((d for d in (root / rel, *(root / rel).parents) if d.is_relative_to(root) and (d / "Cargo.toml").is_file()), None)
             for rel in paths}
    if len(found) > 1:
        raise ValueError("the paths belong to different crates: write one check for each crate")
    crate = found.pop()
    return None if crate is None else (crate / "Cargo.toml").relative_to(root).as_posix()


def _verus_files(manifest: pathlib.Path) -> set[pathlib.Path]:
    """The files cargo verus checks: from the crate's first files, along each "mod name;", those that hold Verus code."""
    try:
        data = tomllib.loads(manifest.read_text())
        if data["package"]["metadata"]["verus"]["verify"] is not True:
            raise KeyError
    except (KeyError, TypeError):
        raise ValueError(f"{manifest.name} needs [package.metadata.verus] with verify = true, or verus checks nothing") from None
    base = manifest.parent
    first = [base / "src/lib.rs", base / "src/main.rs", *base.glob("src/bin/*.rs"), *base.glob("src/bin/*/main.rs"),
             *(base / t["path"] for t in [data.get("lib") or {}, *(data.get("bin") or [])] if t.get("path"))]
    seen, checked, todo = set(), set(), [(p, p.parent) for p in first]
    while todo:
        path, inside = todo.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        code = re.sub(r"/\*.*?\*/|//[^\n]*", "", path.read_text(errors="replace"), flags=re.S)
        if re.search(r"\bverus!|#\[(?:verifier::|verus_verify|verus_spec)", code):
            checked.add(path.resolve())
        for marks, name in re.findall(r"((?:#\[[^\]]*\]\s*)*)(?:pub(?:\([^)]*\))?\s+)?\bmod\s+(\w+)\s*;", code):
            if "cfg" in marks and "verus" not in marks:            # left out of the build that verus checks
                continue
            given = re.search(r'path\s*=\s*"([^"]+)"', marks)
            todo += [(path.parent / given[1], (path.parent / given[1]).parent)] if given else \
                [(inside / f"{name}.rs", inside / name), (inside / name / "mod.rs", inside / name)]
    return checked


def _tlc_config(root: pathlib.Path, places: list[str]) -> str:
    """Why a model check with this .cfg would check nothing. Empty when it names an invariant or a property."""
    words = r"CONSTANTS?|INVARIANTS?|PROPERT(?:Y|IES)|INIT|NEXT|SPECIFICATION|(?:ACTION_)?CONSTRAINTS?|SYMMETRY|VIEW|ALIAS|POSTCONDITION|CHECK_DEADLOCK"
    found = [root / p for p in places if (root / p).is_file()]
    if not found:
        return f"tlc needs {places[0]}, which says what to check"
    for path in found:
        text = re.sub(r"\(\*.*?\*\)|\\\*[^\n]*", "", path.read_text(errors="replace"), flags=re.S)
        if not re.search(rf"\b(?:INVARIANTS?|PROPERT(?:Y|IES))\s+(?!(?:{words})\b)\w+", text):
            return f"{path.name} names no INVARIANT or PROPERTY, so tlc would check nothing about the design; add one"
    return ""


def _java() -> str:
    places = [os.environ.get("JAVA_HOME", "/none"), "/opt/homebrew/opt/openjdk@21", "/opt/homebrew/opt/openjdk"]
    return next((f"{p}/bin/java" for p in places if os.access(f"{p}/bin/java", os.X_OK)), "java")


def _tool_places(root: pathlib.Path) -> list[pathlib.Path]:
    return [p / ".tools" for p in (root, *root.parents) if (p / ".tools").is_dir()]


def command(check: dict, root: pathlib.Path) -> list[str]:
    """The command for a check, to run in root. Raises ValueError when the paths do not fit the runner."""
    root, runner, paths = pathlib.Path(root).resolve(), check["runner"], check["paths"]
    python = ".venv/bin/python" if (root / ".venv").exists() else "python3"
    if runner == "pytest":
        return [python, "-m", "pytest", "-o", "addopts=", "-p", "no:cacheprovider", *paths]
    if runner == "unittest":
        return [python, "-c", UNITTEST_DRIVER, *paths]
    if runner == "node-test":                        # node reads each path as a pattern
        return ["node", "--test", *(re.sub(r"[\[*?]", r"[\g<0>]", p) for p in paths)]
    if runner == "playwright":                       # and Playwright as a regular expression
        return ["npx", "--no-install", "playwright", "test", "--reporter=json", "--retries=0", "--forbid-only",
                *(re.sub(r"[\\\[\](){}+*?^$|]", r"\\\g<0>", p) for p in paths)]
    if runner in ("cargo-test", "verus"):
        manifest = _crate(root, paths)
        where = [] if manifest in (None, "Cargo.toml") else ["--manifest-path", manifest]
        if runner == "verus":
            if manifest:
                loose = [p for p in paths if (root / p).resolve() not in _verus_files(root / manifest)]
                if loose:
                    raise ValueError(f"verus does not check {', '.join(loose)}: the crate does not include it, or it holds no verus! block")
                return ["cargo", "verus", "verify", *where]
            if len(paths) != 1 or not paths[0].endswith(".rs"):
                raise ValueError("verus needs a crate with a Cargo.toml, or exactly one .rs file")
            return ["verus", paths[0]]
        if manifest is None:
            raise ValueError("cargo-test needs a Cargo.toml above the paths")
        inside = [(root / p).relative_to((root / manifest).parent).parts for p in paths]
        named = [p[1].removesuffix(".rs") for p in inside if len(p) == 2 and p[0] == "tests" and p[1].endswith(".rs")]
        only = [a for n in dict.fromkeys(named) for a in ("--test", n)] if len(named) == len(paths) else []
        return ["cargo", "test", "--no-fail-fast", *where, *only]
    if runner == "tlc":
        models, configs = [p for p in paths if p.endswith(".tla")], [p for p in paths if p.endswith(".cfg")]
        if len(models) != 1 or len(configs) > 1 or len(models) + len(configs) != len(paths):
            raise ValueError("tlc needs exactly one .tla file and at most one .cfg file")
        config = configs[0] if configs else models[0].removesuffix(".tla") + ".cfg"
        wrong = _tlc_config(root, [config])
        if wrong:
            raise ValueError(wrong)
        jar = next((os.path.relpath(p / "tla2tools.jar", root) for p in _tool_places(root) if (p / "tla2tools.jar").is_file()),
                   ".tools/tla2tools.jar")
        return [_java(), "-cp", jar, "tlc2.TLC", "-workers", "auto", "-noGenerateSpecTE", "-config", config, models[0]]
    if runner == "prove":
        parts = pathlib.PurePosixPath(paths[0]).parts
        if len(paths) != 1 or len(parts) != 3 or parts[0] != "verification" or parts[2] != "PLAN.json":
            raise ValueError("prove needs exactly one path: verification/<name>/PLAN.json")
        return ["python3", str(HERE / "prove.py"), "--root", ".", "--name", parts[1]]
    raise ValueError(f"unknown runner {runner!r}")


# --- reading reports --------------------------------------------------------

def _test(name: str, outcome: str, extra: str = "", file: str = "", lost: bool = False, title: str | None = None, asserted: bool | None = None, trace: tuple[bool | None, list[str] | None] = (None, None)) -> dict:
    """One test. "file" is where it came from; "lost" means it failed only because code could not be loaded.

    title is the name without the file, because a file's name says nothing about a test. "asserted" tells a failed
    check of a result from a crash; None when the tool does not say. "server_error" and "page_errors": see _trace.
    """
    return {"id": name, "outcome": outcome, "requirements": requirement_ids(f"{name if title is None else title} {extra}"), "file": file, "lost": lost, "asserted": asserted, "server_error": trace[0], "page_errors": trace[1]}


def _title(name: str, module: str) -> str:
    """A dotted test name without its file and the folders before it."""
    return re.sub(rf"^(.*? \()?(?:\w+\.)*?{re.escape(module)}(?:\.|$)", lambda m: m[1] or "", name)


def _pytest_file(name: str, root: pathlib.Path, paths: list[str]) -> str:
    """The file that collected a test: the report calls tests/test_a.py::TestK "tests.test_a.TestK", even when TestK inherits the test."""
    parts = name.split(".")
    found = next((f for n in range(len(parts), 0, -1) for f in ["/".join(parts[:n]) + ".py"] if (root / f).is_file()), None)
    dotted = {p: pathlib.PurePosixPath(p).as_posix().removesuffix(".py").replace("/", ".") for p in paths}
    return found or next((p for p in sorted(paths, key=len, reverse=True) if f"{name}.".startswith(f"{dotted[p]}.")), "")


def _pytest_tests(xml: str, root: pathlib.Path, paths: list[str]) -> list[dict]:
    out = []
    failed_check = re.compile(r"(?:failed on \w+ with \")?(?:AssertionError|assert |Failed: )")
    for case in ET.fromstring(xml).iter("testcase"):
        bad = [e for tag in ("failure", "error") for e in case.findall(tag)]
        outcome = "failed" if bad else "skipped" if case.find("skipped") is not None else "passed"
        where, name = case.get("classname") or "", case.get("name") or ""
        file = _pytest_file(where or name, root, paths)
        out.append(_test("::".join(filter(None, (where, name))), outcome, file=file,
                         title=f"{_title(where, pathlib.PurePosixPath(file).stem) if file.endswith('.py') else where}::{name}" if where else "",
                         asserted=any(failed_check.match(m) or "ExceptionGroup" in m and "AssertionError" in (e.text or "") for e in bad for m in [e.get("message") or ""]),
                         lost=any(NOT_LOADED.match(e.get("message") or "") for e in bad)))
    return out


def _node_tests(report: str, root: pathlib.Path) -> list[dict]:
    out, ran, total = [], 0, None
    for e in map(json.loads, filter(None, report.split("\n"))):
        if "total" in e:
            total = e["total"]
            continue
        ran += not e["suite"]
        outcome = "failed" if e["failed"] else "skipped" if e["skipped"] else "passed"
        try:                                         # node reports a file that has no tests, or cannot be loaded, as one test
            whole_file = len(e["names"]) == 1 and (root / e["names"][0]).is_file()
        except (OSError, ValueError):
            whole_file = False
        if outcome != "passed" or not (e["suite"] or whole_file):
            out.append(_test(" > ".join(e["names"]), outcome, file=e["file"], lost=whole_file, title="" if whole_file else None, asserted=e["asserted"]))
    if ran != total:
        raise ValueError("the tests and the total disagree")
    return out


def _cargo_tests(output: str) -> list[dict]:
    outcome = {"ok": "passed", "FAILED": "failed", "ignored": "skipped"}
    out = [_test(name.removesuffix(" - should panic"), outcome[word])
           for name, word in re.findall(r"^test (.+) \.\.\. (ok|FAILED|ignored)(?:, .*)?$", output, re.M)]
    if tuple(sum(t["outcome"] == o for t in out) for o in outcome.values()) != _cargo_counts(output):
        raise ValueError("the test lines and the totals disagree")
    return out


def _cargo_files(out: str, err: str) -> list[str]:
    """The test targets that ran at least one test, as cargo names them: "tests/pricing.rs"."""
    targets = re.findall(r"^\s+(?:Running (?:unittests )?(.+) \(.+\)|Doc-tests \S.*())$", err, re.M)
    totals = re.findall(r"^test result: (?:ok|FAILED)\. (\d+) passed; (\d+) failed; (\d+) ignored;", out, re.M)
    if len(targets) != len(totals):
        raise ValueError("the test files and the totals disagree")
    return [target for (target, _), total in zip(targets, totals) if any(map(int, total))]


def _playwright_report(output: str) -> dict:
    decoder = json.JSONDecoder()
    for m in re.finditer(r"^\{", output, re.M):      # a web server may print before the report
        try:
            data = decoder.raw_decode(output, m.start())[0]
        except ValueError:
            continue
        if isinstance(data.get("suites"), list) and isinstance(data.get("stats"), dict):
            return data
    raise ValueError("no JSON report")


def _trace(results: list[dict]) -> tuple[bool | None, list[str] | None]:
    """What the trace of a browser test says: whether a server answered with an error (status 500 or more), and the errors
    that stopped a script of the page. None for what no trace says."""
    failed, thrown = None, None
    try:
        for a in (a for r in results for a in r.get("attachments") or [] if a.get("name") == "trace"):
            with zipfile.ZipFile(a["path"]) as z:
                for name in (n for n in z.namelist() if n.endswith((".network", ".trace"))):
                    lines = [json.loads(line) for line in z.read(name).decode().split("\n") if line.strip()]
                    if name.endswith(".network"):
                        failed = bool(failed) or any(e["snapshot"]["response"]["status"] >= 500 for e in lines if e.get("type") == "resource-snapshot")
                    else:
                        errors = [e["params"]["error"] for e in lines if e.get("type") == "event" and e.get("method") == "pageError"]
                        thrown = (thrown or []) + [": ".join(filter(None, (x.get("name"), x.get("message")))) or json.dumps(e) for e in errors for x in [e.get("error") or {}]]
    except (*UNREADABLE, zipfile.BadZipFile):
        return None, None
    return failed, thrown


def _playwright_tests(report: dict) -> list[dict]:
    out = []

    def walk(suite, above, file):
        above = [*above, str(suite.get("title"))]
        for spec in suite.get("specs") or []:
            for t in spec["tests"]:
                status = t.get("status")             # "flaky" failed at least once, so it failed
                outcome = "skipped" if status == "skipped" or (status == "expected" and t.get("expectedStatus") != "passed") else \
                    "passed" if status == "expected" else "failed"
                name = " > ".join([*above, str(spec.get("title"))]) + (f" [{t['projectName']}]" if t.get("projectName") else "")
                said = [ANSI.sub("", str(e.get("message"))) for r in t.get("results") or [] for e in [*(r.get("errors") or []), r.get("error")] if e]
                # Not from the whole message: an excerpt of the test can follow, with "3 | " before each line. After an expect with a message of its own, "expect(" starts a later line.
                first = [m.strip().split("\n")[0] for m in said] + [line for m in said for line in m.split("\n") if line.startswith("expect(")]
                out.append(_test(name, outcome, " ".join(map(str, spec.get("tags") or [])), file, title=" > ".join([*above[1:], str(spec.get("title"))]),
                                 asserted=any("expect(" in m or "AssertionError" in m for m in first) if said else None, trace=_trace(t.get("results") or [])))
        for inner in suite.get("suites") or []:
            walk(inner, above, file)
    for suite in report["suites"]:
        walk(suite, [], os.path.join((report.get("config") or {}).get("rootDir") or "", suite.get("file") or ""))
    return out


def _prove_tests(evidence: pathlib.Path) -> list[dict]:
    outcome = {"proved": "passed", "confirmed": "passed", "trusted": "skipped"}
    return [_test(f"{f['file']}::{f['name']}", outcome.get(f["status"], "failed"))
            for path in sorted(evidence.glob("proof.*.json")) for f in json.loads(path.read_text())["functions"]
            if f["status"] != "no_contract"]


# --- reading printed output -------------------------------------------------
# Each returns (passed, failed, skipped), or raises ValueError when the output has no result.

def _pytest_counts(output: str) -> tuple[int, int, int]:
    lines = re.findall(r"^(?:=+ )?((?:\d+ [a-z ]+, )*\d+ [a-z ]+|no tests ran) in [\d.]+s(?: \([\d:]+\))?(?: =+)?$", output, re.M)
    if not lines:
        raise ValueError
    n = {word: int(count) for count, word in re.findall(r"(\d+) ([a-z]+)", lines[-1])}
    return (n.get("passed", 0) + n.get("xpassed", 0), n.get("failed", 0) + n.get("error", 0) + n.get("errors", 0),
            n.get("skipped", 0) + n.get("xfailed", 0))


def _unittest_counts(output: str) -> tuple[int, int, int]:
    found = re.findall(r"^Ran (\d+) tests? in [\d.]+s\n\n(?:OK|FAILED|NO TESTS RAN)(?: \((.*)\))?$", output, re.M)
    if not found:
        raise ValueError
    n = {word: int(count) for word, count in re.findall(r"([a-z ]+)=(\d+)", found[-1][1])}
    n = {word.strip(): count for word, count in n.items()}
    failed = n.get("failures", 0) + n.get("errors", 0) + n.get("unexpected successes", 0)
    skipped = n.get("skipped", 0) + n.get("expected failures", 0)
    return max(int(found[-1][0]) - failed - skipped, 0), failed, skipped


def _node_counts(output: str) -> tuple[int, int, int]:
    names = ("tests", "suites", "pass", "fail", "cancelled", "skipped", "todo")
    found = re.findall("".join(rf"^\s*(?:ℹ|#|<!--) {n} (\d+)(?: -->)?\n" for n in names), output + "\n", re.M)
    if not found:
        raise ValueError
    _, _, passed, failed, cancelled, skipped, todo = map(int, found[-1])
    # node reports a file without tests as one passed test named after the file
    empty = re.findall(r"^\s*(?:✔ .*\.[cm]?[jt]sx? \([\d.]+ms\)|ok \d+ - .*\.[cm]?[jt]sx?|<testcase name=\"[^\"]*\.[cm]?[jt]sx?\".*/>)$", output, re.M)
    return max(passed - len(empty), 0), failed + cancelled, skipped + todo


def _cargo_counts(output: str) -> tuple[int, int, int]:
    found = re.findall(r"^test result: (?:ok|FAILED)\. (\d+) passed; (\d+) failed; (\d+) ignored;", output, re.M)
    if not found:
        raise ValueError
    return tuple(sum(map(int, column)) for column in zip(*found))


def _playwright_counts(output: str) -> tuple[int, int, int]:
    try:
        tests = _playwright_tests(_playwright_report(output))
        return tuple(sum(t["outcome"] == o for t in tests) for o in ("passed", "failed", "skipped"))
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    last = {}
    for m in re.finditer(r"^  (\d+) (failed|interrupted|flaky|skipped|did not run|passed(?= \([\d.]+m?s?[^)]*\)$))", output, re.M):
        last[m[2]] = (m.start(), int(m[1]))
    if not last:
        raise ValueError
    n = {word: count for word, (_, count) in last.items()}
    if "passed" in last and last["passed"][0] != max(at for at, _ in last.values()):
        n["passed"] = 0                              # the real total comes last; this one was printed by a test
    return n.get("passed", 0), sum(n.get(w, 0) for w in ("failed", "interrupted", "flaky")), n.get("skipped", 0) + n.get("did not run", 0)


def _verus_counts(output: str) -> tuple[int, int, int]:
    found = [(int(v), int(e)) for v, e in re.findall(r"^verification results:: (\d+) verified, (\d+) errors?\b", output, re.M)]
    if not found:
        raise ValueError
    errors = sum(e for _, e in found)
    if re.search(r"^\s+(?:Checking|Compiling) vstd v", output, re.M):       # cargo verifies the library first; that is not our code
        found = found[1:]
    return sum(v for v, _ in found), errors, 0


def _tlc_counts(output: str, exit_code: int) -> tuple[int, int, int]:
    states = re.findall(r"([\d,]+) distinct states? found", output)
    if "Model checking completed. No error has been found." in output and states:
        return int(states[-1].replace(",", "")), 0, 0
    if 10 <= exit_code <= 14 and re.search(r"^Error: ", output, re.M):       # TLC's exit codes for a broken property
        return 0, 1, 0
    raise ValueError


def _prove_counts(output: str) -> tuple[int, int, int]:
    states = re.findall(r"^  \S.*::\S+: ([a-z_]+)$", output, re.M)
    if not states:
        raise ValueError
    passed, trusted = sum(s in ("proved", "confirmed") for s in states), states.count("trusted")
    return passed, len(states) - passed - trusted - states.count("no_contract"), trusted


COUNTS = {"pytest": _pytest_counts, "unittest": _unittest_counts, "node-test": _node_counts, "cargo-test": _cargo_counts,
          "playwright": _playwright_counts, "verus": _verus_counts, "prove": _prove_counts}
UNREADABLE = (OSError, ValueError, KeyError, TypeError, AttributeError, ET.ParseError)
NOTHING = {"verus": "no function was verified", "prove": "no function was proved", "tlc": "no states were checked"}


def _own(path: pathlib.Path, root: pathlib.Path) -> bool:
    """Is this file the project's own, rather than an installed dependency? Then it can print any result it likes."""
    for p, installed in ((pathlib.Path(os.path.abspath(path)), r"(?:^|/)(?:\.venv|\.tools|node_modules/\.bin)/"),
                         (path.resolve(), r"(?:^|/)(?:\.venv|\.tools|node_modules)/")):
        if p.is_relative_to(root) and not re.search(installed, p.relative_to(root).as_posix()):
            return True
    return False


def _swapped(programs: list[str], root: pathlib.Path, env: dict, python_module: bool = False, cargo: str = "", python: bool = False) -> str:
    """Why these names would not start the installed tools. Empty when they would."""
    path = env.get("PATH", "")
    for name in programs:
        places = [root / name] if "/" in name else [root / (folder or ".") / name for folder in path.split(os.pathsep)]
        place = places[0] if "/" in name else next((p for p in places if p.is_file() and os.access(p, os.X_OK)), None)
        if place is not None and _own(place, root):
            return f"{name} is a program inside the project, which can print any result; use the installed tool, or one in .venv, node_modules/.bin or .tools"
    copied = env.get("FV_COPY") == str(root)         # there bare pytest also finds the project's folders first
    if copied and python and not (python_module and standard_name(root, SHADOWS)) and hidden_module(env, SHADOWS):
        return hidden_module(env, SHADOWS)
    if python_module:
        for folder in {root, *(root / p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p)}:
            p = standard_name(folder, SHADOWS) if _own(folder / "x", root) else None
            if p:
                return f"{p.relative_to(root)} hides the module with the same name that the test runner needs; rename it"
    for folder in (root, *root.parents) if cargo else ():
        for p in (folder / ".cargo/config.toml", folder / ".cargo/config"):
            try:
                if p.is_file() and cargo in tomllib.loads(p.read_text()).get("alias", {}):
                    return f"{os.path.relpath(p, root)} gives cargo {cargo} another meaning; remove that alias"
            except (OSError, ValueError, TypeError, AttributeError):
                return f"{os.path.relpath(p, root)} cannot be read, so cargo {cargo} may have another meaning; fix that file"
    return ""


def _tool(words: list[str], root: pathlib.Path, env: dict | None = None) -> tuple[str | None, str]:
    """The runner a command starts, or None, and why its result would not count.

    Only the program itself counts, never what a shell might start.
    """
    command, words, programs, env = words, list(words), [], os.environ if env is None else env
    refuse = lambda why: (None, f"`{_shown(command)}` proves nothing: {why}")  # noqa: E731
    if words and pathlib.PurePath(words[0]).name == "env":
        programs.append(words.pop(0))
        while words and re.match(r"\w+=", words[0]):
            setting = words.pop(0).split("=")[0]
            if SETTINGS.fullmatch(setting):
                return refuse(f"it sets {setting}, which can swap the tool for another program; run it without that")
    if words[:2] in (["uv", "run"], ["poetry", "run"]):
        programs.append(words[0])
        words = words[2:]
    elif words[:1] == ["npx"]:
        programs.append("npx")
        words = words[2:] if words[1:2] in (["--no-install"], ["--no"]) else words[1:]
    if not words:
        return None, ""
    programs.append(words[0])
    name, args = pathlib.PurePath(words[0]).name, words[1:]
    tool, module, cargo, wrong = None, False, "", ""
    if name in ("pytest", "py.test"):
        tool = "pytest"
    elif re.fullmatch(r"python[\d.]*", name):
        while args and re.fullmatch(r"-[BuIEsS]+|-[XW]\S*", args[0]):
            args = args[2:] if args[0] in ("-X", "-W") else args[1:]
        if args[:1] == ["-m"]:
            tool, module = args[1] if args[1:2] in (["pytest"], ["unittest"]) else None, True
        elif args and (root / args[0]).resolve() == HERE / "prove.py":
            tool = "prove"
    elif name == "node":
        while args and args[0].startswith("-"):
            if args[0] == "--test":
                tool = "node-test"
                break
            if re.match(r"-[ep]|--(eval|print)\b", args[0]):
                break
            args = args[2:] if args[0] in ("--import", "-r", "--require", "--loader", "--experimental-loader", "-C", "--conditions") else args[1:]
    elif name == "cargo":
        args = args[1:] if args and args[0].startswith("+") else args
        cargo = args[0] if args else ""
        tool = {"test": "cargo-test", "t": "cargo-test", "verus": "verus"}.get(cargo)
        programs += ["cargo-verus"] * (cargo == "verus")
    elif name == "java":
        classes = env.get("CLASSPATH") or "."
        while args and args[0].startswith("-") and args[0] != "-jar":
            if args[0] in ("-cp", "-classpath", "--class-path"):
                classes, args = "".join(args[1:2]), args[1:]
            elif args[0].startswith("--class-path="):
                classes = args[0].split("=", 1)[1]
            args = args[1:]
        if args[:1] == ["-jar"] and args[1:] and pathlib.PurePath(args[1]).name.startswith("tla2tools"):
            tool, args = "tlc", args[1:]
            programs.append(args[0] if "/" in args[0] else f"./{args[0]}")
        elif args[:1] == ["tlc2.TLC"]:
            for place in classes.split(os.pathsep):  # java takes the first TLC it finds, so what follows the real one is harmless
                if _own(root / place, root):
                    return refuse(f"java looks for TLC in {place or '.'} first, which is inside the project; put .tools/tla2tools.jar first in -cp")
                if pathlib.PurePath(place).name.startswith("tla2tools"):
                    break
            tool = "tlc"
    elif name == "playwright":
        tool = "playwright" if args[:1] == ["test"] else None
    elif name in ("verus", "tlc"):
        tool, args = name, ["", *args]
    if tool is None:
        return None, ""
    swapped = _swapped(programs, root, env, module, cargo, tool in ("pytest", "unittest"))
    if swapped:
        return refuse(swapped)
    if tool == "verus":
        flag = next((m[0] for m in map(VERUS_FILTERS.match, args) if m), "")
        wrong = flag and f"{flag} leaves code unchecked; run verus without it"
    elif tool == "tlc":
        given = args[args.index("-config") + 1:][:1] if "-config" in args else []
        free = [a for before, a in zip(args, args[1:]) if not a.startswith("-") and before not in TLC_VALUES]
        spec = next((a for a in args[1:] if a.endswith(".tla")), None) or \
            next((a for a in args[1:] if not a.startswith("-") and (root / f"{a}.tla").is_file()), None) or (free[-1] if free else "MODEL")
        beside = pathlib.PurePath(spec).parent
        wrong = _tlc_config(root, [given[0], f"{given[0]}.cfg", str(beside / given[0])] if given else [spec.removesuffix(".tla") + ".cfg"])
    return tool, wrong


def recognise(command: list[str], output: str, exit_code: int, root: pathlib.Path | str = ".", env: dict | None = None) -> dict:
    """What a command someone else built really ran in root. "problem" is empty only when the tool reported at least one passed or failed check.

    This reads printed text, which the code under test can imitate. run_command reads a report where the tool writes one.
    """
    listed = isinstance(command, list) and all(isinstance(w, str) for w in command)
    tool, wrong = _tool(command, pathlib.Path(root).resolve(), env) if listed else (None, "")
    out = {"tool": tool, "passed": 0, "failed": 0, "skipped": 0, "problem": wrong}
    if tool is None:
        out["problem"] = wrong or f"`{_shown(command)}` is not a verifier or test runner this plugin can read, so it proves nothing; run the tool directly"
    if out["problem"]:
        return out
    text = ANSI.sub("", output).replace("\r\n", "\n")
    try:
        counts = _tlc_counts(text, exit_code) if tool == "tlc" else COUNTS[tool](text)
    except ValueError:
        out["problem"] = f"{tool} exited {exit_code} and printed no result this plugin can read; read its output and run it again"
        return out
    return _counted(out, counts)


def _counted(out: dict, counts) -> dict:
    out.update(zip(("passed", "failed", "skipped"), counts))
    if not out["passed"] and not out["failed"]:
        out["problem"] = "every test was skipped" if out["skipped"] else NOTHING.get(out["tool"], "no tests ran")
    return out


def run_command(command: list[str], root: pathlib.Path, timeout: float = 300, env: dict | None = None) -> tuple[int, str, str, dict]:
    """Run a command someone else built: (exit code, stdout, stderr, what recognise() says plus "lost").

    pytest, unittest, node and Playwright also write a report, and only that counts: a test can print a false total.
    "lost" is the number of failures where code could not be loaded, so nothing was checked.
    For a copy of a project, env is common.copy_env(...).
    """
    root = pathlib.Path(root).resolve()
    env = {k: v for k, v in (os.environ if env is None else env).items() if k != "NODE_TEST_CONTEXT"}
    tool, wrong = _tool(command, root, env)
    with tempfile.TemporaryDirectory(prefix="fv-run-") as tmp:
        report, actual = pathlib.Path(tmp) / "report", list(command)
        if wrong or tool not in ("pytest", "unittest", "node-test", "playwright"):
            report = None
        elif tool == "pytest":
            actual += _pytest_report(report)
        elif tool == "unittest":
            at = actual.index("-m")
            actual[at:at + 2] = ["-c", UNITTEST_MAIN]
            env["FV_REPORT"] = str(report)
        elif tool == "node-test":
            at = next(i for i, w in enumerate(actual) if pathlib.PurePath(w).name == "node") + 1
            named, sent = (sum(w.split("=")[0] == f"--test-reporter{x}" for w in actual) for x in ("", "-destination"))
            actual[at:at] = [*_node_report(report), *(["--test-reporter=spec"] if not named else []),
                             *(["--test-reporter-destination=stdout"] if sent < max(named, 1) else [])]
        else:
            actual.append("--reporter=list,json")
            env["PLAYWRIGHT_JSON_OUTPUT_NAME"] = str(report)
        code, out, err = run_bounded(actual, root, env, timeout)
        found = {**recognise(command, out + err, code, root, env), "lost": 0}
        if tool == "pytest" and report and report.is_file():       # ours came last, so pytest did not write the one the command asks for
            for w, after in zip(command, [*command[1:], ""]):
                asked = re.fullmatch(r"--junit-?xml(?:=(.*))?", w)
                if asked and (asked[1] or after):
                    mine = root / pathlib.Path(asked[1] or after).expanduser()
                    mine.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(report, mine)
        if report:
            paths = [p for before, w in zip(["", *command], command) for p in [w.split("::")[0]]
                     if p.endswith(SOURCES) and before not in ("--import", "-r", "--require", "--loader", "--experimental-loader") and (root / p).is_file()]
            found.update(passed=0, failed=0, skipped=0, problem="")
            try:
                tests, _, other = _read(tool, paths, root, code, out, err, report)
            except UNREADABLE:
                found["problem"] = f"{tool} exited {code} and left no result this plugin can read; read its output and run it again"
            else:
                _counted(found, [sum(t["outcome"] == o for t in tests) for o in ("passed", "failed", "skipped")])
                found["lost"] = sum(t["lost"] for t in tests)
                found["problem"] = found["problem"] or "; ".join(other)
    return code, out, err, found


def tool_path(command: list[str], root: pathlib.Path, env: dict | None = None) -> str:
    """Where the programs of a command were found, so a person can see whether they are the real ones."""
    path, first = (os.environ if env is None else env).get("PATH"), next((w for w in command if w != "env" and "=" not in w), "")
    names = [first, *(["cargo-verus"] if pathlib.PurePath(first).name == "cargo" and "verus" in command else []), *(str((root / w).resolve()) for w in command if w.endswith("tla2tools.jar")),
             *(str((t / "polyglot").resolve()) for t in _tool_places(root)[:1] if any(pathlib.PurePath(w).name == "prove.py" for w in command))]
    text = ", ".join(shutil.which(n, path=path) or n for n in names if n)
    return text.replace(str(root), ".").replace(str(pathlib.Path.home()), "~")       # evidence is often published


# --- running ----------------------------------------------------------------

def _pytest_report(report: pathlib.Path) -> list[str]:
    return ["--rootdir=.", f"--junitxml={report}"]   # test names then start at the project folder


def _node_report(report: pathlib.Path) -> list[str]:
    reporter = report.with_name("reporter.mjs")
    reporter.write_text(NODE_REPORTER)
    return [f"--test-reporter={reporter}", f"--test-reporter-destination={report}"]


def run(check: dict, root: pathlib.Path, timeout: float = 300, env: dict | None = None, each: float = 0) -> dict:
    """Run one check in root and report what really happened. ok only when something passed and nothing else happened.

    For a copy of a project, env is common.copy_env(...), and common.escaped(...) must be empty afterwards.
    each: the seconds each Playwright test may take; then a trace is kept too, which shows whether the server failed. On the
    command line both count for more than the project's settings.
    """
    root = pathlib.Path(root).resolve()
    given = check if isinstance(check, dict) else {}
    result = {"id": given.get("id"), "runner": given.get("runner"), "kinds": given.get("kinds"), "command": [], "ok": False,
              "problems": problems(check, root), "tests": [], "test_files": [], "asserted": [], "server_errors": [], "page_errors": [], "tool_path": "", "counts": {"passed": 0, "failed": 0, "skipped": 0},
              "duration_sec": 0.0, "output_tail": ""}
    if result["problems"]:
        return result
    runner, found = check["runner"], result["problems"]
    cmd = result["command"] = command(check, root)
    if runner == "tlc" and not (root / cmd[2]).is_file():
        found.append("tla2tools.jar was not found; ask a person to put it in .tools/")
        return result
    env = {k: v for k, v in (os.environ if env is None else env).items() if not DROPPED.fullmatch(k)}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if runner == "verus":
        env["PATH"] = os.pathsep.join([*(str(p) for t in _tool_places(root) for p in sorted(t.glob("verus-*"))), env.get("PATH", "")])
    result["tool_path"] = tool_path(cmd, root, env)
    swapped = _swapped([cmd[0], *(["cargo-verus"] if cmd[:2] == ["cargo", "verus"] else [])], root, env,
                       runner in ("pytest", "unittest"), cmd[1] if cmd[0] == "cargo" else "", runner in ("pytest", "unittest"))
    if swapped:
        found.append(swapped)
        return result
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="fv-run-") as tmp:
        report = pathlib.Path(tmp) / "report"
        actual = {"pytest": [*cmd[:3], *_pytest_report(report), *cmd[3:]],
                  "node-test": [cmd[0], *_node_report(report), *cmd[1:]],
                  "playwright": [*cmd[:4], f"--output={tmp}/results", *([f"--timeout={each * 1000:.0f}", "--trace=on"] if each else []), *cmd[4:]],
                  "tlc": [*cmd[:4], "-metadir", tmp, *cmd[4:]]}.get(runner, cmd)
        evidence = root / "verification" / cmd[-1] / "evidence"
        if runner == "unittest":
            env["FV_REPORT"] = str(report)
        if runner == "playwright":
            env["PLAYWRIGHT_JSON_OUTPUT_NAME"] = str(report)
        if runner == "prove":                        # what is there afterwards must come from this run
            for old in evidence.glob("proof.*.json"):
                old.unlink()
        try:
            code, out, err = run_bounded(actual, root, env, timeout)
        except OSError as exc:
            found.append(f"cannot run {cmd[0]}: {exc.strerror or exc}; install it, or ask a person to")
            return result
        finally:
            result["duration_sec"] = round(time.monotonic() - started, 3)
        result["output_tail"] = tail((out + err).replace(str(root), "."))
        if code == 124 and "TIMEOUT after" in err:
            found.append(f"it ran longer than {timeout:g} seconds and was stopped; make it faster or allow more time")
            return result
        try:
            tests, counts, other = _read(runner, check["paths"], root, code, ANSI.sub("", out), ANSI.sub("", err), report, evidence)
        except UNREADABLE as exc:
            detail = f" ({exc})" if type(exc) is ValueError and str(exc) else ""
            found.append(f"{runner} exited {code} and left no result this plugin can read{detail}; read output_tail")
            return result
    result["tests"] = [{k: t[k] for k in ("id", "outcome", "requirements")} for t in tests]
    result["test_files"] = [os.path.relpath((root / t["file"]).resolve(), root) if t["file"] else "" for t in tests]       # one for each test; empty when the tool does not say
    result["asserted"] = [t.get("asserted") for t in tests]       # whether a failed test failed on a check of a result; None when the tool does not say
    result["server_errors"], result["page_errors"] = ([t.get(k) for t in tests] for k in ("server_error", "page_errors"))
    result["counts"] = counts or {o: sum(t["outcome"] == o for t in result["tests"]) for o in result["counts"]}
    passed, failed, skipped = (result["counts"][o] for o in ("passed", "failed", "skipped"))
    if failed:
        found.append(f"{failed} failed; fix the code, or the test if it contradicts the plan")
    if skipped:
        found.append(f"{skipped} skipped; a skipped test shows nothing, so make it run or remove it")
    if not passed and not failed and not skipped:
        found.append(f"{NOTHING.get(runner, 'no tests ran')}; check that the paths hold what this check should run")
    if code and not failed:
        found.append(f"{runner} exited {code} without naming a failed test; read output_tail")
    found += other
    result["ok"] = not found and passed > 0
    return result


def _read(runner, paths, root, code, out, err, report, evidence=None) -> tuple[list[dict], dict | None, list[str]]:
    """The tests, the counts when they are not simply the number of tests, and any other problem."""
    other, files = [], None
    if runner == "pytest":
        tests = _pytest_tests(report.read_text(), root, paths)
    elif runner == "unittest":
        tests = [_test(name, outcome, file=file, lost=lost, asserted=asserted,
                       title="" if name.startswith("unittest.loader.") or "/" in name or (root / name).is_file() else _title(name, pathlib.PurePath(file).stem))
                 for name, outcome, file, lost, asserted in json.loads(report.read_text())]
    elif runner == "node-test":
        tests = _node_tests(report.read_text(), root)
    elif runner == "playwright":
        data = _playwright_report(ANSI.sub("", report.read_text()))
        tests, other = _playwright_tests(data), [f"{e.get('message') or e}" for e in data.get("errors") or [] if isinstance(e, dict)]
    elif runner == "cargo-test":                     # cargo has no report: this is its printed text
        tests, base = _cargo_tests(out), root / (_crate(root, paths) or "Cargo.toml")
        files = [base.parent / f for f in _cargo_files(out, err) if f]
        paths = [p for p in paths if (root / p).parent == base.parent / "tests"]        # it names no other file
    elif runner == "prove":
        return _prove_tests(evidence), None, []
    else:
        passed, failed, skipped = _tlc_counts(out + err, code) if runner == "tlc" else _verus_counts(out + err)
        tests = [_test(p, "failed" if failed else "passed") for p in paths if not p.endswith(".cfg")] if passed or failed else []
        return tests, {"passed": passed, "failed": failed, "skipped": skipped}, []
    ran = [(root / f).resolve() for f in (files if files is not None else [t["file"] for t in tests if t["file"]])]
    empty = [p for p in paths if not any(f.is_relative_to((root / p).resolve()) for f in ran)] if tests else []
    return tests, None, other + [f"{p} holds no test that ran; add one, or take it off the list" for p in empty]
