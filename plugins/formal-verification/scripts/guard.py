#!/usr/bin/env python3
"""Keep approvals with people and agents in their role.

  guard.py hook       read one PreToolUse or PostToolUse event on stdin (hooks/hooks.json calls this)

Before a file tool runs, the guard refuses a file that belongs to someone else. A shell line cannot be read fully, so
the guard refuses the plain cases and, after every tool call, compares the locked files with verification/<name>/LOCK.json.
This keeps honest work honest. It is not a security boundary: verify.py and CI catch what it misses.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from gate import bare, folders, git, segments  # noqa: E402

TEST_FOLDERS = {"test", "tests", "e2e", "spec"}
TEST_NAMES = ("test_*", "*_test.*", "*.test.*", "*.spec.*", "conftest.py")
TESTER = "plan-test-writer"
APPROVE = ("Only a person approves a plan. Ask them to read the brief and type "
           "/formal-verification:formalize-approve <name> <code>, with the code shown on it.")
APPROVALS = re.compile(r"\.claude/+formal-verification(?![\w.-])|formal-verification/+approvals\.jsonl", re.I)
UNREADABLE = re.compile(r"plan\.py\b.*\b(?:approve|mark-ready)\b|approve\.py|formalize-approve|" + APPROVALS.pattern, re.I | re.S)
HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n[ \t]*\2(?=\n|\)|$)", re.S)
REDIRECT = re.compile(r">[>|]?\s*([^\n;|&<>]+)")
SHELLS = {"sh", "bash", "zsh", "dash", "eval"}
SCRIPTING = re.compile(r"python[\d.]*|node|ruby|perl|php|deno|bun")
DRIVERS = {"claude", "tmux", "screen", "osascript", "expect", "crontab"}      # these can type a command, or run Claude
# These may name the approvals log: they read it, or only print or save the words.
READERS = {"cat", "ls", "head", "tail", "grep", "rg", "wc", "stat", "jq", "less", "diff", "test", "[", "echo", "printf", "git", "gh"}


# --- files ------------------------------------------------------------------------------------

def same(a: pathlib.Path, b: pathlib.Path) -> bool:
    """The same file, also under another spelling on a disk that ignores case."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return str(a).casefold() == str(b).casefold()


def root_of(path: pathlib.Path, cwd: pathlib.Path) -> pathlib.Path | None:
    for mark in (".git", "verification"):
        for folder in path.parents:
            if (folder / mark).exists():
                return folder
    return cwd if path.is_relative_to(cwd) else None


def in_verification(path: pathlib.Path, root: pathlib.Path | None, cwd: pathlib.Path) -> tuple[str, ...]:
    """The parts of the path below the project's verification folder; empty when it is elsewhere."""
    for folder in reversed(path.parents):
        if folder.name.casefold() == "verification" and (folder.parent in (root, cwd) or any(folder.glob("*/PLAN.json")) or any(folder.glob("*/LOCK.json"))):
            return path.relative_to(folder).parts
    return ()


def is_test(parts: tuple[str, ...]) -> bool:
    *inside, name = [p.casefold() for p in parts]
    return bool(TEST_FOLDERS & set(inside)) or any(fnmatch.fnmatchcase(name, pattern) for pattern in TEST_NAMES)


def locks_above(folder: pathlib.Path) -> set[pathlib.Path]:
    return {lock for up in (folder, *folder.parents) for lock in (up / "verification").glob("*/LOCK.json")}


def locked(lock: pathlib.Path) -> dict[pathlib.Path, str]:
    """The files a lock lists, with their hashes. Paths in it start at the folder that holds verification/."""
    try:
        files = json.loads(lock.read_text())["files"]
        if not all(isinstance(sha, str) for sha in files.values()):
            raise ValueError("a hash is not text")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"{lock} cannot be read ({exc}); restore it from git, or have {TESTER} lock the tests again") from exc
    return {lock.parents[2] / rel: sha for rel, sha in files.items()}


def refuse_file(given: str, role: str, cwd: pathlib.Path) -> str:
    """Why this agent may not write this file, or an empty string."""
    path = (cwd / os.path.expanduser(given)).resolve()
    private = (pathlib.Path.home() / ".claude" / "formal-verification").resolve()
    if any(same(p, private) for p in (path, *path.parents)):
        return f"{given} records what people approved, so no agent writes there. {APPROVE}"
    root = root_of(path, cwd)
    area = in_verification(path, root, cwd)
    shown = path.relative_to(root).as_posix() if root else str(path)
    # A plan may itself be called "tests", so only what is below verification/<name>/ is judged there.
    test = is_test(area[1:] or area or (path.relative_to(root).parts if root else path.parts))
    if role == TESTER and not (test or len(area) == 2 and area[1] == "checks.json"):
        return f"{shown} is not a test. {TESTER} writes only test files and verification/<name>/checks.json. Leave the code to plan-coder, and report what it must do."
    if role == "plan-coder" and area:
        return f"{shown} belongs to the plan and its checks. plan-coder writes only code. Report what is wrong with it instead."
    if role == "plan-coder" and test:
        return f"{shown} is a test, and {TESTER} owns the tests. Change the code so the test passes. If the test is wrong, stop and report why."
    if role == "app-tester" and not (len(area) > 2 and area[1] == "app-test"):
        return f"{shown} is outside verification/<name>/app-test/, the only folder app-tester writes to. Put your notes there and report what must change."
    if role == TESTER:
        return ""
    ask = f"The tests were agreed before the code. Change the code instead, or ask {TESTER} to change the test."
    if len(area) == 2 and area[1].casefold() == "lock.json":
        return f"{shown} is the lock on the tests, so nobody edits it by hand. {ask}"
    broken = None
    for lock in sorted(locks_above(path.parent)):
        try:
            if any(same(path, file.resolve()) for file in locked(lock)):
                return f"{shown} is locked by {lock.relative_to(lock.parents[2]).as_posix()} and belongs to {TESTER}. {ask}"
        except ValueError as exc:
            broken = exc                       # another lock may still list the file
    if broken:
        raise broken
    return ""


