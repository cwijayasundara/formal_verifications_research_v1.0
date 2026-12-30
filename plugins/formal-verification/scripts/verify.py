#!/usr/bin/env python3
"""Recheck everything a plan asks for, and say plainly whether the code does it.

  verify.py lock --root . --name <name> [--reason TEXT]     once the tests are finished, before the code exists
  verify.py run --root . --name <name> [--quick]            after the code is written; exit 0 only for VERIFIED
  verify.py run ... --ci --base REF --pr-reviews F --pr-head S --pr-author L

Every check runs again, in a clean copy, and the verdict comes from this run only: no saved result is read. Test
strength counts how many small changes to the code the tests notice. An agent with a shell can forge local files,
so a local verdict keeps honest work honest, and the same command in CI, with a GitHub review, is the real gate.

What it cannot see: code and tests share a process, so code can notice the copy it is checked in (FV_COPY is set) and
behave there; code can list the answers to the examples, which property tests make much harder; a test that fails
once in hundreds of runs can pass both runs here. A person still has to read the code.
"""
from __future__ import annotations

import argparse
import ast
import datetime
import hashlib
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys
import tempfile
from decimal import Decimal

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import approve  # noqa: E402
import guard  # noqa: E402
import lean  # noqa: E402
import page_strength  # noqa: E402
import plan as core  # noqa: E402
import plan_build  # noqa: E402
import prove  # noqa: E402
import runners  # noqa: E402
import test_gap  # noqa: E402
from common import CopyError, copy_env, escaped, md_table, sha256_file, workspace_copy, write_json  # noqa: E402

ENOUGH = 0.8
MOST = 40                                            # changes tried in one file
MOST_AGAIN, PAGES_AGAIN = 200, 40                    # more changes tried in one file, or page file, when tests changed after the lock
HEAVY = {"browser", "model", "proof"}                # what --quick leaves out
GENERATED = {"property", "stateful"}                 # kinds that need made-up inputs
MEASURED, PAGES, SPECS, CONFIG, DOCUMENT = plan_build.MEASURED, plan_build.PAGES, plan_build.SPECS, plan_build.CONFIG, plan_build.DOCUMENT
DATA = (".json", ".csv", ".txt", ".yaml", ".yml")
CODE = core.CODE_SUFFIXES | {".sh", ".html", ".css", ".vue", ".svelte"}
INSTALLED = ("node_modules", ".venv", "venv", ".tools", ".git", "site-packages")
BUILT = {"__pycache__", "target", "dist", "build", "out", "coverage", "htmlcov", "playwright-report", "test-results", "blob-report", ".next", ".tox", ".nox",
         ".mypy_cache", ".pytest_cache", ".ruff_cache", ".hypothesis", ".claude"}
# What the plugin itself keeps under verification/. Tests may not take expected values from the first group.
OWN = r"PLAN\.json|LOCK\.json|RESULT\.(?:json|md)|app-test(?:/.*)?|evidence(?:/.*)?"
KEPT = re.compile(rf"verification/(?:(?:approvers|gate|quality|reviews)\.json|[^/]+/(?:{OWN}|checks\.json|(?:PLAN|REPORT)\.html|(?:boundaries|DECISIONS|VERDICT|plan-responses|assessment|preflight|oracles"
                  r"|trust-config|mutation-plan|proof-hints|approved_equivalents)\.json|(?:INTENT|INTENT_ARTIFACT|PREFLIGHT|ASSESSMENT|ORACLES|SPEC|SPEC_REVIEWS|VERIFICATION|RECEIPT)\.md|plans/.*))", re.S)
CASES = re.compile(r"verification/[^/]+/(?:boundaries|oracles)\.json")      # kept by the plugin, but made for tests to read
INSIDE = re.compile(r"""(?:^|[/\\'"`])verification[/\\'"`]""", re.M)          # a path below verification/, not the word in a sentence
# Prints a TypeScript file without its types.
BARE = "process.stdout.write(require('node:module').stripTypeScriptTypes(require('node:fs').readFileSync(process.argv[1], 'utf8')))"
QUICK_PASSED = 3                                     # not 0, which means VERIFIED
PROOF_NOTE = '"Proof" covers only the requirements with a proof check. Everything else was tested, not proved.'
CI_NOTE = "This result was made in CI, from the files that were pushed. A branch can be rewritten, so git cannot show that the tests came before the code, " \
    "or that nobody changed them on the way. Whoever reviews the pull request must also read the tests."
LIMIT_NOTE = "This result was made on one computer, where files can be changed by hand. The same command in CI, with a GitHub review, is the real gate."
BLIND_NOTE = "Code that is written to fool the checks can still pass: it can notice that it is being checked, or list the answers to the examples. " \
    "Property tests make that much harder. A test that fails very rarely can also slip through."


class Stop(Exception):
    """Nothing more can be checked. Each argument is a plain reason."""


# --- plan, checks and lock --------------------------------------------------

def need_git(root: pathlib.Path) -> None:
    if core._git(root, "rev-parse", "--git-dir")[0] != 0:
        raise Stop("this folder is not in a git repository, or git is not installed. Run git init, commit the project, and try again")
    if not core._git_head(root):
        raise Stop("this git repository has no commits yet. Commit the project, name that commit in the plan's source_commit, and try again")


def read_plan(root: pathlib.Path, name: str) -> tuple[dict, list[str]]:
    """The plan and what is wrong with it. Raises Stop when its requirements cannot be used."""
    if not re.fullmatch(r"[\w-]+", name):
        raise Stop("the plan name may only have letters, digits, _ and -")
    try:
        plan = core.load_plan(root / "verification" / name)
        found = core.validate(plan)
        if not found and plan.get("profile") != plan_build.PROFILE:
            found = ['the plan needs "profile": "build", which says which checks each requirement needs']
        found += [f"{r['id']}: write the requirement id as R and a number, such as R1, so tests can name it"
                  for r in (plan["requirements"] if not found else []) if runners.requirement_ids(str(r["id"])) != [r["id"]]]
        if found:
            raise Stop(*(f"the plan has a problem: {f}" for f in found))
        out = [f"a decision is still open: {b}" for b in plan_build.blocking(plan)]
        if core.effective_state(plan) != "approved":
            out.append("the plan is not approved as it is now. Ask a person to read the brief and approve it")
        if not plan.get("source_commit"):
            out.append("the plan has no source_commit, so changes nobody planned cannot be found. Set it to the commit the work starts from, and have the plan approved again")
    except core.PlanError as exc:
        raise Stop(str(exc)) from None
    except (AttributeError, KeyError, TypeError, ValueError, OSError) as exc:
        raise Stop(f"PLAN.json could not be checked, so fix its shape ({type(exc).__name__}: {exc})") from None
    return plan, out


def read_checks(root: pathlib.Path, name: str) -> list[dict]:
    path = root / "verification" / name / "checks.json"
    shown = path.relative_to(root).as_posix()
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise Stop(f"{shown} cannot be read ({exc}). plan-test-writer writes it with the tests") from None
    checks = data.get("checks") if isinstance(data, dict) and data.get("schema") == "checks/v1" else None
    if not isinstance(checks, list) or not checks:
        raise Stop(f'{shown} must be {{"schema": "checks/v1", "checks": [...]}} with at least one check')
    found = [f"check {c.get('id') if isinstance(c, dict) else c!r}: {p}" for c in checks for p in runners.problems(c, root)]
    ids = [c.get("id") for c in checks if isinstance(c, dict)]
    found += [f"two checks have the id {i}" for i in sorted({str(i) for i in ids if ids.count(i) > 1})]
    if found:
        raise Stop(*found)
    return checks


def listed(root: pathlib.Path) -> list[str]:
    """Every file git tracks or would track, from root."""
    code, out = core._git(root, "ls-files", "-coz", "--exclude-standard", "--", ".")
    if code != 0:
        raise Stop(f"git cannot list the files: {out.strip()[:200]}")
    return sorted({f for f in out.split("\0") if f and (root / f).is_file()})


def under(path: str, folder: str) -> bool:
    return folder == "." or path == folder or path.startswith(folder + "/")


def is_test(path: str) -> bool:
    return guard.is_test(pathlib.PurePosixPath(path).parts)


def is_code(path: str) -> bool:
    """Whether a file in the plan is code to check. Its name does not matter: code called test_mode.py is still code."""
    return not path.endswith(SPECS) and not CONFIG.fullmatch(path)


def test_folders(root: pathlib.Path, checks: list[dict]) -> set[str]:
    """The folders the lock covers completely."""
    out = set()
    for check in checks:
        for path in (pathlib.PurePath(os.path.normpath(p)).as_posix() for p in check["paths"] if check["runner"] != "prove"):
            out |= {path} if (root / path).is_dir() else set()
            parts = pathlib.PurePosixPath(path).parts
            top = next((i for i, p in enumerate(parts) if p.casefold() in guard.TEST_FOLDERS and (root / pathlib.PurePath(*parts[:i + 1])).is_dir()), None)
            out |= {"/".join(parts[:top + 1])} if top is not None else set()
    return out


def locked_files(root: pathlib.Path, name: str, checks: list[dict]) -> set[str]:
    """What the lock covers. A new file here also counts as a change.

    A helper or test data can change what a test means, so everything in a folder of tests is covered. PLAN.json is not:
    the lock names the plan by its hash, which stays the same when somebody only adds a comment. All data beside the plan
    is covered, except what the plugin keeps there. Other files below verification/ are covered when a test names them, or
    has a path into that folder, where it could look for files.
    """
    files, out = listed(root), {f"verification/{name}/checks.json"}
    out |= {f for f in files if CONFIG.fullmatch(f) or any(under(f, d) for d in test_folders(root, checks))}
    for check in checks:
        for path in (pathlib.PurePath(os.path.normpath(p)).as_posix() for p in check["paths"] if check["runner"] != "prove"):
            out |= set() if (root / path).is_dir() else {path}
            if check["runner"] == "tlc":             # the model may use its neighbours, and an unnamed .cfg
                out |= {f for f in files if f.endswith(SPECS) and pathlib.PurePosixPath(f).parent == pathlib.PurePosixPath(path).parent}
    said = "\n".join(without_comments(root, f) for f in sorted(out) if not re.fullmatch(r"verification/[^/]+/checks\.json", f) and (root / f).is_file())
    for f in (f for f in files if f.startswith("verification/") and not re.fullmatch(rf"verification/[^/]+/(?:{OWN}|checks\.json)", f, re.S)):
        data = not KEPT.fullmatch(f) or CASES.fullmatch(f)
        if reads(said, f) or data and (INSIDE.search(said) or under(f, f"verification/{name}") and f.endswith(DATA)):
            out.add(f)
    return out


def without_comments(root: pathlib.Path, f: str) -> str:
    """The text of a file. Of a program only the code, because a comment reads no file."""
    text = (root / f).read_text(errors="replace")
    if not f.endswith(runners.SOURCES):
        return text
    tests, around = code_parts(f, text)
    return "\n".join([around, *(code for _, code in tests)]) or text


