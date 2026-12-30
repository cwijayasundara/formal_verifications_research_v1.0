"""No more tests than needed, and none removed that would be missed.

Each test belongs to a requirement of the plan. When tests are locked again, those of every earlier lock for the same
plan are taken from git and run on today's code. A small change to the code that they notice and today's tests do not
is a lost catch. verify.py makes the changes and decides the verdict. Standard library only.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import subprocess

import page_strength
import plan_build
import runners

NOTICING = {*runners.TESTS, "browser"}               # kinds of checks that a change to the code can make fail


def untraced(plan: dict, results: list[dict]) -> list[str]:
    """The tests that name no requirement of the plan."""
    ids = {r["id"] for r in plan["requirements"]}
    return [t["id"] for r in results if r["runner"] in runners.TEST_RUNNERS for t in r["tests"] if not ids & set(t["requirements"])]


def lost(old: list[dict], new: list[dict]) -> list[dict]:
    """The changes that the old tests noticed and the new ones do not. "at" tells two places on one line apart."""
    def key(change):
        return change["file"], change["line"], change["change"], change.get("at")
    kept = {key(c) for c in new}
    return [c for c in old if key(c) not in kept]


def noticed_page(result: dict) -> set[str]:
    """The browser tests that noticed a change to a page: an expect failed, and the trace shows that no server failed."""
    return {t["id"] for t, asserted, error in zip(result["tests"], result["asserted"], result["server_errors"])
            if t["outcome"] == "failed" and asserted is True and error is False}


def locked_on(lock: dict) -> str:
    return f"the tests locked on {lock['locks'][-1].get('at')}"


def earlier(history: list[tuple[str, dict]], lock: dict) -> tuple[list[tuple[str, dict]], list[str], list[str]]:
    """(the earlier locks to compare with, newest first; what is not certain; what is only noted).

    All of them, not only the newest: several small steps must not lose what one big step would not.
    """
    pick, unsure, notes = [], [], []
    committed = {len(old["locks"]) for _, old in history}
    for n, entry in enumerate(lock["locks"][:-1], 1):
        if n not in committed:
            unsure.append(f"git has no commit with the tests that were locked on {entry.get('at')}, so nobody can tell whether a catch was lost when they changed. "
                          "A person must read the reason. Commit right after each lock")
    for commit, old in reversed(history):
        if old["files"] in (lock["files"], *(o["files"] for _, o in pick)):
            continue
        if old["plan_sha256"] != lock["plan_sha256"]:
            notes.append(f"{locked_on(old)} were for another version of the plan, so they were not compared with today's")
            continue
        pick.append((commit, old))
        models = sorted(f for f in {*old["files"], *lock["files"]} if f.endswith(plan_build.SPECS) and not plan_build.CONFIG.fullmatch(f)
                        and old["files"].get(f) != lock["files"].get(f))
        if models:
            unsure.append(f"{', '.join(models)} changed since {locked_on(old)}. Changes to the code cannot show whether a model still checks as much. A person must compare the two")
    return pick, unsure, notes


def read(root: pathlib.Path, commit: str, files: dict[str, str]) -> dict[str, bytes]:
    """The locked files as they were in a commit. Raises ValueError when git does not have exactly those."""
    out = {}
    for rel, sha in files.items():
        done = subprocess.run(["git", "-C", str(root), "show", f"{commit}:./{rel}"], capture_output=True, timeout=60)
        if done.returncode != 0 or hashlib.sha256(done.stdout).hexdigest() != sha:
            raise ValueError(f"{rel} cannot be read from git as it was locked")
        out[rel] = done.stdout
    return out


class OldTests:
    """The tests of an earlier lock, run on today's code in a copy."""

    def __init__(self, files: dict[str, bytes], today: dict, name: str, run, timeout: float):
        """run(check, timeout, prepare, each) runs one check in a new copy, as verify.run_check does."""
        self.files, self.extra, self.run, self.timeout = files, set(today) - set(files), run, timeout
        self.checks, self.failing, self.broken = [], [], []         # failing: tests that do not agree with today's code
        for check in json.loads(files[f"verification/{name}/checks.json"])["checks"]:
            if check["runner"] == "cargo-test" or not set(check["kinds"]) & NOTICING:
                continue
            both = [run(check, timeout, self.put) for _ in range(2)]                # a test that changes its mind shows nothing
            bad = {t["id"] for r in both for t in r["tests"] if t["outcome"] != "passed"}
            good = set.intersection(*({t["id"] for t in r["tests"]} for r in both)) - bad
            self.failing += sorted(bad)
            if not good and not bad or not bad and not all(r["ok"] for r in both):
                self.broken.append(f"check {check['id']}: {'; '.join(p for r in both for p in r['problems']) or 'no test ran'}")
            if good:
                slow = max(r["duration_sec"] for r in both)
                self.checks.append((check, min(timeout, 10 + 5 * slow), page_strength.times(slow, len(good | bad)), good))

    def put(self, copy: pathlib.Path) -> None:
        """Put these tests in the place of today's."""
        for rel in self.extra:
            (copy / rel).unlink(missing_ok=True)
        for rel, data in self.files.items():
            (copy / rel).parent.mkdir(parents=True, exist_ok=True)
            (copy / rel).write_bytes(data)

    def attempt(self, change: dict) -> str:
        """caught, survived or stopped, by the same rules as for today's tests. Only a failed expect notices a change to a page."""
        status = "survived"

        def prepare(copy):
            self.put(copy)
            (copy / change["file"]).write_text(change["text"])
        for check, limit, (page_limit, each), good in self.checks:
            if not set(check["kinds"]) & ({"browser"} if change["page"] else set(runners.TESTS)):
                continue
            result = self.run(check, min(self.timeout, page_limit), prepare, each) if change["page"] else self.run(check, limit, prepare)
            failed = noticed_page(result) if change["page"] else {t["id"] for t in result["tests"] if t["outcome"] == "failed"} - set(result["lost"])
            if failed & good:
                return "caught"
            if not result["tests"] or any(t["outcome"] != "passed" for t in result["tests"] if t["id"] in good) or not good <= {t["id"] for t in result["tests"]}:
                status = "stopped"
        return status
