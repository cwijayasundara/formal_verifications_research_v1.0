#!/usr/bin/env python3
"""Recheck everything a plan asks for, and say plainly whether the code does it.

  verify.py lock --root . --name <name> [--reason TEXT]     once the tests are finished, before the code exists
  verify.py run --root . --name <name> [--quick]            after the code is written; exit 0 only for VERIFIED
  verify.py run ... --ci --pr-reviews F --pr-head S --pr-author L

Every check runs again, in a clean copy, and the verdict comes from this run only: no saved result is read. Test
strength counts how many small changes to the code the tests notice. An agent with a shell can forge local files,
so a local verdict keeps honest work honest, and the same command in CI, with a GitHub review, is the real gate.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import approve  # noqa: E402
import guard  # noqa: E402
import plan as core  # noqa: E402
import plan_build  # noqa: E402
import runners  # noqa: E402
import test_gap  # noqa: E402
from common import CopyError, copy_env, escaped, md_table, sha256_file, workspace_copy, write_json  # noqa: E402

ENOUGH = 0.8
HEAVY = {"browser", "model", "proof"}                # what --quick leaves out
MEASURED = (".py", ".ts")
SPECS = (".tla", ".cfg")
PLAIN = (".md", ".txt", ".rst", ".json", ".yaml", ".yml", ".toml", ".ini", ".csv", ".css", ".svg", *SPECS)   # no code to change in these
CONFIG = re.compile(r"(?:.*/)?(?:conftest\.py|\.?pytest\.ini|playwright\.config\.\w+)")
QUICK_PASSED = 3                                     # not 0, which means VERIFIED
PROOF_NOTE = '"Proof" covers only the requirements with a proof check. Everything else was tested, not proved.'
CI_NOTE = "This result was made in CI, from the files that were pushed."
LIMIT_NOTE = "This result was made on one computer, where files can be changed by hand. The same command in CI, with a GitHub review, is the real gate."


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


def locked_files(root: pathlib.Path, name: str, checks: list[dict]) -> tuple[set[str], set[str]]:
    """What the lock covers, and the part of it where a new file also counts as a change.

    A helper or test data next to the tests can change what a test means, so those are covered too. PLAN.json is not:
    the lock names the plan by its hash, which stays the same when somebody only adds a comment.
    """
    files, fixed = listed(root), {f"verification/{name}/checks.json"}
    fixed |= {f for f in files if CONFIG.fullmatch(f)}
    beside = set()
    for check in checks:
        if check["runner"] == "prove":
            continue
        for path in (pathlib.PurePath(os.path.normpath(p)).as_posix() for p in check["paths"]):
            fixed |= {f for f in files if under(f, path)} if (root / path).is_dir() else {path}
            parts = pathlib.PurePosixPath(path).parts
            top = next((i for i, p in enumerate(parts[:-1]) if p.casefold() in guard.TEST_FOLDERS), None)
            if top is not None:
                beside |= {f for f in files if under(f, "/".join(parts[:top + 1])) and not is_test(pathlib.PurePosixPath(f).name)}
            if check["runner"] == "tlc":             # the model may use its neighbours, and an unnamed .cfg
                beside |= {f for f in files if f.endswith(SPECS) and pathlib.PurePosixPath(f).parent == pathlib.PurePosixPath(path).parent}
    return fixed | beside, fixed


def lock_path(root: pathlib.Path, name: str) -> pathlib.Path:
    return root / "verification" / name / "LOCK.json"


def parse_lock(text: str) -> dict:
    lock = json.loads(text)
    if not isinstance(lock, dict) or lock.get("schema") != "lock/v1" or not isinstance(lock.get("plan_sha256"), str) \
            or not isinstance(lock.get("files"), dict) or not lock["files"] or not isinstance(lock.get("red"), dict) \
            or not isinstance(lock.get("locks"), list) or not lock["locks"] or not all(isinstance(x, dict) for x in lock["locks"]):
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
        _, fixed = locked_files(root, name, checks)
        out += [f"{rel} was added after the tests were locked. Remove it, or lock the tests again with a reason" for rel in sorted(fixed - set(lock["files"]))]
    return lock, out


# --- running checks ---------------------------------------------------------

def link_tools(root: pathlib.Path, copy: pathlib.Path) -> None:
    """A copy lies elsewhere, so it would not find a .tools folder above the project."""
    tools = next((p / ".tools" for p in (root, *root.parents) if (p / ".tools").is_dir()), None)
    if tools and not (copy / ".tools").exists():
        (copy / ".tools").symlink_to(tools)


def run_check(check: dict, root: pathlib.Path, timeout: float, prepare=None) -> dict:
    """Run one check in its own copy, so no check can change what another one sees."""
    try:
        with workspace_copy(root) as made:
            copy = made.resolve()
            link_tools(root, copy)
            if prepare:
                prepare(copy)
            result = runners.run(check, copy, timeout, copy_env(root, copy))
            why = escaped(copy, python=bool(result["duration_sec"]) and check["runner"] in ("pytest", "unittest"))
            result["not_loaded"] = not_loaded(check, result, copy)
    except (CopyError, OSError) as exc:
        result, why = {"id": check["id"], "runner": check["runner"], "kinds": check["kinds"], "command": [], "problems": [], "tests": [],
                       "counts": {"passed": 0, "failed": 0, "skipped": 0}, "duration_sec": 0.0, "output_tail": "", "not_loaded": []}, str(exc)
    if why:
        result["problems"].append(why)
    result["ok"] = bool(result.get("ok")) and not result["problems"]
    return result


def files_of(check: dict, root: pathlib.Path) -> list[str]:
    return [p.relative_to(root).as_posix() for p in runners._files(root, check["paths"]) if p.suffix != ".cfg"]


def not_loaded(check: dict, result: dict, copy: pathlib.Path) -> list[str]:
    """The test files that could not be loaded, such as those that import code nobody has written."""
    files = files_of(check, copy)
    if not result["tests"]:                          # these tools stop before the first test
        nothing = any("no tests ran" in p for p in result["problems"])
        broken = check["runner"] in ("cargo-test", "verus") and re.search(r"could not compile|error\[E\d+\]", result["output_tail"]) \
            or check["runner"] == "playwright" and nothing and len(result["problems"]) > 1
        return files if broken else []
    failed = {t["id"] for t in result["tests"] if t["outcome"] == "failed"}
    return [f for f in files if failed & {f, str(copy / f), f.rpartition(".")[0].replace("/", ".")}]


def text_ids(root: pathlib.Path, files: list[str]) -> set[str]:
    return {i for f in files for i in runners.requirement_ids((root / f).read_text(errors="replace"))}


def entrypoint(r: dict) -> str:
    entry = r.get("entrypoint") or {}
    return f"{entry.get('file')}::{entry.get('symbol')}" if entry.get("file") and entry.get("symbol") else ""


def names(r: dict, check: dict, root: pathlib.Path) -> bool:
    """Whether the files of a check name this requirement. The prove runner goes by the function the plan names."""
    return bool(entrypoint(r)) and "proof" in r["checks"] if check["runner"] == "prove" else r["id"] in text_ids(root, files_of(check, root))


def tests_of(r: dict, check: dict, result: dict, root: pathlib.Path) -> list[dict]:
    """The tests in a result that are about this requirement."""
    if check["runner"] == "prove":
        return [t for t in result["tests"] if t["id"] == entrypoint(r)]
    if check["runner"] in ("verus", "tlc"):          # these report on a whole file, so the file names the requirement
        return [t for t in result["tests"] if r["id"] in text_ids(root, [t["id"]])]
    return [t for t in result["tests"] if r["id"] in t["requirements"]]


def why_failed(result: dict) -> str:
    failed = [t["id"] for t in result["tests"] if t["outcome"] != "passed"]
    out = f"check {result['id']}: {'; '.join(result['problems']) or 'it did not pass'}"
    if failed:
        out += f". Tests: {', '.join(failed[:5])}" + (f" and {len(failed) - 5} more" if len(failed) > 5 else "")
    elif result["output_tail"].strip():
        out += ". Last output: " + " / ".join(result["output_tail"].strip().splitlines()[-3:])
    return out


# --- lock -------------------------------------------------------------------

def without_code(root: pathlib.Path, plan: dict, keep: set[str]):
    """For a second lock: put the planned code in the copy back to where the work started, since the code may exist by now."""
    def prepare(copy: pathlib.Path) -> None:
        for rel in sorted(core._listed(plan) - keep):
            old = subprocess.run(["git", "-C", str(root), "show", f"{plan['source_commit']}:./{rel}"], capture_output=True, timeout=60)
            if old.returncode == 0:
                (copy / rel).parent.mkdir(parents=True, exist_ok=True)
                (copy / rel).write_bytes(old.stdout)
            else:
                (copy / rel).unlink(missing_ok=True)
    return prepare


def red_run(plan: dict, checks: list[dict], root: pathlib.Path, timeout: float, prepare) -> dict:
    """Run the checks and return, per requirement, which tests failed. Raises Stop when that shows nothing."""
    failed, passed, broken = {r["id"]: [] for r in plan["requirements"]}, dict.fromkeys((r["id"] for r in plan["requirements"]), 0), []
    for check in checks:
        mine = [r for r in plan["requirements"] if names(r, check, root)]
        if check["runner"] == "prove":               # the prover cannot start without the files
            missing = [f for f in sorted({r["entrypoint"]["file"] for r in mine}) if not (root / f).is_file()]
            if missing:
                for r in mine:
                    failed[r["id"]].append(f"{check['id']}: {', '.join(missing)} does not exist yet")
                continue
        result = run_check(check, root, timeout, prepare)
        if not result["tests"] and not result["not_loaded"]:
            broken.append(why_failed(result))
        lost = {f: text_ids(root, [f]) for f in result["not_loaded"]}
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
    return {rid: {"failed": failed[rid], "passed": passed[rid]} for rid in failed}


def previous_lock(root: pathlib.Path, name: str) -> dict | None:
    """The lock before this one, also when somebody deleted the file."""
    path = lock_path(root, name)
    try:
        if path.exists():
            return parse_lock(path.read_text())
        code, text = core._git(root, "show", f"HEAD:./{path.relative_to(root).as_posix()}")
        return parse_lock(text) if code == 0 else None
    except (OSError, ValueError) as exc:
        raise Stop(f"LOCK.json cannot be read ({exc}). Restore it from git, then lock again") from None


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
        files, _ = locked_files(root, name, checks)
        code = [f for f in sorted(files & core._listed(plan)) if not is_test(f) and not f.endswith(SPECS)]
        if code:
            raise Stop(*(f"{f} is code the plan asks for, so it cannot be locked with the tests. Keep tests and specs in their own files" for f in code))
        missing = [f"{r['id']} needs {kind} evidence, and no {kind} check has a file that names {r['id']}. Write one and list it in checks.json"
                   for r in plan["requirements"] for kind in r["checks"] if not any(kind in c["kinds"] and names(r, c, root) for c in checks)]
        if missing:
            raise Stop(*missing)
        hashes = {f: sha256_file(root / f) for f in sorted(files)}
        red = red_run(plan, checks, root, timeout, without_code(root, plan, files) if old else None)
        if hashes != {f: sha256_file(root / f) if (root / f).is_file() else "" for f in files}:
            raise Stop("a test file changed while the tests ran. Lock again when nobody is editing")
    except Stop as exc:
        print("Not locked.\n" + "\n".join(f"- {_line(a)}" for a in exc.args))
        return 1
    now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    locks = [*(old["locks"] if old else []), {"at": now, "reason": reason.strip() or "first lock"}]
    write_json(lock_path(root, name), {"schema": "lock/v1", "plan_sha256": core.plan_hash(plan), "files": hashes, "red": red, "locks": locks})
    print(f"Locked {len(hashes)} files for plan {name}.")
    for rid, r in red.items():
        print(f"- {rid}: {len(r['failed'])} failed, as they should before the code exists" if r["failed"] else f"- {rid}: already works, {r['passed']} passed")
    print(f"Commit the tests and verification/{name}/LOCK.json now, before any code is written.")
    return 0


# --- run --------------------------------------------------------------------

def fingerprint(root: pathlib.Path, files) -> tuple[str, dict]:
    hashes = {f: sha256_file(root / f) if (root / f).is_file() else None for f in sorted(files)}
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest(), hashes


def empty(path: pathlib.Path) -> bool:
    """A file with nothing in it that runs, such as most __init__.py files, so there is nothing to change."""
    try:
        text = path.read_text()
        return not (test_gap.py_statements(text) if path.suffix == ".py" else text.strip())
    except (OSError, ValueError, SyntaxError):
        return False


def strength(root: pathlib.Path, files: list[str], checks: list[dict], timeout: float) -> tuple[list[dict], list[dict], list[str]]:
    """How many small changes to each file the tests notice: (rows, unnoticed changes, reasons this is not enough)."""
    commands = []
    for check in checks:
        if set(check["kinds"]) & set(runners.TESTS) and check["runner"] != "cargo-test":       # cargo runs no Python or TypeScript
            setup = "unset PYTEST_ADDOPTS NODE_TEST_CONTEXT; " + "FV_REPORT=/dev/null " * (check["runner"] == "unittest")
            commands.append(setup + shlex.join(runners.command(check, root)))
    if not commands:
        return [], [], [f"{f}: no check of kind {', '.join(runners.TESTS)} can show whether tests notice a change in it. Add one" for f in files]
    try:
        report = test_gap.measure(root, files, commands, timeout=timeout)
    except (SystemExit, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        return [], [], [f"test strength could not be measured: {exc}"]
    rows, out = [], []
    for row in report["files"]:
        tried, missed = row["mutants_total"], row["mutants_survived"]
        share = (tried - missed) / tried if tried else None
        rows.append({"file": row["file"], "tried": tried, "caught": tried - missed, "strength": None if share is None else round(share, 4),
                     "limit": report["max_mutants_per_file"], "lines_not_run": row["lines_not_run"]})
        if share is None:
            out.append(f"{row['file']}: no change could be tried, because no test runs a line with something to change. Add a test that runs it")
        elif share < ENOUGH:
            out.append(f"{row['file']}: the tests noticed only {tried - missed} of {tried} small changes. At least {ENOUGH:.0%} is needed. Add tests that check the result")
    return rows, [{k: s[k] for k in ("file", "line", "change", "source")} for s in report["survivors"]], out


def approval(plan: dict, root: pathlib.Path, name: str, pr: dict | None) -> str:
    """Why nobody can be sure that a person approved this. Empty when it is certain."""
    if pr is None:
        return "" if approve.is_typed(plan) else "no person typed the approval on this computer. Ask one to read the brief and type " \
            f"/{approve.COMMAND} {name} {core.plan_hash(plan)[:approve.CODE]}"
    by = next((str(a.get("by")) for a in reversed(plan.get("approvals") or []) if isinstance(a, dict) and a.get("event") == "approved"), "")
    people = core.load_approvers(root, plan.get("source_commit"))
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
                    for t in tests_of(r, c, res, root) if t["outcome"] == "passed"}
            kinds[kind] = len(good)
            seen |= good
        rows.append({"id": r["id"], "statement": r["statement"], "kinds": kinds, "tests": len(seen)})
    return rows


def judge(root: pathlib.Path, name: str, timeout: float, pr: dict | None) -> dict:
    """Run everything and return the result. "failures" and "unsure" decide the verdict."""
    out = {"schema": "result/v1", "name": name, "ci": pr is not None, "verdict": "", "plan_sha256": None, "files_sha256": None, "at": "", "failures": [], "unsure": [],
           "requirements": [], "strength": [], "unnoticed": [], "locks": [], "checks": [], "files": {}}
    failures = out["failures"]
    try:
        need_git(root)
        plan, found = read_plan(root, name)
        out["plan_sha256"] = core.plan_hash(plan)
        failures += found
        if pr is not None:
            pr = {**pr, "reviews": read_reviews(pr["reviews"])}
        checks = []
        try:
            checks = read_checks(root, name)
        except Stop as exc:
            failures += exc.args
        locked, found = lock_problems(root, name, plan, checks)
        failures += found
        out["locks"] = locked["locks"] if locked else []
        tests = set(locked["files"]) if locked else set()
        code = sorted(core._listed(plan))
        out["files_sha256"], out["files"] = fingerprint(root, tests | set(code))
        failures += [f"{f} is in the plan and does not exist. Write it, or ask for a new plan" for f in code if not (root / f).is_file()]
        if plan.get("source_commit"):
            extra, error = core.unplanned_changes(plan, root, plan["source_commit"])
            failures += [error] if error else []
            failures += [f"{f} changed, and no requirement lists it. Undo the change, or ask for a new plan" for f in extra if f not in tests]
        results = [run_check(c, root, timeout) for c in checks]
        out["checks"] = [{k: r[k] for k in ("id", "runner", "kinds", "ok", "problems", "counts", "duration_sec", "tests", "output_tail")} for r in results]
        failures += [why_failed(r) for r in results if not r["ok"]]
        out["requirements"] = cover(plan, checks, results, root)
        failures += [f"{r['id']} needs {kind} evidence, and no passing {kind} test names it" for r in out["requirements"] for kind, n in r["kinds"].items() if not n]
        code = [f for f in code if not (f in tests and is_test(f)) and not f.endswith(PLAIN) and not empty(root / f)]
        measured = [f for f in code if f.endswith(MEASURED)]
        if failures:
            out["strength_skipped"] = "Test strength was not measured, because something above failed first."
        elif measured:
            out["strength"], out["unnoticed"], found = strength(root, measured, checks, timeout)
            failures += found
        out["unsure"] += [f"{f}: test strength cannot be measured for this kind of file, only for Python and TypeScript" for f in code if f not in measured]
        why = approval(plan, root, name, pr)
        out["unsure"] += [why] if why else []
        if fingerprint(root, out["files"])[0] != out["files_sha256"]:
            failures.append("a checked file changed while the checks ran. Run this again when nobody is editing")
    except Stop as exc:
        failures += exc.args
    except Exception as exc:                         # anything unexpected is a failure, never a verdict
        failures.append(f"the check could not finish ({type(exc).__name__}: {exc})")
    out["verdict"] = "NOT VERIFIED" if failures else "PARTLY VERIFIED" if out["unsure"] else "VERIFIED"
    out["at"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    return out


def _line(value) -> str:
    return " ".join(str(value).split())


def summary(result: dict) -> str:
    """RESULT.md, which is also what the command prints."""
    out = [f"# {result['verdict']}: {result['name']}", ""]
    for title, key in (("What is wrong", "failures"), ("What is not certain", "unsure")):
        if result[key]:
            out += [f"## {title}", "", *(f"- {_line(x)}" for x in result[key]), ""]
    if result["requirements"]:
        rows = [[r["id"], _line(r["statement"]), ", ".join(f"{k} ({n})" if n else f"{k} (none)" for k, n in r["kinds"].items()), r["tests"]] for r in result["requirements"]]
        out += ["## Requirements", "", md_table(["Requirement", "What it says", "Checks that ran, with passing tests", "Tests"], rows), ""]
    if result["strength"] or result.get("strength_skipped"):
        out += ["## Do the tests notice changes?", ""]
        out += [result["strength_skipped"], ""] if result.get("strength_skipped") else []
        for s in result["strength"]:
            most = f" (at most {s['limit']} are tried in a file)" if s["tried"] >= s["limit"] else ""
            out.append(f"- {s['file']}: noticed {s['caught']} of {s['tried']} small changes tried{most}")
        out += [""] if result["strength"] else []
        if result["unnoticed"]:
            out += ["Changes no test noticed:", "", *(f"- {u['file']}:{u['line']}: {_line(u['change'])}" for u in result["unnoticed"]), ""]
    if result["locks"]:
        again = result["locks"][1:]
        out += ["## Test lock", "", f"The tests were locked again {len(again)} time{'s' * (len(again) != 1)} after the first lock."]
        out += ["", *(f"- {_line(x.get('at'))}: {_line(x.get('reason'))}" for x in again)] if again else []
        out.append("")
    return "\n".join([*out, "## Limits", "", f"- {PROOF_NOTE}", f"- {CI_NOTE if result['ci'] else LIMIT_NOTE}", "",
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


def quick(root: pathlib.Path, name: str, timeout: float) -> int:
    """The fast checks only, for use while writing code. It never gives a verdict."""
    try:
        plan, _ = read_plan(root, name)
        checks = [c for c in read_checks(root, name) if not set(c["kinds"]) & HEAVY]
    except Stop as exc:
        print("The quick check could not run.\n" + "\n".join(f"- {_line(a)}" for a in exc.args))
        return 1
    results = [run_check(c, root, timeout) for c in checks]
    bad = [why_failed(r) for r in results if not r["ok"]]
    for r in plan["requirements"]:
        light = [k for k in r["checks"] if k not in HEAVY]
        tests = [(k, [t for c, res in zip(checks, results) if k in c["kinds"] for t in tests_of(r, c, res, root)]) for k in light]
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
        p.add_argument("--pr-reviews", help="JSON from: gh api repos/OWNER/REPO/pulls/N/reviews --paginate")
        p.add_argument("--pr-head", help="head commit of the pull request")
        p.add_argument("--pr-author", help="login that opened the pull request")
    args = parser.parse_args()
    root = pathlib.Path(args.root).resolve()
    if args.do == "lock":
        return lock(root, args.name, args.reason, args.timeout)
    given = (args.pr_reviews, args.pr_head, args.pr_author)
    if args.ci != any(given) or args.ci and not all(given):
        parser.error("--ci needs --pr-reviews, --pr-head and --pr-author, and they need --ci")
    if args.quick:
        if args.ci:
            parser.error("--quick gives no verdict, so it cannot be used with --ci")
        return quick(root, args.name, args.timeout)
    return run(root, args.name, args.timeout, {"reviews": args.pr_reviews, "head": args.pr_head, "author": args.pr_author} if args.ci else None)


if __name__ == "__main__":
    sys.exit(main())