def own_files_read(root: pathlib.Path, files: set[str]) -> list[str]:
    """Tests that read what the plugin writes. Such a file changes without a lock, so it cannot say what is right."""
    out = []
    for f in sorted(f for f in files if f.endswith(runners.SOURCES) and (root / f).is_file()):
        code = without_comments(root, f)
        if not INSIDE.search(code):                  # an app may write a RESULT.json of its own
            continue
        names = [n for n in ("PLAN.json", "LOCK.json", "RESULT.json", "RESULT.md") if reads(code, n)]
        names += [n for n in ("app-test", "evidence") if re.search(rf"[/'\"]{n}[/'\"]", code)]
        out += [f"{f} reads {', '.join(names)}, which the plugin writes and no lock covers. In the test, work out the expected values from the plan by hand, or keep them in the folder of the tests"] if names else []
    return out


def lock_path(root: pathlib.Path, name: str) -> pathlib.Path:
    return root / "verification" / name / "LOCK.json"


def parse_lock(text: str) -> dict:
    lock = json.loads(text)
    if not isinstance(lock, dict) or lock.get("schema") != "lock/v1" or not isinstance(lock.get("plan_sha256"), str) \
            or not isinstance(lock.get("files"), dict) or not lock["files"] or not isinstance(lock.get("red"), dict) \
            or not isinstance(lock.get("tests"), dict) or not isinstance(lock.get("locks"), list) or not lock["locks"] or not all(isinstance(x, dict) for x in lock["locks"]):
        raise ValueError("it is not a lock/v1 object")
    return lock


def lock_problems(root: pathlib.Path, name: str, plan: dict, checks: list[dict]) -> tuple[dict | None, list[str]]:
    path = lock_path(root, name)
    if not path.is_file():
        return None, ["the tests were never locked. Run verify.py lock when the tests are finished, before the code is written"]
    try:
        lock = parse_lock(path.read_text())
    except (OSError, ValueError) as exc:
        return None, [f"LOCK.json cannot be read ({exc}). Restore it from git"]
    out = []
    if lock["plan_sha256"] != core.plan_hash(plan):
        out.append("the tests were locked for another version of the plan. Bring the tests up to date, then lock them again with --reason")
    out += [f"LOCK.json does not show how the tests of {r['id']} did before the code existed. Lock the tests again with --reason"
            for r in plan["requirements"] if r["id"] not in lock["red"]]
    for rel, sha in sorted(lock["files"].items()):
        if not (root / rel).is_file():
            out.append(f"{rel} is gone since the tests were locked. Restore it")
        elif sha256_file(root / rel) != sha:
            out.append(f"{rel} changed after the tests were locked. Put it back, or have plan-test-writer lock the tests again with a reason")
    if checks:
        out += [f"{rel} was added after the tests were locked, and it can change what they show. Remove it, or lock the tests again with a reason"
                for rel in sorted(locked_files(root, name, checks) - set(lock["files"]))]
        out += own_files_read(root, set(lock["files"]))
    return lock, out


def versions(root: pathlib.Path, name: str) -> list[tuple[str, dict]]:
    """Every committed version of LOCK.json, oldest first."""
    rel = lock_path(root, name).relative_to(root).as_posix()
    code, out = core._git(root, "log", "--reverse", "--format=%H", "--", rel)
    found = []
    for commit in out.split() if code == 0 else []:
        code, text = core._git(root, "show", f"{commit}:./{rel}")
        if code == 0:                                # it fails for the commit that deleted the file
            try:
                found.append((commit, parse_lock(text)))
            except ValueError as exc:
                raise Stop(f"LOCK.json in commit {commit[:12]} cannot be read ({exc}), so nobody can tell how the tests changed") from None
    return found


def every_lock(root: pathlib.Path) -> tuple[list[tuple[str, str, dict]], list[str]]:
    """(commit, plan folder, lock) for each LOCK.json ever committed, oldest first, also from branches that were merged and
    folders that were renamed; and what could not be read."""
    code, out = core._git(root, "log", "--full-history", "--topo-order", "--reverse", "--format=%H", "--", ":(glob)verification/*/LOCK.json")
    found, bad, seen = [], [], set()
    for commit in out.split() if code == 0 else []:
        code, rows = core._git(root, "ls-tree", "-r", "-z", commit, "--", "verification/")
        for row in rows.split("\0") if code == 0 else []:
            blob, _, rel = row.partition("\t")
            parts = rel.split("/")
            if len(parts) != 3 or parts[2] != "LOCK.json" or (blob, rel) in seen:
                continue
            seen.add((blob, rel))
            try:
                found.append((commit, parts[1], parse_lock(core._git(root, "show", f"{commit}:./{rel}")[1])))
            except ValueError as exc:
                bad.append(f"{rel} in commit {commit[:12]} cannot be read ({exc}), so its tests were not compared with today's")
    return found, bad


def plan_of(root: pathlib.Path, commit: str, folder: str, sha: str) -> dict | None:
    """The version of a plan with this hash, from the commit of its lock or any other."""
    rel = f"verification/{folder}/PLAN.json"
    code, out = core._git(root, "log", "--full-history", "--format=%H", "--", rel)
    for c in [commit, *(out.split() if code == 0 else [])]:
        code, text = core._git(root, "show", f"{c}:./{rel}")
        try:
            plan = json.loads(text) if code == 0 else None
            if plan and core.plan_hash(plan) == sha:
                return plan
        except (ValueError, AttributeError, KeyError, TypeError):
            continue
    return None


def relocks(root: pathlib.Path, name: str, lock: dict, ci: bool) -> tuple[list[dict], list[str]]:
    """How often the tests were locked again, from the git history, and signs that somebody edited the lock by hand."""
    history = versions(root, name)
    if ci and core._git(root, "rev-parse", "--is-shallow-repository")[1].strip() != "false":
        return [], ["CI has only a part of the git history, so the locks cannot be counted. Fetch all of it (fetch-depth: 0)"]
    if ci and (not history or history[-1][1] != lock):
        return [], ["LOCK.json is not the committed one"]
    if not history or history[-1][1] != lock:
        history.append(("", lock))
    again, problems = [{**x, "changed": []} for x in history[0][1]["locks"][1:]], []
    for (_, old), (commit, new) in zip(history, history[1:]):
        before, after = old["locks"], new["locks"]
        if new != old and (after[:len(before)] != before or len(after) == len(before)):
            problems.append(f"LOCK.json was changed by hand{f' in commit {commit[:12]}' if commit else ''}, not by verify.py lock. Restore it from git, or lock the tests again with a reason")
            continue
        moved = sorted(f for f in {*old["files"], *new["files"]} if old["files"].get(f) != new["files"].get(f))
        again += [{**x, "changed": moved} for x in after[len(before):]]
    return again, problems


# --- what changed besides the plan ------------------------------------------

def changed_since(root: pathlib.Path, commits: list[str]) -> set[str]:
    out = set()
    for commit in commits:
        files, error = core.changed_files(root, commit)
        if error:
            raise Stop(error.removeprefix("plan: "))
        out |= set(files)
    return out


def fork(root: pathlib.Path, pr: dict) -> str:
    """The commit where the pull request left the branch it goes into."""
    return core._git(root, "merge-base", pr["base"], "HEAD")[1].strip()


def reads(text: str, f: str) -> bool:
    """Whether a file's text has the name of another file in it."""
    return bool(re.search(rf"(?<![\w.-]){re.escape(pathlib.PurePosixPath(f).name)}(?![\w-])", text))


def coded(root: pathlib.Path, plan: dict) -> str:
    """The text of the planned code."""
    return "\n".join((root / f).read_text(errors="replace") for f in sorted(core._listed(plan)) if pathlib.PurePosixPath(f).suffix in CODE and (root / f).is_file())


def unplanned(root: pathlib.Path, name: str, plan: dict, tests: set[str], pr: dict | None) -> tuple[list[str], list[str], list[str]]:
    """Files that changed anywhere in the project and that no plan a person approved lists: (what is wrong, what is not certain, what is only noted).

    In CI only the pull request's own changes count, not work that was merged from the branch it goes into.
    """
    planned = core._listed(plan) | tests
    for path in sorted((root / "verification").glob("*/PLAN.json")):
        if path.parent.name != name:
            try:
                other = core.load_plan(path.parent)
                if core.effective_state(other) == "approved" and not approval(other, root, path.parent.name, pr):
                    planned |= core._listed(other)
            except (core.PlanError, AttributeError, KeyError, TypeError, ValueError):
                continue                             # a plan nobody can read excuses nothing
    bad, unsure, notes, code = [], [], [], coded(root, plan)
    said = {f: (root / f).read_text(errors="replace") for f in sorted(tests) if not f.startswith("verification/") and (root / f).is_file()}
    for f in sorted(changed_since(root, [fork(root, pr) if pr else plan["source_commit"]]) - planned):
        inside = f.startswith("verification/")
        if pathlib.PurePosixPath(f).suffix in CODE:
            if not (inside and f.endswith(".html")):     # those are the plan's own pages
                bad.append(f"{f} changed, and no approved requirement lists it. Undo the change, or ask for a new plan")
        elif not KEPT.fullmatch(f):
            user = None if inside else next((t for t, text in said.items() if reads(text, f)), None)
            if user:
                bad.append(f"{f} changed, and {user} names it. Put test data in the folder of the tests, so it is locked with them, or undo the change")
            elif DOCUMENT.fullmatch(f) and not reads(code, f):
                notes.append(f"{f} changed, and no approved requirement lists it. It is a document or a list of dependencies, so nothing here checked it")
            else:
                unsure.append(f"{f} changed, and no approved requirement lists it. It is not code, so nothing here checked it. Read the change, or list the file in the plan")
    return bad, unsure, notes


def hidden(root: pathlib.Path) -> list[str]:
    """Files git was told not to look at, and code that lies outside the project: nobody would see them change."""
    code, out = core._git(root, "ls-files", "-v", "-z", "--", ".")
    if code != 0:
        raise Stop(f"git cannot list the files: {out.strip()[:200]}")
    found = [f"git was told to ignore changes in {row[2:]}. Undo it: git update-index --no-assume-unchanged --no-skip-worktree {shlex.quote(row[2:])}"
             for row in out.split("\0") if row and (row[0].islower() or row[0] == "S")]
    return found + [f"{f} leads to a file outside the project. Put the file itself in the project" for f in listed(root)
                    if (pathlib.PurePosixPath(f).suffix in CODE or is_test(f)) and not (root / f).resolve().is_relative_to(root)]