# --- shell commands ---------------------------------------------------------------------------

def action(words: list[str], script: str) -> str | None:
    """What a script is told to do: the first word after it that is not an option. None when the script is not run."""
    for i, word in enumerate(words):
        if os.path.basename(word) == f"{script}.py" or (word == script and words[i - 1:i] == ["-m"]):
            rest = words[i + 1:]
            while rest and rest[0].startswith("-"):
                rest = rest[1 if "=" in rest[0] else 2:]
            return rest[0] if rest else ""
    return None


def refuse_command(command: str, depth: int = 0) -> str:
    """Why this shell line may not run, or an empty string."""
    bodies = [body for _, _, body in HEREDOC.findall(command)]
    parts = segments(command)
    if parts is None or depth > 4:
        return f"This line cannot be read, and it names an approval. {APPROVE}" if UNREADABLE.search(command) else ""
    lines = [[w.strip("\x60") for w in bare(p["words"])] for p in parts]
    if "formalize-approve" in command and any(os.path.basename(w) in DRIVERS for words in lines for w in words):
        return APPROVE
    if any(APPROVALS.search(target) for target in REDIRECT.findall(HEREDOC.sub("", command))):
        return f"The approvals log is written only when a person approves. {APPROVE}"
    for words in lines:
        if not words:
            continue
        told = action(words, "plan")
        if told in ("approve", "mark-ready") or action(words, "approve") == "hook":
            return APPROVE
        if told and re.search(r"[$\x60]", told):
            return f"Write out what plan.py should do instead of '{told}'. {APPROVE}"
        named = any(APPROVALS.search(w) for w in words) and words[0] not in READERS
        if named or SCRIPTING.fullmatch(words[0]) and any(APPROVALS.search(b) for b in bodies):
            return f"The approvals log is written only when a person approves. {APPROVE}"
        inner = [a or b for w in words if re.search(r"\s", w) for a, b in re.findall(r"\$\(([^()]+)\)|\x60([^\x60]+)\x60", w)]
        if words[0] in SHELLS:
            inner += [w for w in words[1:] if re.search(r"\s", w)] + bodies
        for line in inner:
            if why := refuse_command(line, depth + 1):
                return why
    return ""


# --- after a command --------------------------------------------------------------------------

def changed(event: dict, cwd: pathlib.Path) -> list[str]:
    """What no longer matches a lock, in the folders this call could have worked in."""
    command = str((event.get("tool_input") or {}).get("command") or "")
    locks: set[pathlib.Path] = set()
    for folder in {str(cwd), *folders(segments(command) or [], str(cwd))}:
        locks |= locks_above(pathlib.Path(folder).resolve())
        top = git(folder, "rev-parse", "--show-toplevel")
        listed = git(top, "ls-files", "-coz", "--exclude-standard", "--", ":(glob)**/verification/*/LOCK.json") if top else ""
        locks |= {(pathlib.Path(top) / rel).resolve() for rel in (listed or "").split("\0") if rel and (pathlib.Path(top) / rel).exists()}
    out = []
    for lock in sorted(locks):
        try:
            files = locked(lock)
        except ValueError as exc:
            out.append(str(exc))
            continue
        for path, sha in files.items():
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
                state = "changed" if path.is_file() else "is gone"
                out.append(f"{path.relative_to(lock.parents[2]).as_posix()} {state} after it was locked by {lock.relative_to(lock.parents[2]).as_posix()}")
    return out


def decide(event: dict) -> dict | None:
    """The answer to one hook event. None lets the call go on."""
    tool, given = event.get("tool_name"), event.get("tool_input") or {}
    role = str(event.get("agent_type") or "").rsplit(":", 1)[-1]
    cwd = pathlib.Path(event.get("cwd") or ".").resolve()
    if event.get("hook_event_name") == "PostToolUse":
        found = changed(event, cwd) if role != TESTER else []
        return {"decision": "block", "reason": f"{'; '.join(found)}. Put it back as it was. If a test is wrong, stop and ask {TESTER} to change it."} if found else None
    why = ""
    if tool == "CronCreate":
        why = APPROVE if "formalize-approve" in json.dumps(given).casefold() else ""
    elif tool == "Bash":
        why = refuse_command(str(given.get("command") or ""))
    elif tool in ("Write", "Edit", "NotebookEdit"):
        path = given.get("file_path") or given.get("notebook_path")
        if not path:
            raise ValueError(f"the {tool} call names no file")
        why = refuse_file(str(path), role, cwd)
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": why}} if why else None


def hook() -> int:
    try:
        out = decide(json.load(sys.stdin))
        if out:
            print(json.dumps(out))
        return 0
    except Exception as exc:  # a broken guard must not stop other work; exit 1 is reported and does not block
        print(f"formal-verification guard: {type(exc).__name__}: {exc}. This call was not checked.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    if sys.argv[1:] != ["hook"]:
        sys.exit("usage: guard.py hook")
    sys.exit(hook())
