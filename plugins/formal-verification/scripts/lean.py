"""No more tests than needed, and none removed that would be missed.

Each test belongs to a requirement of the plan. When tests are locked again, those of every earlier lock for the same
requirements are taken from git and run on today's code. A small change to the code that they notice and today's tests do not
is a lost catch. verify.py makes the changes and decides the verdict. Standard library only.
"""
from __future__ import annotations

import ast
import difflib
import hashlib
import json
import os
import pathlib
import re
import shlex
import subprocess

import page_strength
import plan_build
import prove
import runners

SHOWN, WIDE = 40, 500                                # lines shown of one old test or file, and characters of a line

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


def page_errors(result: dict) -> dict[str, set[str]]:
    """The errors that stopped scripts of the page in each browser test."""
    return {t["id"]: set(errors or ()) for t, errors in zip(result["tests"], result["page_errors"])}


def noticed_page(result: dict, before: dict[str, set[str]]) -> set[str]:
    """The browser tests that noticed a change to a page: an expect failed, and the trace shows that no server failed and that
    no script stopped with an error it does not have without the change (before)."""
    now = page_errors(result)
    return {t["id"] for t, asserted, error, thrown in zip(result["tests"], result["asserted"], result["server_errors"], result["page_errors"])
            if t["outcome"] == "failed" and asserted is True and error is False and thrown is not None and now[t["id"]] <= before.get(t["id"], set())}


def locked_on(lock: dict) -> str:
    return f"the tests locked on {lock['locks'][-1].get('at')}"


def why_changed(old: dict, lock: dict) -> str:
    """The reason given when these tests were replaced."""
    before, after = old["locks"], lock["locks"]
    if len(before) < len(after) and after[:len(before)] == before:
        return f'the reason given: "{" ".join(str(after[len(before)].get("reason")).split())}"'
    return "no reason was given"


def unchanged(old: dict, new: dict) -> set[str]:
    """The requirements that say the same in two versions of a plan, with the decisions they rest on."""
    def entries(plan):
        decided = {d.get("id"): [d.get(k) for k in ("question", "options", "status", "settled")] for d in plan.get("decisions") or []}
        return {r["id"]: (r, [decided.get(i) for i in r.get("decisions") or []]) for r in plan["requirements"]}
    before, after = entries(old), entries(new)
    return {i for i in after if before.get(i) == after[i]}


def earlier(history: list[tuple[str, str, dict]], lock: dict, name: str, plan: dict, plan_of, here: set[str] = frozenset()) -> tuple[list[tuple], list[str], list[str]]:
    """(the earlier locks to compare with, newest first; what a person must look at; what is only noted).

    history has (commit, plan folder, lock), oldest first. All of them count, not only the newest: several small steps must
    not lose what one big step would not. Each pick is (commit, folder, lock, ids): ids are the requirements to compare
    when the plan has changed since, None for all of them. plan_of(commit, folder, sha256) finds the plan of a lock.
    here: the plan folders that have a lock today. The tests of those are checked with their own plan.
    """
    def files(folder, given):                        # a plan folder may have been renamed
        return {f.replace(f"verification/{folder}/", "verification/*/", 1): sha for f, sha in given["files"].items()}
    pick, look, notes, seen, noted = [], [], [], [], set()

    def left_out(folder, old, which):                # one note is enough for a folder that is gone
        if folder != name and folder not in {*here, *noted}:
            noted.add(folder)
            notes.append(f"{locked_on(old)}, locked in verification/{folder}, were for another plan, so they were not compared with today's{which}. If that folder was only renamed, read what changed in the tests")
    for n, entry in enumerate(lock["locks"][:-1], 1):
        if not any(old["locks"] == lock["locks"][:n] for _, _, old in history):
            look.append(f"Git has no commit with the tests that were locked on {entry.get('at')}, so nobody can tell whether a catch was lost when they changed; the reason given: \"{lock['locks'][n].get('reason')}\"")
    for commit, folder, old in reversed(history):
        mine, ids = files(folder, old), None
        if mine == files(name, lock) or (mine, old["plan_sha256"]) in seen:
            continue
        seen.append((mine, old["plan_sha256"]))
        if old["plan_sha256"] != lock["plan_sha256"]:
            before = plan_of(commit, folder, old["plan_sha256"])
            if before is None:
                if folder == name:
                    look.append(f"Git does not have the version of the plan that {locked_on(old)} were for, so they were not compared with today's; {why_changed(old, lock)}")
                left_out(folder, old, "")
                continue
            ids = unchanged(before, plan)
            other = [r["id"] for r in plan["requirements"] if r["id"] not in ids]
            if folder == name:
                notes.append(f"{locked_on(old)} were for another version of the plan, so they were not compared with today's" + (f" for {', '.join(other)}, which changed or {'is' if len(other) == 1 else 'are'} new" if ids and other else "" if ids else ". Every requirement changed"))
            if other:
                left_out(folder, old, f" for {', '.join(other)}" if ids else "")
            if not ids:
                continue
        if folder != name:
            notes.append(f"{'The same plan' if ids is None else ', '.join(sorted(ids))} was locked before in verification/{folder}, so those tests are compared too")
        pick.append((commit, folder, old, ids))
        models = sorted(f for f in {*old["files"], *lock["files"]} if f.endswith(plan_build.SPECS) and not plan_build.CONFIG.fullmatch(f) and old["files"].get(f) != lock["files"].get(f))
        if models and (ids is None or any(r["id"] in ids and "model" in r["checks"] for r in plan["requirements"])):
            look.append(f"{', '.join(models)} changed since {locked_on(old)}. Changes to the code cannot show whether a model still checks as much; {why_changed(old, lock)}")
    return pick, look, notes