def imported(root: pathlib.Path, rel: str) -> set[str]:
    """The paths, without their ending, that the imports of a file may lead to."""
    text, here = (root / rel).read_text(errors="replace"), pathlib.PurePosixPath(rel).parent
    if not rel.endswith(".py"):
        return {os.path.splitext(p)[0] if ending else p for spec in re.findall(r"""(?:\bfrom|\bimport|\brequire)\s*\(?\s*["'](\.[^"']*)["']""", text)
                for p in [os.path.normpath(here / spec)] for ending in (True, False)}
    try:
        nodes = list(ast.walk(ast.parse(text)))
    except (SyntaxError, ValueError):
        return set()
    names = {a.name for n in nodes if isinstance(n, ast.Import) for a in n.names}
    names |= {".".join(filter(None, (n.module, extra))) for n in nodes if isinstance(n, ast.ImportFrom) for extra in ("", *(a.name for a in n.names))}
    parts = [n.split(".")[:i] for n in names if n for i in range(1, n.count(".") + 2)]
    return {pathlib.PurePosixPath(base, *p).as_posix() for p in parts for base in ("", "src", here, *here.parents)}


def ignored(root: pathlib.Path, code: list[str]) -> tuple[list[str], list[str]]:
    """Code that git ignores, so no reviewer sees it: (what a planned file imports, the rest)."""
    status, out = core._git(root, "ls-files", "-oiz", "--exclude-standard", "--", ".", *(f":(exclude,glob)**/{d}/**" for d in INSTALLED))
    if status != 0:
        raise Stop(f"git cannot list the ignored files: {out.strip()[:200]}")
    wanted = {p for f in code if (root / f).is_file() for p in imported(root, f)}
    bad, rest = [], []
    for f in sorted(f for f in out.split("\0") if pathlib.PurePosixPath(f).suffix in CODE):
        path = pathlib.PurePosixPath(f)
        if any((root / d / "pyvenv.cfg").is_file() for d in path.parents if d.name):
            continue
        if {path.with_suffix("").as_posix(), *([path.parent.as_posix()] if path.stem in ("__init__", "index") else [])} & wanted:
            bad.append(f"{f} is imported by the planned code, and git ignores it, so nobody would review it. Add it to git and to the plan")
        elif not set(path.parts[:-1]) & BUILT:
            rest.append(f"git ignores {f}. No planned file imports it directly, but the project could still load it")
    return bad, rest


# --- running checks ---------------------------------------------------------

def link_tools(root: pathlib.Path, copy: pathlib.Path) -> None:
    """A copy lies elsewhere, so it would not find a .tools folder above the project."""
    tools = next((p / ".tools" for p in (root, *root.parents) if (p / ".tools").is_dir()), None)
    if tools and not (copy / ".tools").exists():
        (copy / ".tools").symlink_to(tools)


def run_check(check: dict, root: pathlib.Path, timeout: float, prepare=None, each: float = 0) -> dict:
    """Run one check in its own copy, so no check can change what another one sees. each: see runners.run."""
    try:
        with workspace_copy(root) as made:
            copy = made.resolve()
            link_tools(root, copy)
            if prepare:
                prepare(copy)
            env = {k: v for k, v in os.environ.items() if not runners.DROPPED.fullmatch(k)}
            result = runners.run(check, copy, timeout, copy_env(root, copy, env), each)
            why = escaped(copy, python=bool(result["duration_sec"]) and check["runner"] in ("pytest", "unittest"))
            result["not_loaded"] = not_loaded(check, result, copy)
            result["lost"] = sorted(i for f in result["not_loaded"] for i in load_ids(f, copy))
    except (CopyError, OSError) as exc:
        result, why = {"id": check["id"], "runner": check["runner"], "kinds": check["kinds"], "command": [], "problems": [], "tests": [], "test_files": [], "asserted": [], "server_errors": [], "page_errors": [], "lost": [], "tool_path": "",
                       "counts": {"passed": 0, "failed": 0, "skipped": 0}, "duration_sec": 0.0, "output_tail": "", "not_loaded": []}, str(exc)
    if why:
        result["problems"].append(why)
    result["ok"] = bool(result.get("ok")) and not result["problems"]
    return result


def files_of(check: dict, root: pathlib.Path) -> list[str]:
    return [p.relative_to(root).as_posix() for p in runners._files(root, check["paths"]) if p.suffix != ".cfg"]


def load_ids(file: str, copy: pathlib.Path) -> set[str]:
    """What the tools call a test file that could not be loaded."""
    return {file, str(copy / file), file.rpartition(".")[0].replace("/", ".")}


def not_loaded(check: dict, result: dict, copy: pathlib.Path) -> list[str]:
    """The test files that could not be loaded, such as those that import code nobody has written."""
    files = files_of(check, copy)
    if not result["tests"]:                          # these tools stop before the first test
        nothing = any("no tests ran" in p for p in result["problems"])
        broken = check["runner"] in ("cargo-test", "verus") and re.search(r"could not compile|error\[E\d+\]", result["output_tail"]) \
            or check["runner"] == "playwright" and nothing and len(result["problems"]) > 1
        return files if broken else []
    failed = {t["id"] for t in result["tests"] if t["outcome"] == "failed"}
    return [f for f in files if failed & load_ids(f, copy)]


def text_ids(root: pathlib.Path, files: list[str]) -> set[str]:
    return {i for f in files for i in runners.requirement_ids((root / f).read_text(errors="replace"))}


def entrypoint(r: dict) -> str:
    entry = r.get("entrypoint") or {}
    return f"{entry.get('file')}::{entry.get('symbol')}" if entry.get("file") and entry.get("symbol") else ""


def names(r: dict, check: dict, root: pathlib.Path, kind: str = "") -> bool:
    """Whether the files of a check name this requirement. The prove runner goes by the function the plan names."""
    if check["runner"] == "prove":
        return bool(entrypoint(r)) and "proof" in r["checks"]
    return r["id"] in text_ids(root, [f for f in files_of(check, root) if kind not in GENERATED or runners._generates(root / f)])


def tests_of(r: dict, check: dict, result: dict, root: pathlib.Path, kind: str = "") -> list[dict]:
    """The tests in a result that are about this requirement. Only a file that makes up inputs gives property or stateful evidence."""
    if check["runner"] == "prove":
        return [t for t in result["tests"] if t["id"] == entrypoint(r)]
    if check["runner"] in ("verus", "tlc"):          # these report on a whole file, so the file names the requirement
        return [t for t in result["tests"] if r["id"] in text_ids(root, [t["id"]])]
    mine = [(t, f) for t, f in zip(result["tests"], result["test_files"]) if r["id"] in t["requirements"]]
    if kind not in GENERATED:
        return [t for t, _ in mine]
    written = test_names(check, root)
    where = lambda t: [f for f, ns in written.items() if any(is_named(t["id"], n, check["runner"]) for n in ns)] or list(written)  # noqa: E731
    return [t for t, f in mine if all((root / p).is_file() and runners._generates(root / p) for p in ([f] if f else where(t)))]


def test_names(check: dict, root: pathlib.Path) -> dict[str, list[str]]:
    """The tests each file holds, read from its text, so a test that later does not run is missed."""
    out, given = {}, {os.path.normpath(p) for p in check["paths"]}
    for rel in files_of(check, root) if check["runner"] in runners.TEST_RUNNERS else []:
        text, found = (root / rel).read_text(errors="replace"), []
        if rel not in given and not is_test(pathlib.PurePosixPath(rel).name):
            continue                                 # a helper in a folder of tests
        if rel.endswith(".py"):
            try:
                body = ast.parse(text).body
            except (SyntaxError, ValueError):
                body = []
            for node in body:
                if isinstance(node, ast.ClassDef) and (node.bases or node.name.startswith("Test")):
                    found += [f.name for f in node.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name.startswith("test")]
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test") and check["runner"] == "pytest":
                    found.append(node.name)
        elif rel.endswith(".rs"):
            found = re.findall(r"^\s*#\[(?:\w+::)?test\]\s*(?:#\[[^\]]*\]\s*)*(?:pub\s+)?(?:async\s+)?fn\s+(\w+)", text, re.M)
        else:
            mask = prove.code_mask(text)
            found = [m[2] for m in re.finditer(r"""(?<![\w.])(?:test|it)\s*\(\s*(["'`])((?:(?!\1)[^\\\n])+)\1""", text)
                     if mask[m.start()] == text[m.start()] and "${" not in m[2]]
        out[rel] = list(dict.fromkeys(found))
    return out


def is_named(test_id: str, name: str, runner: str) -> bool:
    if runner in ("pytest", "unittest"):
        return re.split(r"[.:]", test_id.split("[")[0])[-1] == name
    if runner == "cargo-test":
        return test_id.split("::")[-1] == name
    return any(i == name or i.endswith(f" > {name}") for i in (test_id, re.sub(r" \[[^\]]*\]$", "", test_id)))


def not_run(check: dict, result: dict, seen: dict) -> list[str]:
    """Tests that were there when the tests were locked and did not run and pass now."""
    passed = [(t["id"], f) for t, f in zip(result["tests"], result["test_files"]) if t["outcome"] == "passed"]
    out = [i for i in seen.get("ids", []) if i not in {p for p, _ in passed}]
    return out + [f"{n} in {rel}" for rel, ns in seen.get("names", {}).items() for n in ns
                  if not any(f in ("", rel) and is_named(i, n, check["runner"]) for i, f in passed) and not any(is_named(i, n, check["runner"]) for i in out)]


def run_twice(check: dict, root: pathlib.Path, timeout: float) -> dict:
    """Run a check. Tests run twice, because one that changes its mind shows nothing."""
    result = run_check(check, root, timeout)
    if check["runner"] in runners.TEST_RUNNERS and result["tests"]:
        first, second = ({(t["id"], t["outcome"]) for t in r["tests"]} for r in (result, run_check(check, root, timeout)))
        if first != second:
            unsteady = sorted({i for i, _ in first ^ second})
            result["problems"].append(f"{', '.join(unsteady[:5])} gives different results on the same code. Remove what differs between runs, such as time, chance or a shared port")
            result["ok"] = False
    return result


def why_failed(result: dict) -> str:
    failed = [t["id"] + (f" ({', '.join(t['requirements'])})" if t["requirements"] else "") for t in result["tests"] if t["outcome"] != "passed"]
    out = f"check {result['id']}: {'; '.join(result['problems']) or 'it did not pass'}"
    if failed:
        out += f". Tests: {', '.join(failed[:5])}" + (f" and {len(failed) - 5} more" if len(failed) > 5 else "")
    elif result["output_tail"].strip():
        out += ". Last output: " + " / ".join(result["output_tail"].strip().splitlines()[-3:])
    return out


# --- the values of the plan's examples --------------------------------------

def numbers(text: str) -> set[Decimal]:
    return {Decimal(n.replace("_", "").replace(",", "")) for part in (text, text.replace(",", ", ")) for n in plan_build.NUMBER.findall(part)}


def missing_values(said: str, code: str) -> list[str]:
    """The values in a sentence of the plan that this code does not have."""
    have = numbers(code)

    def there(value: str) -> bool:
        if value[0] in "\"'“‘":
            text = value[1:-1]
            if not text.strip():                     # empty text: only its quotes can be found
                return bool(re.search(rf"(?<![\w\\\"'`])([\"'`]){re.escape(text)}\1(?![\w\"'`])", code))
            return bool(re.search(rf"(?<!\w){re.escape(text)}(?!\w)" if text[0].isalnum() and text[-1].isalnum() else re.escape(text), code))
        if plan_build.ERROR.fullmatch(value):
            return bool(re.search(rf"\b{value}\b", code))
        return Decimal(value.replace("_", "").replace(",", "")) in have or "," in value and numbers(value.replace(",", ", ")) <= have
    return [v for v in plan_build.values(said) if not there(v)]


def python_code(node: ast.AST) -> str:
    """Code without comments, and each text in it once more as it reads without escapes."""
    return "\n".join([ast.unparse(node), *(n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str))])


def code_parts(rel: str, text: str) -> tuple[list[tuple[list[str], str]], str]:
    """([(requirement ids, code) for each test], the code around the tests), without comments."""
    if rel.endswith(".py"):
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            return [], ""
        for node in ast.walk(tree):                  # a docstring is not code
            for part in ("body", "orelse", "finalbody"):
                if isinstance(getattr(node, part, None), list):
                    kept = [s for s in getattr(node, part) if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
                    setattr(node, part, kept or [ast.Pass()] * (part == "body"))
        tests = []
        for holder in [n for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.ClassDef))]:
            mine = [n for n in holder.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")]
            tests += [(runners.requirement_ids(f"{getattr(holder, 'name', '')} {n.name}"), python_code(n)) for n in mine]
            holder.body = [n for n in holder.body if n not in mine] or [ast.Pass()]
        return tests, python_code(tree)
    mask, found, end = prove.code_mask(text), [], 0
    named = prove.LITERALS.sub(lambda m: re.sub(r"[^\n]", " ", m[0]) if m[0].startswith(("//", "/*")) else m[0], text)
    shared = bare = re.sub(r"(?<![\w.])((?:test|it|describe|suite)[\w.]*\s*\(\s*)([\"'`])((?:(?!\2)[^\\]|\\.)*)\2", lambda m: m[1] + " " * (len(m[0]) - len(m[1])), named, flags=re.S)        # a title checks nothing
    if rel.endswith(".rs"):
        return [(runners.requirement_ids(text), bare)], ""
    for m in re.finditer(r"(?<![\w.])(?:test|it)(?:\.(?:only|skip|each|fail|fixme|concurrent))*\s*\(", mask):
        if m.start() < end:
            continue
        depth, end = 1, m.end()
        while depth and end < len(mask):
            depth += (mask[end] in "([{") - (mask[end] in ")]}")
            end += 1
        title = re.match(r"\s*([\"'`])(.*?)\1", named[m.end():], re.S)
        found.append((runners.requirement_ids(title[2]) if title else [], bare[m.start():end]))
        shared = shared[:m.start()] + " " * (end - m.start()) + shared[end:]
    around = re.findall(r"(?<![\w.])(?:describe|suite|test\.describe)[\w.]*\s*\(\s*([\"'`])(.*?)\1", named, re.S)
    return [(ids or runners.requirement_ids(" ".join(title for _, title in around)), code) for ids, code in found], shared        # the group around a test may have the id


def unshown(reqs: list[dict], checks: list[dict], root: pathlib.Path, locked: set[str]) -> list[str]:
    """Examples in the plan whose values no test of the requirement has, so nothing shows that the tests check what was approved."""
    out, parts = [], {}
    for f in (f for c in checks if c["runner"] in runners.TEST_RUNNERS for f in files_of(c, root)):
        tests, shared = code_parts(f, (root / f).read_text(errors="replace"))
        whole, near = "\n".join([shared, *(code for _, code in tests)]), imported(root, f)
        for g in listed(root):                       # values may stand in a helper or a data file of the tests
            if g in locked and g != f and not g.endswith(DATA) and os.path.splitext(g)[0] in near:
                inner, around = code_parts(g, (root / g).read_text(errors="replace"))
                shared += "\n".join(["", around, *(code for _, code in inner)])
            elif g.endswith(DATA) and (g in locked and (not KEPT.fullmatch(g) or CASES.fullmatch(g)) or not g.startswith("verification/")) and reads(whole, g):
                shared += "\n" + (root / g).read_text(errors="replace")
        parts[f] = (tests, shared)
    for r in (r for r in reqs if set(r["checks"]) & set(runners.TESTS)):
        mine = []
        for f, (tests, shared) in parts.items():
            own = [code for ids, code in tests if r["id"] in ids]
            if not own and r["id"] in text_ids(root, [f]):
                own = ["\n".join(code for _, code in tests)]
            mine += [f"{code}\n{shared}" for code in own]
        for e in r["examples"]:
            said = plan_build.said(e)
            lost = min((missing_values(said, code) for code in mine or [""]), key=len)
            if lost:
                out.append(f'{r["id"]}: no test that names it has the values of the example "{said}"; missing: {", ".join(lost)}. Write one test with exactly these values, and with {r["id"]} in its name')
    return out


# --- lock -------------------------------------------------------------------

def without_code(root: pathlib.Path, commit: str, keep: set[str], pr: dict | None = None):
    """Put the copy back to where the work started, apart from the tests, since the code may exist by now."""
    changed = changed_since(root, [commit]) - keep
    if pr:                                           # what came from the other branch is not this work
        changed &= changed_since(root, [fork(root, pr)])
    changed = sorted(f for f in changed if not f.startswith("verification/"))

    def prepare(copy: pathlib.Path) -> None:
        for rel in changed:
            old = subprocess.run(["git", "-C", str(root), "show", f"{commit}:./{rel}"], capture_output=True, timeout=60)
            if old.returncode == 0:
                (copy / rel).parent.mkdir(parents=True, exist_ok=True)
                (copy / rel).write_bytes(old.stdout)
            else:
                (copy / rel).unlink(missing_ok=True)
    return prepare


def red_run(plan: dict, checks: list[dict], root: pathlib.Path, timeout: float, prepare) -> tuple[dict, dict]:
    """Run the checks without the code. Returns which tests failed for each requirement, and the tests of each check.

    Raises Stop when that shows nothing.
    """
    tests = {}
    failed, passed, broken = {r["id"]: [] for r in plan["requirements"]}, dict.fromkeys((r["id"] for r in plan["requirements"]), 0), []
    for check in checks:
        mine = [r for r in plan["requirements"] if names(r, check, root)]
        if check["runner"] == "prove":               # the prover cannot start without the files
            with workspace_copy(root) as copy:
                if prepare:
                    prepare(copy)
                missing = [f for f in sorted({r["entrypoint"]["file"] for r in mine}) if not (copy / f).is_file()]
            if missing:
                for r in mine:
                    failed[r["id"]].append(f"{check['id']}: {', '.join(missing)} does not exist yet")
                continue
        result = run_check(check, root, timeout, prepare)
        if not result["tests"] and not result["not_loaded"]:
            broken.append(why_failed(result))
        lost, written = {f: text_ids(root, [f]) for f in result["not_loaded"]}, test_names(check, root)
        tests[check["id"]] = {"ids": sorted({t["id"] for t in result["tests"] if any(is_named(t["id"], n, check["runner"]) for ns in written.values() for n in ns)}),
                              "names": written}
        for r in mine:
            about = tests_of(r, check, result, root)
            failed[r["id"]] += [f"{check['id']}: {t['id']}" for t in about if t["outcome"] == "failed"]
            failed[r["id"]] += [f"{check['id']}: {f} could not be loaded" for f, ids in lost.items() if r["id"] in ids]
            passed[r["id"]] += sum(t["outcome"] == "passed" for t in about)
    if broken:
        raise Stop(*(f"{b}. This shows nothing about the tests, so fix it first" for b in broken))
    out = []
    for r in plan["requirements"]:
        rid = r["id"]
        if not failed[rid] and not passed[rid]:
            out.append(f"{rid}: no test that names it ran. Put {rid} in the name of a test, such as test_{rid}_free_shipping")
        elif not failed[rid] and r.get("existing") is not True:
            out.append(f'{rid} passes before the code exists, so its tests cannot show that the code works. Make them check the result, or set "existing": true in the plan if it already worked')
    if out:
        raise Stop(*out)
    return {rid: {"failed": failed[rid], "passed": passed[rid]} for rid in failed}, tests


def previous_lock(root: pathlib.Path, name: str) -> dict | None:
    """The lock before this one, also when somebody deleted the file."""
    path = lock_path(root, name)
    try:
        if path.exists():
            return parse_lock(path.read_text())
    except (OSError, ValueError) as exc:
        raise Stop(f"LOCK.json cannot be read ({exc}). Restore it from git, then lock again") from None
    history = versions(root, name)
    return history[-1][1] if history else None


def lock(root: pathlib.Path, name: str, reason: str, timeout: float) -> int:
    try:
        need_git(root)
        plan, found = read_plan(root, name)
        if found:
            raise Stop(*found)
        old = previous_lock(root, name)
        if old and not reason.strip():
            raise Stop("the tests are already locked. Say why they changed: --reason TEXT")
        checks = read_checks(root, name)
        files, planned = locked_files(root, name, checks), core._listed(plan)
        folders = test_folders(root, checks)
        code = [f for f in sorted(planned) if is_code(f) and (f in files or any(under(f, d) for d in folders))]
        if code:
            raise Stop(*(f"{f} is code the plan asks for, so it cannot be locked with the tests. Keep tests and specs in their own files" for f in code))
        early = [f"{f} can change which tests run, so it is locked with them. Write it before you lock the tests" for f in sorted(planned)
                 if CONFIG.fullmatch(f) and not (root / f).is_file()]
        early += [] if old else [f"{f} is already written. Lock the tests before you write the code: move it away, lock the tests, then put it back"
                                 for f in sorted(changed_since(root, [plan["source_commit"]]) & planned) if is_code(f) and (root / f).is_file()]
        if early:
            raise Stop(*early)
        missing = [f"{r['id']} needs {kind} evidence, and no {kind} check has a file that names {r['id']}{" and makes up its own inputs" if kind in GENERATED else ''}. Write one and list it in checks.json"
                   for r in plan["requirements"] for kind in r["checks"] if not any(kind in c["kinds"] and names(r, c, root, kind) for c in checks)]
        missing = missing or own_files_read(root, files) or unshown(plan["requirements"], checks, root, files)
        if missing:
            raise Stop(*missing)
        hashes = {f: sha256_file(root / f) for f in sorted(files)}
        red, tests = red_run(plan, checks, root, timeout, without_code(root, plan["source_commit"], files) if old else None)
        if hashes != {f: sha256_file(root / f) if (root / f).is_file() else "" for f in files}:
            raise Stop("a test file changed while the tests ran. Lock again when nobody is editing")
    except Stop as exc:
        print("Not locked.\n" + "\n".join(f"- {_line(a)}" for a in exc.args))
        return 1
    now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    locks = [*(old["locks"] if old else []), {"at": now, "reason": reason.strip() or "first lock"}]
    write_json(lock_path(root, name), {"schema": "lock/v1", "plan_sha256": core.plan_hash(plan), "files": hashes, "red": red, "tests": tests, "locks": locks})
    print(f"Locked {len(hashes)} files for plan {name}.")
    for rid, r in red.items():
        print(f"- {rid}: {len(r['failed'])} failed, as they should before the code exists" if r["failed"] else f"- {rid}: already works, {r['passed']} passed")
    print(f"Commit the tests and verification/{name}/LOCK.json now, before any code is written.")
    if old:
        print("The full check runs the tests of every earlier lock for this plan too. A change to the code that they notice and these do not is a failure.")
    return 0


# --- run --------------------------------------------------------------------

def fingerprint(root: pathlib.Path, files) -> tuple[str, dict]:
    hashes = {f: sha256_file(root / f) if (root / f).is_file() else None for f in sorted(files)}
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest(), hashes


def empty(path: pathlib.Path) -> bool:
    """A file with nothing in it that runs, such as most __init__.py files or a file of types, so there is nothing to change."""
    try:
        text = path.read_text()
        if path.suffix == ".py":
            return not test_gap.py_statements(text)
        done = subprocess.run(["node", "--no-warnings", "-e", BARE, str(path)], capture_output=True, text=True, timeout=60)
        return done.returncode == 0 and not prove.code_mask(done.stdout).strip()
    except (OSError, ValueError, SyntaxError, subprocess.SubprocessError):
        return False


def main_lines(text: str) -> set[int]:
    """The lines that only run when the file is started as a program: the body of if __name__ == "__main__", not its else."""
    return {n for node in ast.parse(text).body if isinstance(node, ast.If) and ast.unparse(node.test) in ("__name__ == '__main__'", "'__main__' == __name__")
            for n in range(node.lineno, node.body[-1].end_lineno + 1)}


def unrun(rel: str, text: str, ran: set[int], functions: list[dict], before: str) -> tuple[list[str], list[str], list[int]]:
    """(functions no test calls, those that were already there before the work started, other lines no test runs)"""
    python = rel.endswith(".py")
    skip = main_lines(text) if python else set()
    if python:                                       # helpers that only contracts call exist for the proof
        for f in functions:
            skip |= set(range(f["line"], f["end"] + 1)) if f["name"] in test_gap.spec_only(text) else set()
    lost, old, lines = [], [], []
    for f in functions:
        if not f["called"] and f["line"] not in skip:
            if f["name"]:
                whole = "\n".join(text.split("\n")[f["line"] - 1:f["end"]])
                if f"\n{whole}\n" in f"\n{before}\n":
                    old.append(f"{rel}:{f['line']}: no test calls {f['name']}. It did not change since the work started, so nothing here says that it works")
                else:
                    lost.append(f"{rel}:{f['line']}: no test calls {f['name']}. Add a test for it, or remove it")
                skip |= set(range(f["line"], f["end"] + 1))
            else:
                lines.append(f["line"])
    for part in test_gap.py_statements(text) if python else test_gap.ts_lines(text):
        if not ran & set(part) and part[0] not in skip:
            lines.append(part[0])
    return lost, old, sorted(set(lines))


def emptied(rel: str, text: str, f: dict) -> str | None:
    """The file with one function that does nothing any more."""
    if rel.endswith(".py"):
        if isinstance(f["node"], ast.Lambda):
            return None
        raw, starts = text.encode(), [0]
        for ln in raw.splitlines(keepends=True):
            starts.append(starts[-1] + len(ln))
        body = [s for s in f["node"].body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
        first = min([body[0].lineno] + [d.lineno for d in getattr(body[0], "decorator_list", [])])
        return (raw[:starts[first - 1] + body[0].col_offset] + b"return None" + raw[starts[body[-1].end_lineno - 1] + body[-1].end_col_offset:]).decode()
    a, b = f["span"]
    mask, depth = prove.code_mask(text), 0
    if mask[b - 1] == "}":
        for i in range(b - 1, a - 1, -1):
            depth += (mask[i] == "}") - (mask[i] == "{")
            if depth == 0:
                return text[:i] + "{ return undefined; }" + text[b:]
        return None
    for i in range(a, b):
        depth += (mask[i] in "([{") - (mask[i] in ")]}")
        if depth == 0 and mask.startswith("=>", i):
            return text[:i + 2] + " undefined" + text[b:]
    return None


class Strength:
    """Small changes to the planned code, each tried on a copy, and which requirements' tests noticed."""

    def __init__(self, root, plan, code, checks, results, timeout):
        self.root, self.plan, self.code, self.timeout = root, plan, code, timeout
        self.reqs = [r for r in plan["requirements"] if set(r["checks"]) & set(runners.TESTS)]
        self.checks = [(c, min(timeout, 10 + 5 * r["duration_sec"])) for c, r in zip(checks, results)
                       if set(c["kinds"]) & set(runners.TESTS) and c["runner"] != "cargo-test"]           # cargo runs no Python or TypeScript
        self.pages = [r for r in plan["requirements"] if r.get("ui") is True]
        self.browser = [(c, page_strength.times(r["duration_sec"], len(r["tests"]))) for c, r in zip(checks, results) if "browser" in c["kinds"]]
        self.page_caught, self.page_passed, self.page_blank = set(), set(), set()        # requirements whose browser tests noticed a change to the page, did not, and noticed that a script was gone
        self.page_errors: dict[str, dict[str, set[str]]] = {}          # for each browser check, what goes wrong on the page without a change
        self.page_measured = set()                                     # files with a page whose changes were noticed
        self.resting: list[tuple[list[str], str]] = []                 # (files, what is not certain about them unless each has such a page, and all its other functions are checked)
        self.caught = {r["id"]: 0 for r in self.reqs}                  # by a failed check of a result
        self.crashed = dict(self.caught)                               # by a test that only stopped with an error
        self.rows, self.unnoticed, self.failures, self.unsure, self.notes, self.idle = [], [], [], [], [], []
        self.tried, self.hits, self.functions = [], {}, {}             # every change with what it did, and what the tests ran

    def files_of(self, r: dict) -> list[str]:
        return [f for f in dict.fromkeys(r["files"]) if f in self.files]

    @staticmethod
    def viable(rel: str, text: str) -> bool:
        with tempfile.TemporaryDirectory() as tmp:
            trial = pathlib.Path(tmp) / f"trial{pathlib.PurePosixPath(rel).suffix}"
            trial.write_text(text)
            return rel.endswith(".html") or test_gap.viable(trial)

    def attempt(self, rel: str, text: str, strict: bool = False) -> str:
        """caught, survived, stopped (it shows nothing) or unviable. One at a time, so two runs never fight over a port or a file.
        strict: only a failed check of a result is a catch, not a test that stopped with an error."""
        if not self.viable(rel, text):
            return "unviable"
        status = "survived"
        for check, limit in self.checks:
            result = run_check(check, self.root, limit, lambda copy: (copy / rel).write_text(text))
            failed = {t["id"]: a for t, a in zip(result["tests"], result["asserted"]) if t["outcome"] == "failed" and t["id"] not in result["lost"]}
            if strict:
                if any(a is not False for a in failed.values()):
                    return "caught"
                status = status if result["ok"] else "stopped"
            elif failed:
                status = "caught"                    # only a test that ran and failed counts, not a file that did not load
                for r in self.reqs:
                    mine = [failed[t["id"]] for t in tests_of(r, check, result, self.root) if t["id"] in failed]
                    self.caught[r["id"]] += any(a is not False for a in mine)       # None: the tool does not say
                    self.crashed[r["id"]] += bool(mine)
                if all(self.caught.values()):
                    break
            elif not result["ok"] and status == "survived":
                status = "stopped"
        return status

    def page_attempt(self, rel: str, text: str, label: str = "", old: bool = False) -> str:
        """The same for a change to the page, with the browser tests of its requirements. Only a failed expect is a catch: a server
        that did not start or answered with an error, a script that stopped with an error, or a click that found nothing, says that
        a run stopped, not that a test checks the page. old: the changed line was there before the work started, so a test may let it pass."""
        if not self.viable(rel, text):
            return "unviable"
        owners, status = [r for r in self.pages if rel in r["files"]], "survived"
        for check, (limit, each) in self.browser:
            if not any(names(r, check, self.root) for r in owners):
                continue
            result = run_check(check, self.root, min(self.timeout, limit), lambda copy: (copy / rel).write_text(text), each)
            if check["id"] not in self.page_errors:
                self.page_errors[check["id"]] = lean.page_errors(run_check(check, self.root, min(self.timeout, limit), None, each))
            noticed = lean.noticed_page(result, self.page_errors[check["id"]])
            for r in owners:
                mine = tests_of(r, check, result, self.root)
                if any(t["id"] in noticed for t in mine):
                    (self.page_blank if label == page_strength.SCRIPT else self.page_caught).add(r["id"])
                elif mine and not old and all(t["outcome"] == "passed" for t in mine):
                    self.page_passed.add(r["id"])
            if noticed:
                status = "caught"
                if all(r["id"] in self.page_caught for r in owners):
                    break
            elif not result["ok"] and status == "survived":
                status = "stopped"
        return status

    def coverage(self, files: list[str]) -> tuple[dict, dict]:
        unset = " ".join(sorted({"PYTEST_ADDOPTS", "NODE_TEST_CONTEXT", *(k for k in os.environ if runners.DROPPED.fullmatch(k))}))
        commands = [f"unset {unset}; " + "FV_REPORT=/dev/null " * (c["runner"] == "unittest") + shlex.join(runners.command(c, self.root)) for c, _ in self.checks]
        functions: dict[str, list[dict]] = {}
        with workspace_copy(self.root) as made:
            link_tools(self.root, made)
            return test_gap.coverage(self.root, made, files, commands, self.timeout, functions), functions

    def measure(self) -> None:
        bare = {f for f in self.code if f.endswith(MEASURED) and empty(self.root / f)}
        idle = {f: f"{f} holds only types, so there is nothing in it to test" for f in sorted(bare) if f.endswith(".ts") and (self.root / f).read_text().strip()}
        files = self.files = sorted(f for f in self.code if f.endswith(MEASURED) and f not in bare)
        if not files:
            self.unsure += idle.values()
            return
        if not self.checks:
            self.failures += [f"{f}: no check of kind {', '.join(runners.TESTS)} can show whether tests notice a change in it. Add one" for f in files]
            return
        try:
            hits, functions = self.hits, self.functions = self.coverage(files)
        except (SystemExit, CopyError, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            self.failures.append(f"test strength could not be measured: {exc}")
            return
        tried = {}
        for rel in files:
            if hits[rel] is None:
                self.failures.append(f"{rel}: no test loads this file. Add a test that uses it. A browser check, a model or a proof does not count here")
                continue
            tried[rel] = self.one_file(rel, hits[rel], functions[rel])
        for r in self.reqs:
            mine = [f for f in self.files_of(r) if hits[f] is not None]
            if not self.caught[r["id"]] and mine:
                self.empty_functions(r, mine, functions, any(tried[f] for f in mine))
        idle |= {f: f"{f} is loaded by the tests, and has no number, comparison or calculation to change, so test strength says nothing about it" for f in self.idle}
        for f, why in idle.items():                  # names and values that measured code uses are tested there; anything else was not measured at all
            near = any(self.linked(f, g) or self.linked(g, f) for g in tried if tried[g])
            if near and not any(d["name"] for d in functions.get(f, [])):
                self.notes.append(why)
            else:
                self.resting.append(([f], why))

    def linked(self, a: str, b: str) -> bool:
        """Whether b imports a."""
        path = pathlib.PurePosixPath(a)
        return bool({path.with_suffix("").as_posix(), *([path.parent.as_posix()] if path.stem in ("__init__", "index") else [])} & imported(self.root, b))

    def before(self, rel: str) -> str | None:
        """The file when the work started; None when it was not there."""
        code, text = core._git(self.root, "show", f"{self.plan.get('source_commit')}:./{rel}")
        return text if code == 0 else None

    def one_file(self, rel: str, ran: set[int], functions: list[dict]) -> int:
        """Returns how many changes showed something."""
        text = (self.root / rel).read_text()
        lost, old, lines = unrun(rel, text, ran, functions, self.before(rel) or "")
        self.failures += lost
        self.notes += old
        if lines:
            self.unsure.append(f"{rel}: no test runs line{'s' * (len(lines) > 1)} {', '.join(map(str, lines))}. Add a test, or remove {'them' if len(lines) > 1 else 'it'}")
        skip = main_lines(text) if rel.endswith(".py") else set()
        changes = test_gap.changes(text, rel, ran - skip, MOST)
        tried = self.try_all(rel, text, changes, lines)
        if changes:
            return tried
        if test_gap.changes(text, rel, set(range(1, text.count("\n") + 2)) - skip, MOST):
            self.failures.append(f"{rel}: no change could be tried, because no test runs a line with something to change. Add a test that runs it")
        else:
            self.idle.append(rel)
        return tried

    def try_all(self, rel: str, text: str, changes: list[tuple], lines: list[int], page: bool = False, old: list[tuple] = ()) -> int:
        """Try each change and write down what the tests noticed. Returns how many changes showed something. old: more changes to a
        page, on lines that were there before the work started. What the tests miss there is only noted."""
        count, was = (dict.fromkeys(("caught", "survived", "stopped", "unviable"), 0) for _ in range(2))
        for n, (start, end, new, label, line) in enumerate([*changes, *old]):
            after, extra = text[:start] + new + text[end:], n >= len(changes)
            state = self.page_attempt(rel, after, label, extra) if page else self.attempt(rel, after)
            (was if extra else count)[state] += 1
            self.tried.append({**self.described(rel, text, (start, end, new, label, line), page), "state": state})
            if state == "survived" and not extra:
                self.unnoticed.append(shown(self.tried[-1]))
        tried = count["caught"] + count["survived"]
        share = count["caught"] / tried if tried else None
        self.rows.append({"file": rel, "tried": tried, "caught": count["caught"], "stopped": count["stopped"], "strength": None if share is None else round(share, 4),
                          "limit": page_strength.PAGE_LIMIT if page else MOST, "lines_not_run": lines, "page": page, "old": sum(was.values()) - was["unviable"]})
        if self.rows[-1]["old"] > was["caught"]:
            self.notes.append(f"{rel}: the browser tests noticed {was['caught']} of {self.rows[-1]['old']} small changes to what was there before the work started, so nothing here says that they check the rest")
        if share is not None and share < ENOUGH:
            self.failures.append(f"{rel}: the {'browser ' * page}tests noticed only {count['caught']} of {tried} small changes. At least {ENOUGH:.0%} is needed. "
                                 f"Add tests that check {'what the page shows' if page else 'the result'}")
        elif share is None and changes:
            self.failures.append(f"{rel}: no change could be judged, because each one stopped the tests or did not compile")
        elif page and share is not None and count["caught"] < ENOUGH * (tried + count["stopped"]):
            self.unsure.append(f"{rel}: {count['stopped']} of {tried + count['stopped']} small changes to the page only stopped the browser tests, which shows nothing. "
                               "Check with expect that a control is there before using it, and that the page does not fail without it")
        elif page and any(c["file"] == rel and c["page"] and c["state"] == "caught" and not c["change"].startswith(page_strength.SCRIPT) for c in self.tried):
            self.page_measured.add(rel)
        return tried

    @staticmethod
    def described(rel: str, text: str, change: tuple, page: bool = False) -> dict:
        """A change as the result shows it, with where it is and the whole changed text."""
        start, end, new, label, line = change
        old = " ".join(text[start:end].split())
        what = (old if len(old) <= 80 else old[:77] + "...") if page and label else f"{text[start:end]} becomes {new}"
        return {"file": rel, "line": line, "change": f"{label + ', ' if label else ''}line {line}: {what}", "source": text.splitlines()[line - 1].strip()[:120],
                "at": start, "page": page, "label": label, "text": text[:start] + new + text[end:]}

    def missed(self) -> tuple[list[dict], dict[str, int]]:
        """(what today's tests do not notice, or were not asked; how many changes are left out in each file).

        Changes tried in vain, changes on lines they do not run, changes over the limit, each text made empty, and whole
        functions. "untried" says that today's tests were not asked yet.
        """
        out, over = [c for c in self.tried if c["state"] in ("survived", "stopped")], {}
        for rel, ran in self.hits.items():
            text, ran = (self.root / rel).read_text(), ran or set()
            skip = main_lines(text) if rel.endswith(".py") else set()
            every = [*test_gap.changes(text, rel, set(range(1, text.count("\n") + 2)) - skip, len(text)), *(c for c in page_strength.texts(text, rel) if c[4] not in skip)]
            out += self.rest(rel, text, every, MOST_AGAIN, over, lambda line: "untried" if line in ran else "not run")
            caught = {c["line"] for c in self.tried if c["file"] == rel and c["state"] == "caught" and not c["page"]}
            for f in self.functions.get(rel, []):
                new = None if caught & set(range(f["line"], f["end"] + 1)) else emptied(rel, text, f)
                if new is not None and new != text and self.viable(rel, new):
                    out.append({"file": rel, "line": f["line"], "change": f"line {f['line']}: take out what {f['name'] or 'this function'} does", "source": text.splitlines()[f["line"] - 1].strip()[:120],
                                "at": -1, "page": False, "label": "", "text": new, "state": "untried" if f["called"] else "not run"})
        for rel in sorted({c["file"] for c in self.tried if c["page"]}):
            text = (self.root / rel).read_text()
            out += self.rest(rel, text, page_strength.changes(text, rel, len(text)), PAGES_AGAIN, over, lambda line: "untried", page=True)
        return out, over

    def rest(self, rel: str, text: str, every: list[tuple], limit: int, over: dict[str, int], state, page: bool = False) -> list[dict]:
        """The changes that were not tried, at most limit of them."""
        known = {(c["at"], c["change"]) for c in self.tried if c["file"] == rel and c["page"] == page}
        left = [c for change in every for c in [self.described(rel, text, change, page)] if (c["at"], c["change"]) not in known]
        if len(left) > limit:
            over[rel] = over.get(rel, 0) + len(left) - limit
        return [{**c, "state": state(c["line"])} for c in left[:limit] if self.viable(rel, c["text"])]

    def today(self, change: dict) -> str:
        """What today's tests do with a change."""
        if change["state"] == "untried":
            change["state"] = self.page_attempt(change["file"], change["text"], change["label"]) if change["page"] else self.attempt(change["file"], change["text"])
        return change["state"]

    def measure_pages(self) -> None:
        """Change the pages of each requirement with "ui": true, and see whether its browser tests notice."""
        found, fresh = {}, {}
        for rel in (f for f in self.code if f.endswith((*PAGES, *MEASURED)) and any(f in r["files"] for r in self.pages)):
            text, before = (self.root / rel).read_text(), self.before(rel)
            for lines, say in zip(page_strength.made(text, rel, before), (self.unsure, self.notes)):
                if lines:
                    say.append(f"{rel} makes elements with createElement (line{'s' * (len(lines) > 1)} {', '.join(map(str, lines))}), and no change here takes those out, so nothing shows whether the browser tests check them")
            fresh[rel], old = page_strength.split(text, rel, page_strength.PAGE_LIMIT, before)
            found[rel] = fresh[rel] + old
            if found[rel]:
                self.try_all(rel, text, fresh[rel], [], page=True, old=old)
        for r in self.pages:
            mine = [f for f in r["files"] if f in found]
            if not any(found[f] for f in mine):
                self.unsure.append(f"{r['id']}: its files hold no page content that can be changed, so nothing shows whether its browser tests would notice a broken page")
                continue
            self.unsure += [f"{f} holds nothing on a page that can be changed, so nothing shows whether the browser tests check it"
                            for f in mine if f.endswith(PAGES) and not found[f]]
            self.unsure += [f"{f} looks like it builds a page, and holds no whole tag that can be taken out, so nothing shows whether the browser tests check it. Write each tag in one string"
                            for f in mine if f.endswith(MEASURED) and not found[f] and page_strength.builds((self.root / f).read_text(), f)]
            if r["id"] in self.page_caught:
                continue
            if r["id"] in self.page_passed:
                self.failures.append(f"{r['id']}: its browser tests still pass when the page is changed, so they do not show that it works. "
                                     f"Make a test that names {r['id']} check with expect what the page shows")
            elif r["id"] in self.page_blank:
                self.unsure.append(f"{r['id']}: its browser tests only noticed that a whole script was gone, which any test that loads the page can do. So nothing shows whether they would notice a smaller fault")
            elif not any(fresh[f] for f in mine):
                self.unsure.append(f"{r['id']}: its browser tests noticed no change to the page, and nothing on it is new since the work started. So nothing shows whether they would notice a broken page")
            else:
                self.failures.append(f"{r['id']}: no expect in a test that names it failed when the page was changed. The tests only stopped, which shows nothing. "
                                     f"Make a test that names {r['id']} check with expect what the page shows, before it clicks")
        unseen = {f: self.unseen(f) for f in sorted({f for files, _ in self.resting for f in files} & self.page_measured)}
        for files, why in self.resting:
            quiet = [n for f in files for n in unseen.get(f, [])]
            if quiet or not set(files) <= self.page_measured:
                self.unsure.append(why + (f". No failed check of a result showed that {', '.join(quiet)} did nothing" if quiet else ""))

    def unseen(self, rel: str) -> list[str]:
        """The functions of a page file that can do nothing without a failed check of a result, apart from those that hold a noticed
        part of the page. A small function inside a function that was checked, such as the key of a sort, goes with it."""
        text, checked, out = (self.root / rel).read_text(), [], []
        shown_on = {c["line"] for c in self.tried if c["file"] == rel and c["page"] and c["state"] == "caught" and c["label"] != page_strength.SCRIPT}
        for f in sorted(self.functions.get(rel, []), key=lambda f: (f["line"], -f["end"])):
            new = emptied(rel, text, f) if f["called"] else None
            if any(f["line"] <= n <= f["end"] for n in shown_on) or new not in (None, text) and self.attempt(rel, new, strict=True) == "caught":
                checked.append(f)
            elif not (new is None and f["called"] and not f["name"] and any(o["line"] <= f["line"] and f["end"] <= o["end"] for o in checked)):
                out.append(f["name"] or f"the function on line {f['line']}")
        return out

    def empty_functions(self, r: dict, files: list[str], functions: dict, tried: bool) -> None:
        """No small change made a test of this requirement fail. Code that only builds text has none to try, so take out whole functions."""
        some = False
        for rel in files:
            text = (self.root / rel).read_text()
            for f in functions[rel]:
                new = emptied(rel, text, f) if f["called"] else None
                if new is None or new == text:
                    continue
                some = True
                self.attempt(rel, new)
                if self.caught[r["id"]]:
                    return
        if self.crashed[r["id"]]:
            self.failures.append(f"{r['id']}: no test that names it checks a result. They only stop with an error when the code is changed. Make one compare the result with what the plan says")
        elif some or tried:
            self.failures.append(f"{r['id']}: its tests still pass when the code is changed, so they do not show that it works. Make a test that names {r['id']} check the result")
        else:
            self.resting.append((files, f"{r['id']}: its files hold no function to change, so nothing shows how strong its tests are"))


def shown(change: dict) -> dict:
    return {k: change[k] for k in ("file", "line", "change", "source")}


def compare(root: pathlib.Path, name: str, plan: dict, lock: dict, power: Strength) -> dict[str, list]:
    """What the tests of earlier locks notice and today's do not: "lost" catches, what is "wrong", "unsure" and "notes".
    "look" says the same as "wrong" and "unsure" in words that stay the same from run to run, for a person to accept."""
    history, look = every_lock(root)
    pick, more, notes = lean.earlier(history, lock, name, plan, lambda *which: plan_of(root, *which), {p.parent.name for p in (root / "verification").glob("*/LOCK.json")})
    look += more
    lost, wrong, unsure = [], [], [f"{x}. A person must read it" for x in look]

    def doubt(text: str, detail: str = "", taken_out: list[str] = []) -> None:
        look.append("\n".join([text, *taken_out]))
        unsure.append(f"{text}{detail and f' ({detail})'}. A person must read the reason")
    left, over = power.missed() if pick else ([], {})
    caught = [c for c in power.tried if c["state"] == "caught"]
    for commit, folder, old, ids in pick:
        who, why = lean.locked_on(old), lean.why_changed(old, lock)
        try:
            tests = lean.OldTests(lean.read(root, commit, old["files"]), lock["files"], folder, ids, lambda check, limit, prepare, each=0: run_check(check, root, limit, prepare, each), power.timeout)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            doubt(f"{who} could not be compared with today's: {exc}; {why}")
            continue

        def today(rel):                              # the folder of the plan may have another name now
            path = root / rel.replace(f"verification/{folder}/", f"verification/{name}/", 1)
            return path.read_text(errors="replace") if path.is_file() else None
        if tests.failing:
            doubt(f"{who} include {len(tests.failing)} that did not pass both times on today's code, so what they noticed is not compared: {', '.join(t for t, _ in tests.failing)}; {why}",
                  taken_out=lean.taken_out(tests.files, today, tests.failing, commit))
        for check, problem, files in tests.broken:
            doubt(f"{who} could not all run on today's code, so check {check} is not fully compared; {why}", problem, lean.taken_out(tests.files, today, [("", f) for f in files], commit))
        noticed, stuck = [], []
        for c in left:
            state = tests.attempt(c)
            if state == "survived":
                continue
            now = power.today(c)                     # asked only when it matters
            if now == "caught":
                caught.append(c)
            elif state == "caught":
                noticed.append(c)
            elif now != "stopped":
                stuck.append(c)
        found = lean.lost(noticed, caught)
        if found:
            one = len(found) == 1
            wrong.append(f"{who} noticed {len(found)} small change{'s' * (not one)} that today's do not, such as {found[0]['file']}: {found[0]['change']}. "
                         f"Put back what was removed, or add a test that notices {'it' if one else 'each of them'}, and lock the tests again with --reason")
            look += [f"{who} noticed this small change, and today's do not: {c['file']}: {c['change']}; {why}" for c in found]
        if stuck:
            doubt(f"{who} only stopped at {len(stuck)} small change{'s' * (len(stuck) != 1)} that today's do not notice, so nothing shows whether that catch was lost: "
                  f"{'; '.join(c['file'] + ': ' + c['change'] for c in stuck)}; {why}")
        lost += found
        left = [c for c in left if c["state"] != "caught" and c not in found]       # named once is enough
    for rel, n in over.items():
        doubt(f"{rel}: {n} more small change{'s were' if n != 1 else ' was'} not tried after the tests changed, so a catch that was lost there would not show")
    return {"lost": [shown(c) for c in lost], "wrong": wrong, "unsure": unsure, "notes": notes, "look": look}


def approval(plan: dict, root: pathlib.Path, name: str, pr: dict | None) -> str:
    """Why nobody can be sure that a person approved this. Empty when it is certain."""
    if pr is None:
        return "" if approve.is_typed(plan) else "no person typed the approval on this computer. Ask one to read the brief and type " \
            f"/{approve.COMMAND} {name} {core.plan_hash(plan)[:approve.CODE]}"
    by = next((str(a.get("by")) for a in reversed(plan.get("approvals") or []) if isinstance(a, dict) and a.get("event") == "approved"), "")
    people = core.load_approvers(root, pr["base"])   # not from the pull request, which could name its own approver
    why = core.review_identity(by, people or [], pr["reviews"], pr["head"], pr["author"], root, f"verification/{name}/PLAN.json")
    return f"no GitHub review confirms the approval: {why}" if why else ""


def read_reviews(path: str) -> list[dict]:
    try:
        data = json.loads(pathlib.Path(path).read_text())
    except (OSError, ValueError) as exc:
        raise Stop(f"the pull request reviews cannot be read ({exc})") from None
    if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        raise Stop("the pull request reviews must be the list that GitHub returns")
    return data


def cover(plan: dict, checks: list[dict], results: list[dict], root: pathlib.Path) -> list[dict]:
    """Per requirement: the passing tests of each planned kind."""
    rows = []
    for r in plan["requirements"]:
        kinds, seen = {}, set()
        for kind in r["checks"]:
            good = {(c["id"], t["id"]) for c, res in zip(checks, results) if res["ok"] and kind in c["kinds"]
                    for t in tests_of(r, c, res, root, kind) if t["outcome"] == "passed"}
            kinds[kind] = len(good)
            seen |= good
        rows.append({"id": r["id"], "statement": r["statement"], "kinds": kinds, "tests": len(seen)})
    return rows


def judge(root: pathlib.Path, name: str, timeout: float, pr: dict | None) -> dict:
    """Run everything and return the result. "failures" and "unsure" decide the verdict."""
    out = {"schema": "result/v1", "name": name, "ci": pr is not None, "verdict": "", "plan_sha256": None, "files_sha256": None, "at": "", "failures": [], "unsure": [], "notes": [],
           "requirements": [], "strength": [], "unnoticed": [], "lost": [], "accept": None, "relocks": [], "checks": [], "files": {}}
    failures = out["failures"]
    try:
        need_git(root)
        plan, found = read_plan(root, name)
        out["plan_sha256"] = core.plan_hash(plan)
        failures += found
        if pr is not None:
            pr = {**pr, "reviews": read_reviews(pr["reviews"])}
            if core._git(root, "rev-parse", "--verify", "--quiet", f"{pr['base']}^{{commit}}")[0] != 0 or core._git(root, "merge-base", pr["base"], "HEAD")[0] != 0:
                raise Stop(f"git cannot compare with {pr['base']}. Fetch the branch the pull request goes into, with all its history (fetch-depth: 0)")
        checks = []
        try:
            checks = read_checks(root, name)
        except Stop as exc:
            failures += exc.args
        locked, found = lock_problems(root, name, plan, checks)
        failures += found
        if locked:
            out["relocks"], found = relocks(root, name, locked, pr is not None)
            failures += found
        tests = set(locked["files"]) if locked else set()
        planned = sorted(core._listed(plan))
        code = [f for f in planned if is_code(f) and f not in tests]          # what the lock covers was checked above
        out["files_sha256"], out["files"] = fingerprint(root, tests | set(planned))
        failures += [f"{f} is in the plan and does not exist. Write it, or ask for a new plan" for f in planned if not (root / f).is_file()]
        failures += hidden(root)
        if plan.get("source_commit"):
            found, unsure, out["notes"] = unplanned(root, name, plan, tests | (locked_files(root, name, checks) if checks else set()), pr)
            failures += found
            out["unsure"] += unsure
        found, unsure = ignored(root, code)
        failures += found
        out["unsure"] += unsure
        results = [run_twice(c, root, timeout) for c in checks]
        for c, r in zip(checks, results):
            gone = not_run(c, r, (locked or {}).get("tests", {}).get(c["id"]) or {}) if r["ok"] else []
            failures += [f"{t} was there when the tests were locked, and did not run and pass now" for t in gone]
        if pr is not None and locked and plan.get("source_commit"):
            try:
                red_run(plan, checks, root, timeout, without_code(root, plan["source_commit"], tests, pr))
            except Stop as exc:
                failures += [f"without the new code: {x}" for x in exc.args]
        out["checks"] = [{k: r[k] for k in ("id", "runner", "kinds", "ok", "problems", "counts", "duration_sec", "tool_path", "tests", "output_tail")} for r in results]
        failures += [why_failed(r) for r in results if not r["ok"]]
        out["requirements"] = cover(plan, checks, results, root)
        loose = lean.untraced(plan, results)
        if loose:
            out["notes"].append(f"{', '.join(loose)} name{'s' * (len(loose) == 1)} no requirement of the plan. Put the id of a requirement in the name of each test, or remove the test")
        failures += [f"{r['id']} needs {kind} evidence, and no passing {kind} test names it" for r, row in zip(plan["requirements"], out["requirements"]) for kind, n in row["kinds"].items()
                     if not n and all(res["ok"] for c, res in zip(checks, results) if kind in c["kinds"] and names(r, c, root))]       # a failed check was named above
        if failures:
            out["strength_skipped"] = "Test strength was not measured, because something above failed first."
        else:
            power = Strength(root, plan, code, checks, results, timeout)
            power.measure()
            power.measure_pages()
            out["strength"], out["unnoticed"] = power.rows, power.unnoticed
            out["notes"] += power.notes
            failures += power.failures
            out["unsure"] += power.unsure
            if locked:
                found = compare(root, name, plan, locked, power)
                out["lost"] = found["lost"]
                out["notes"] += found["notes"]
                code_sha = approve.accept_hash(lock_path(root, name).read_bytes(), found["look"])
                by = approve.accepted(code_sha) if found["look"] and pr is None else None
                if by:
                    out["notes"] += [f"{by.get('by')} accepted this on {str(by.get('at'))[:10]}: {x.splitlines()[0]}" for x in found["look"]]
                else:
                    failures += found["wrong"]
                    out["unsure"] += found["unsure"]
                    out["accept"] = {"code": code_sha[:approve.CODE], "list": found["look"]} if found["look"] and pr is None else None
        out["unsure"] += plan_build.capped(plan)
        for f in (f for f in code if DOCUMENT.fullmatch(f) and not f.endswith(".txt")):
            out["unsure" if reads(coded(root, plan), f) else "notes"].append(f"{f} is a document or a list of dependencies, so nothing here checked it")
        paged = {f for r in plan["requirements"] if r.get("ui") is True for f in r["files"]}
        for f in (f for f in code if f.endswith(MEASURED) and f not in paged and (root / f).is_file()):
            inner, around = code_parts(f, (root / f).read_text(errors="replace"))
            if re.search(r"<(?:html|body|button)\b", "\n".join([around, *(c for _, c in inner)]), re.I):
                out["unsure"].append(f'{f} holds an HTML page, and no requirement with "ui": true covers it, so nothing checked what a person sees')
        out["notes"] += [f"{r['id']} is left to the {' and '.join(r['checks'])} check, so test strength says nothing about it" for r in plan["requirements"]
                         if "proof" in r["checks"] and not set(r["checks"]) & set(runners.TESTS)]
        out["notes"] += [f"check {r['id']}: {r['runner']} ran from {r['tool_path']}" for r in results if r["runner"] in ("verus", "tlc", "prove", "cargo-test")]
        why = approval(plan, root, name, pr)
        out["unsure"] += [why] if why else []
        if fingerprint(root, out["files"])[0] != out["files_sha256"]:
            failures.append("a checked file changed while the checks ran. Run this again when nobody is editing")
    except Stop as exc:
        failures += exc.args
    except (Exception, SystemExit) as exc:           # anything unexpected is a failure, never a verdict
        failures.append(f"the check could not finish ({type(exc).__name__}: {exc})")
    out["verdict"] = "NOT VERIFIED" if failures else "PARTLY VERIFIED" if out["unsure"] else "VERIFIED"
    out["at"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    return out


def _point(text: str) -> list[str]:
    """One point of the list to accept, with the lines that were taken out of the tests below it as they were."""
    first, *rest = text.split("\n")
    return [f"- {_line(first)}", *(["", *(f"      {x}" for x in rest), ""] if rest else [])]


def _line(value) -> str:
    return " ".join(str(value).split())


def summary(result: dict) -> str:
    """RESULT.md, which is also what the command prints."""
    out = [f"# {result['verdict']}: {result['name']}", ""]
    if result["relocks"]:
        n = len(result["relocks"])
        out += [f"The tests were changed and locked again {n} time{'s' * (n != 1)} after the first lock. Check that each reason is a good one:", ""]
        out += [f"- {_line(x.get('at'))}: {_line(x.get('reason'))}" + (f" (changed: {', '.join(x['changed'])})" if x["changed"] else "") for x in result["relocks"]] + [""]
    for title, key in (("What is wrong", "failures"), ("What is not certain", "unsure"), ("Also good to know", "notes")):
        if result[key]:
            out += [f"## {title}", "", *(f"- {_line(x)}" for x in result[key]), ""]
    if result["accept"]:
        out += ["## What a person can accept", "", "The tests changed after they were locked. If each of these is right, a person can accept them. Below an old test that is not compared stand the lines that were taken out of it (-), and what stands there now (+):", "",
                *(row for x in result["accept"]["list"] for row in _point(x)), "", f"Type `/{approve.ACCEPT} {result['name']} {result['accept']['code']}`, then run this check again. "
                "It covers only this list, and ends when the lock or the list changes. No agent can type it.", ""]
    if result["requirements"]:
        rows = [[r["id"], _line(r["statement"]), ", ".join(f"{k} ({n})" if n else f"{k} (none)" for k, n in r["kinds"].items()), r["tests"]] for r in result["requirements"]]
        out += ["## Requirements", "", md_table(["Requirement", "What it says", "Checks that ran, with passing tests", "Tests"], rows), ""]
    if result["strength"] or result.get("strength_skipped"):
        out += ["## Do the tests notice changes?", ""]
        out += [result["strength_skipped"], ""] if result.get("strength_skipped") else []
        for s in (s for s in result["strength"] if s["tried"] or s["stopped"]):
            most = f" (at most {s['limit']} are tried in a file)" if s["tried"] + s["stopped"] >= s["limit"] else ""
            most += f"; {s['stopped']} more stopped the tests, which shows nothing" if s["stopped"] else ""
            out.append(f"- {s['file']}: noticed {s['caught']} of {s['tried']} small changes{' to the page' * s['page']} tried{most}")
        out += [""] if result["strength"] else []
        if result["unnoticed"]:
            out += ["Changes no test noticed:", "", *(f"- {u['file']}:{u['line']}: {_line(u['change'])}" for u in result["unnoticed"]), ""]
        if result["lost"]:
            out += ["Changes that tests noticed before they were locked again, and do not notice now:", "", *(f"- {u['file']}:{u['line']}: {_line(u['change'])}" for u in result["lost"]), ""]
    return "\n".join([*out, "## Limits", "", f"- {PROOF_NOTE}", f"- {CI_NOTE if result['ci'] else LIMIT_NOTE}", f"- {BLIND_NOTE}", "",
                      f"Plan: {result['plan_sha256'] or 'none'}", f"Checked files: {result['files_sha256'] or 'none'}"]) + "\n"


def run(root: pathlib.Path, name: str, timeout: float, pr: dict | None) -> int:
    folder = root / "verification" / name
    here = bool(re.fullmatch(r"[\w-]+", name)) and folder.is_dir()
    for old in ("RESULT.json", "RESULT.md") if here else ():      # if this run breaks off, no older verdict may stand
        (folder / old).unlink(missing_ok=True)
    result = judge(root, name, timeout, pr)
    text = summary(result)
    if here:
        write_json(folder / "RESULT.json", result)
        (folder / "RESULT.md").write_text(text)
    print(text, end="")
    return 0 if result["verdict"] == "VERIFIED" else 1


def outdate(root: pathlib.Path, name: str) -> None:
    """Mark an older result when the files it was about have changed, so nobody reads it as today's."""
    folder = root / "verification" / name
    if not (folder / "RESULT.json").is_file() and not (folder / "RESULT.md").is_file():
        return
    try:
        old = json.loads((folder / "RESULT.json").read_text())
        if fingerprint(root, old["files"])[0] == old["files_sha256"] and old["plan_sha256"] == core.plan_hash(core.load_plan(folder)):
            return
    except (OSError, ValueError, KeyError, TypeError, AttributeError, core.PlanError):
        old = {}
    text = "OUT OF DATE"
    write_json(folder / "RESULT.json", {**(old if isinstance(old, dict) else {}), "verdict": text})
    (folder / "RESULT.md").write_text(f"# {text}: {name}\n\nFiles changed after this result was made. Run verify.py run again.\n")


def quick(root: pathlib.Path, name: str, timeout: float) -> int:
    """The fast checks only, for use while writing code. It never gives a verdict."""
    try:
        plan, _ = read_plan(root, name)
        outdate(root, name)
        checks = [c for c in read_checks(root, name) if not set(c["kinds"]) & HEAVY]
    except Stop as exc:
        print("The quick check could not run.\n" + "\n".join(f"- {_line(a)}" for a in exc.args))
        return 1
    results = [run_check(c, root, timeout) for c in checks]
    bad = [why_failed(r) for r in results if not r["ok"]]
    for r in plan["requirements"]:
        light = [k for k in r["checks"] if k not in HEAVY]
        tests = [(k, [t for c, res in zip(checks, results) if k in c["kinds"] for t in tests_of(r, c, res, root, k)]) for k in light]
        failed = any(t["outcome"] != "passed" for _, ts in tests for t in ts)
        missing = [k for k, ts in tests if not ts]
        left = [k for k in r["checks"] if k in HEAVY]
        state = "not checked" if not light else "fail" if failed or missing else "pass"
        bad += [r["id"]] if state == "fail" else []
        print(f"{r['id']}: {state}" + (f", no {', '.join(missing)} test ran" if missing else "") + (f" ({', '.join(left)} not run here)" if left else ""))
    for r in results:
        if not r["ok"]:
            print(f"- {_line(why_failed(r))}")
    print("Quick check only. Run verify.py run without --quick for the full check.")
    return 1 if bad or not results else QUICK_PASSED


def clean_env(root: pathlib.Path) -> None:
    """Take out the settings that can change what the checks load, such as a PYTHONPATH that leads outside the project."""
    for key in [k for k in os.environ if runners.DROPPED.fullmatch(k)]:
        del os.environ[key]
    paths = [p for p in os.environ.pop("PYTHONPATH", "").split(os.pathsep) if p and (root / p).resolve().is_relative_to(root)]
    if paths:
        os.environ["PYTHONPATH"] = os.pathsep.join(paths)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="do", required=True)
    for do, text in (("lock", "freeze the finished tests before the code exists"), ("run", "check everything and give the verdict")):
        p = commands.add_parser(do, help=text)
        p.add_argument("--root", default=".")
        p.add_argument("--name", required=True, help="the plan's folder under verification/")
        p.add_argument("--timeout", type=float, default=300.0, help="seconds for each check")
        if do == "lock":
            p.add_argument("--reason", default="", help="why the tests changed; needed for every lock after the first")
            continue
        p.add_argument("--quick", action="store_true", help=f"fast checks only, no verdict; exit {QUICK_PASSED} when they pass")
        p.add_argument("--ci", action="store_true", help="the approval must be a GitHub review")
        p.add_argument("--base", help="the branch or commit the pull request goes into; approvers.json is read there")
        p.add_argument("--pr-reviews", help="JSON from: gh api repos/OWNER/REPO/pulls/N/reviews --paginate")
        p.add_argument("--pr-head", help="head commit of the pull request")
        p.add_argument("--pr-author", help="login that opened the pull request")
    args = parser.parse_args()
    root = pathlib.Path(args.root).resolve()
    clean_env(root)
    if args.do == "lock":
        return lock(root, args.name, args.reason, args.timeout)
    given = (args.base, args.pr_reviews, args.pr_head, args.pr_author)
    if args.ci != any(given) or args.ci and not all(given):
        parser.error("--ci needs --base, --pr-reviews, --pr-head and --pr-author, and they need --ci")
    if args.quick:
        if args.ci:
            parser.error("--quick gives no verdict, so it cannot be used with --ci")
        return quick(root, args.name, args.timeout)
    return run(root, args.name, args.timeout, {"base": args.base, "reviews": args.pr_reviews, "head": args.pr_head, "author": args.pr_author} if args.ci else None)


if __name__ == "__main__":
    sys.exit(main())