def read(root: pathlib.Path, commit: str, files: dict[str, str]) -> dict[str, bytes]:
    """The locked files as they were in a commit. Raises ValueError when git does not have exactly those."""
    out = {}
    for rel, sha in files.items():
        done = subprocess.run(["git", "-C", str(root), "show", f"{commit}:./{rel}"], capture_output=True, timeout=60)
        if done.returncode != 0 or hashlib.sha256(done.stdout).hexdigest() != sha:
            raise ValueError(f"{rel} cannot be read from git as it was locked")
        out[rel] = done.stdout
    return out


def places(rel: str, text: str) -> list[tuple[str, int, int]]:
    """(name, first line, line after the last) of each test in a file, from its text."""
    if rel.endswith(".py"):
        try:
            nodes = [n for n in ast.walk(ast.parse(text)) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")]
        except (SyntaxError, ValueError):
            return []
        return [(n.name, min(x.lineno for x in (n, *n.decorator_list)) - 1, n.end_lineno) for n in nodes]
    if not rel.endswith(runners.SOURCES) or rel.endswith(".rs"):
        return []
    mask, out = prove.code_mask(text), []
    for m in re.finditer(r"""(?<![\w.])(?:test|it)(?:\.\w+)*\s*\(\s*(["'`])((?:(?!\1)[^\\\n])+)\1""", text):
        if mask[m.start()] == text[m.start()]:       # not in a comment or a text
            depth, end = 1, text.index("(", m.start()) + 1
            while depth and end < len(mask):
                depth += (mask[end] in "([{") - (mask[end] in ")]}")
                end += 1
            out.append((m[2], text.count("\n", 0, m.start()), text.count("\n", 0, end) + 1))
    return out


def is_test_of(test: str, name: str, rel: str) -> bool:
    """Whether a test in a report has this name in the file."""
    if rel.endswith(".py"):
        return re.split(r"[.:]", test.split("[")[0])[-1] == name
    return any(i == name or i.endswith(f" > {name}") for i in (test, re.sub(r" \[[^\]]*\]$", "", test)))


def gone(before: list[str], after: list[str]) -> list[str]:
    """The lines that were taken out or changed, with what stands there now."""
    out = []
    for kind, a, b, c, d in difflib.SequenceMatcher(None, before, after, autojunk=len(before) > 2000).get_opcodes():
        if kind in ("delete", "replace"):
            out += [f"- {x}" for x in before[a:b] if x.strip()] + [f"+ {x}" for x in after[c:d] if x.strip()]
    return ["".join(c if c.isprintable() else " " if c == "\t" else "?" for c in x) for x in out]


def taken_out(files: dict[str, bytes], today, tests: list[tuple[str, str]], commit: str) -> list[str]:
    """What a person must see before old tests are given up: for each of them its name, then the lines that are gone.

    tests has (name in the report, file). A test that cannot be found by its name stands for its whole file. Helpers and
    data that changed come last, because they can hold the cases. today(file) is the text of a file now, or None.
    """
    def few(rel, lines):
        """The lines, or as many as a person reads, and then how to see all."""
        out = [x if len(x) <= WIDE else x[:WIDE] + " ..." for x in lines[:SHOWN]]
        return out if out == lines else [*out, f"(There is more. See all of it: git diff {commit} -- {shlex.quote(rel)})"]

    def cut(rel, text, test=None):
        """The lines of one test, or those outside all tests."""
        lines, found = text.split("\n"), places(rel, text)
        if test is not None:
            return [x for name, a, b in found if is_test_of(test, name, rel) for x in lines[a:b]]
        inside = {i for _, a, b in found for i in range(a, b)}
        return [x for i, x in enumerate(lines) if i not in inside]
    old = {rel: data.decode(errors="replace").replace("\r\n", "\n") for rel, data in files.items()}
    now = {rel: (today(rel) or "").replace("\r\n", "\n") for rel in old}
    out, whole = [], set()
    for test, rel in tests:
        if rel not in old:
            out.append(f"{test}: its file is not known, so read what changed in all tests")
            continue
        rel = next((f for f in (rel, *old) if cut(f, old[f], test)), rel)        # the test may be inherited from another file
        before, after = cut(rel, old[rel], test), cut(rel, now[rel], test)
        if not before:
            if rel in whole:
                continue
            whole.add(rel)
            before, after = old[rel].split("\n"), now[rel].split("\n")
        lines, title = gone(before, after), f"{test} ({rel})" if test and test != rel else rel
        out += [f"{title}:", *few(rel, lines)] if lines else [f"{title}: the same as today"]
    for rel in sorted(set(old) - whole):
        lines = [] if re.fullmatch(r"verification/[^/]+/checks\.json", rel) else gone(cut(rel, old[rel]), cut(rel, now[rel]))
        out += [f"{rel}{', outside its tests' if places(rel, old[rel]) else ''}:", *few(rel, lines)] if lines else []
    return out


class OldTests:
    """The tests of an earlier lock, run on today's code in a copy."""

    def __init__(self, files: dict[str, bytes], today: dict, name: str, ids: set[str] | None, run, timeout: float):
        """run(check, timeout, prepare, each) runs one check in a new copy, as verify.run_check does. ids: only the tests that
        name one of these requirements count; None for all tests."""
        self.files, self.extra, self.run, self.timeout = files, set(today) - set(files), run, timeout
        self.before: dict[str, dict[str, set[str]]] = {}            # for each browser check, what goes wrong on the page without a change
        self.checks, self.failing, self.broken = [], [], []         # failing: (test, file) that does not agree with today's code
        for check in json.loads(files[f"verification/{name}/checks.json"])["checks"]:
            if check["runner"] == "cargo-test" or not set(check["kinds"]) & NOTICING:
                continue
            both = [run(check, timeout, self.put) for _ in range(2)]                # a test that changes its mind shows nothing
            bad = {t["id"] for r in both for t in r["tests"] if t["outcome"] != "passed"}
            good = set.intersection(*({t["id"] for t in r["tests"]} for r in both)) - bad
            nothing = not good and not bad or not bad and not all(r["ok"] for r in both)
            if ids is not None:
                good, bad = self.about(ids, both, good, bad)
            where = {t["id"]: f for r in both for t, f in zip(r["tests"], r["test_files"])}
            for i in sorted(bad):                    # a file that did not load is reported as one test, sometimes with the path of the copy
                file = next((f for r in both for f in r["not_loaded"] if i in (f, f.rpartition(".")[0].replace("/", ".")) or i.endswith(f"/{f}")), None)
                self.failing.append((file or i, file or where.get(i, "")))
            if nothing:
                inside = [os.path.normpath(p) for p in check["paths"]]
                self.broken.append((check["id"], "; ".join(dict.fromkeys(p for r in both for p in r["problems"])) or "no test ran",
                                    sorted(f for f in files if places(f, files[f].decode(errors="replace")) and any(f == p or f.startswith(p + "/") for p in inside))))
            if good:
                slow = max(r["duration_sec"] for r in both)
                self.checks.append((check, min(timeout, 10 + 5 * slow), page_strength.times(slow, len(good | bad)), good))

    def about(self, ids: set[str], results: list[dict], good: set[str], bad: set[str]) -> tuple[set[str], set[str]]:
        """Only what is about these requirements. A test that also names a changed one may fail today."""
        named = {t["id"]: set(t["requirements"]) for r in results for t in r["tests"]}
        lost = {i for r in results for i in r["lost"]
                if any(ids & set(runners.requirement_ids(self.files.get(f, b"").decode(errors="replace"))) for f in r["not_loaded"])}
        return {i for i in good if named[i] & ids}, {i for i in bad if named[i] and named[i] <= ids or i in lost}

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
            if change["page"] and check["id"] not in self.before:
                self.before[check["id"]] = page_errors(self.run(check, min(self.timeout, page_limit), self.put, each))
            failed = noticed_page(result, self.before[check["id"]]) if change["page"] else {t["id"] for t in result["tests"] if t["outcome"] == "failed"} - set(result["lost"])
            if failed & good:
                return "caught"
            if not result["tests"] or any(t["outcome"] != "passed" for t in result["tests"] if t["id"] in good) or not good <= {t["id"] for t in result["tests"]}:
                status = "stopped"
        return status
