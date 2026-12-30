#!/usr/bin/env python3
"""Keep approvals with people and agents in their role.

  guard.py hook       read one PreToolUse or PostToolUse event on stdin (hooks/hooks.json calls this)

Before a file tool runs, the guard refuses a file that belongs to someone else. In Bash it refuses to run the approval
script, and only readers and git may name the approvals log or a lock. After every tool call it compares the locked files
with verification/<name>/LOCK.json, and the lock with the committed one. A second Claude session could type an approval, so
a command that starts one must show all it is told. This closes the plain routes only and keeps honest work honest. It is
not a shell sandbox: a script file can still do anything, so verify.py and CI are the real gate.
"""
from __future__ import annotations

import fnmatch
import glob
import hashlib
import itertools
import json
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from gate import KEYWORDS, bare, folders, git, segments  # noqa: E402

TEST_FOLDERS = {"test", "tests", "e2e", "spec"}
TEST_NAMES = ("test_*", "*_test.*", "*.test.*", "*.spec.*", "conftest.py")
TESTER = "plan-test-writer"
APPROVE = ("Only a person approves a plan. Ask them to read the brief and type "
           "/formal-verification:formalize-approve <name> <code>, with the code shown on it.")
ACCEPT = ("Only a person accepts that locked tests changed. Show them the list that verify.py run prints, and ask them to type the command under it, "
          "/formal-verification:formalize-accept <name> <code>.")
TYPED = re.compile(r"formalize-(approve|accept)", re.I)
SESSION = ("This would start a second Claude session, and what it is told cannot all be seen here. Such a session could type an approval that only a person may give. "
           "Write the whole text in quotes in the command itself, without $ or backticks, a pipe, a heredoc or an input file, or ask the person to start it.")
CLAUDE = re.compile(r"(?:.*/)?claude(?:-code)?(?:@[\w.^~-]+)?", re.I)
# These start no session that can be told something.
NO_SESSION = {"mcp", "plugin", "plugins", "doctor", "update", "upgrade", "install", "auth", "agents", "setup-token", "config", "-v", "--version", "-h", "--help"}
FETCHERS = {"npx": (), "bunx": (), "pnpx": (), "npm": ("exec", "x"), "pnpm": ("exec", "dlx"), "yarn": ("exec", "dlx"), "bun": ("x",)}       # they run a package
TERMINALS = {"tmux", "screen", "script", "expect", "unbuffer"}         # they start a program that is typed into later
WITH_VALUE = {"-a", "-I", "-n", "-P", "-L", "-d", "-s", "-E"}          # of xargs
HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n[ \t]*\2(?=\n|\)|$)", re.S)
SHELLS = {"sh", "bash", "zsh", "dash", "eval"}
STARTERS = KEYWORDS | {"exec", "nohup", "sudo", "xargs", "builtin"}
SCRIPTING = re.compile(r"python[\d.]*|node|ruby|perl|php|deno|bun")
INLINE = re.compile(r"-[A-Za-z]*[ce]|-p$|--eval|--print")          # the program text follows, as in python3 -c
# Program text may not name these. What the text really does cannot be read.
CODE = re.compile(r"\b(?:import|from)\s+[\w., \t]*\bapprove\b|(?:import_module|__import__)\W+approve\b|\bapprove\.py|\bplan\.py\b.*\b(?:approve|mark-ready)\b"
                  r"|formalize-(?:approve|accept)|formal-verification/+approvals|\bapprovals\.jsonl|--pr-reviews|(?<![\w-])LOCK\.json", re.I | re.S)
# These may name the approvals log or a lock: they read it, or only print the words.
READERS = {"cat", "ls", "head", "tail", "grep", "rg", "wc", "stat", "jq", "less", "diff", "test", "[", "echo", "printf", "cd", "pushd", "sort", "uniq", "cut"}
GIT_READS = {"add", "commit", "diff", "log", "show", "status", "grep", "blame", "ls-files", "push"}
PATTERN = re.compile(r"[*?[]")
LOCKS = ":(glob)**/verification/*/LOCK.json"


# --- files ------------------------------------------------------------------------------------

def same(a: pathlib.Path, b: pathlib.Path) -> bool:
    """The same file, also under another spelling on a disk that ignores case."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return str(a).casefold() == str(b).casefold()


def in_approvals(path: pathlib.Path) -> bool:
    private = (pathlib.Path.home() / ".claude" / "formal-verification").resolve()
    return any(same(p, private) for p in (path, *path.parents))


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
    if in_approvals(path):
        return f"{given} records what people approved, so no agent writes there. {APPROVE}"
    root = root_of(path, cwd)
    area = in_verification(path, root, cwd)
    shown = path.relative_to(root).as_posix() if root else str(path)
    # A plan may itself be called "tests", so only what is below verification/<name>/ is judged there.
    test = is_test(area[1:] or area or (path.relative_to(root).parts if root else path.parts))
    if len(area) == 2 and area[1].casefold() in ("result.json", "result.md"):
        return f"{shown} is the result of the check, and only verify.py writes it. Run verify.py run to make a new one."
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

class Unreadable(ValueError):
    pass


def plain(words: list[str]) -> list[str]:
    """The command without what only starts it, such as nohup or then. The program is reduced to its lower-case name."""
    while words:
        words = bare(words)
        if not words or words[0] not in STARTERS:
            break
        words = words[1:]
        while words and words[0].startswith("-"):
            words = words[1:]
    return [words[0].casefold(), *words[1:]] if words else []


def session(words: list[str]) -> list[str] | None:
    """What a new Claude session is told when this command starts one, or None."""
    rest = words
    while rest and (rest[0].casefold() in STARTERS | {"env"} or re.fullmatch(r"\w+=.*", rest[0], re.S)) and rest[0] != "xargs":
        rest = rest[1:]
    if rest and os.path.basename(rest[0]).casefold() not in FETCHERS:       # bare drops npx, but not its options
        rest = bare(rest)
    name = os.path.basename(rest[0]).casefold() if rest else ""
    if name == "xargs":
        rest = rest[1:]
        while rest and rest[0].startswith("-"):
            rest = rest[2 if rest[0] in WITH_VALUE else 1:]
        return None if session(rest) is None else ["<"]      # it is told what xargs reads
    if name in FETCHERS and (not FETCHERS[name] or rest[1:2] and rest[1] in FETCHERS[name]):
        at = next((i for i, w in enumerate(rest) if i and CLAUDE.fullmatch(w)), None)
        rest = rest[at:] if at else []
    elif name in TERMINALS:
        loose = [x for w in rest[1:] for x in w.split()]
        at = next((i for i, w in enumerate(loose) if CLAUDE.fullmatch(w)), None)
        return ["<"] if at is not None and "send-keys" not in loose else None
    if not rest or not CLAUDE.fullmatch(rest[0]) or rest[1:2] and rest[1] in NO_SESSION:
        return None
    return rest[1:]


def unseen(told: list[str]) -> bool:
    """Whether a session could be told more than its command shows."""
    return all(w.startswith("-") for w in told) or any(w == "<" or re.search(r"[$\x60]", w) or re.match(r"--[\w-]*file\b|--input-format\b", w) for w in told)


def read(command: str, cwd: str, known: dict | None = None, depth: int = 0, fed: bool = False) -> list[dict]:
    """Every simple command in a line, with the folder it runs in and the files it redirects to.

    Also those inside sh -c, eval, $( ), backticks, and text given to a shell. A variable set in the line is filled in.
    "fed" says that the command may read what a pipe, a heredoc or a file gives it.
    """
    parts = segments(command)
    if parts is None or depth > 4:
        raise Unreadable("the line cannot be read")
    known = dict(known or {"HOME": str(pathlib.Path.home())})
    def fill(text: str) -> str:
        return re.sub(r"\$(?:\{(\w+)\}|(\w+))", lambda m: known.get(m[1] or m[2], m[0]), text)
    for part in parts:
        # gate.segments keeps echo $(cmd) and echo \x60cmd\x60 as one command, so note where the inner one starts
        part["starts"] = [i + 1 for i, w in enumerate(part["words"]) if w.endswith("$")] + [i for i, w in enumerate(part["words"]) if i and w.startswith("\x60")]
        part["raw"] = [fill(w) for w in part["words"]]
        part["words"] = [w.strip("\x60") for w in part["raw"]]
        part["targets"] = [fill(t) for t in part["targets"]]
        for word in part["words"]:
            if match := re.fullmatch(r"(\w+)=(.*)", word, re.S):
                known[match[1]] = match[2]
            elif word not in ("export", "declare", "local", "readonly"):
                break
    bodies = [body for _, _, body in HEREDOC.findall(command)]
    texts = [w for p in parts for w in p["words"] if re.search(r"\s", w)] + bodies       # what a pipe or a heredoc could feed in
    out, fed = [], fed or bool(bodies) or any("<" in p["words"] for p in parts)
    for part, folder in zip(parts, folders(parts, cwd)):
        fed = fed or part["before"] in ("|", "|&")
        for start in (0, *part["starts"]):
            words = plain(part["words"][start:])
            named = part["words"][len(part["words"]) - len(words)] if words else ""
            out.append({"words": words, "program": named, "folder": folder, "targets": part["targets"], "texts": texts, "bodies": bodies, "raw": part["raw"][start:], "fed": fed})
        words = plain(part["words"])
        inner = [a or b for w in part["words"] if re.search(r"\s", w) for a, b in re.findall(r"\$\(([^()]+)\)|\x60([^\x60]+)\x60", w)]
        if words[:1] == ["eval"]:
            inner.append(" ".join(words[1:]))
        elif words and words[0] in SHELLS:
            inner += [w for w in words[1:] if re.search(r"\s", w)] + bodies
            if all(w.startswith("-") for w in words[1:]):
                inner += texts
        for line in inner:
            out += read(line, folder, known, depth + 1, fed)
    return out


def script_of(part: dict) -> tuple[str, list[str]]:
    """(the script this command runs, what it is told). A script that is only an argument, as in cat plan.py, does not run."""
    words = part["words"]
    if not SCRIPTING.fullmatch(words[0]):
        label = PATTERN.search(part["program"]) and "/" not in part["program"]      # *.py) in a case line, not a program
        return "" if label else part["program"], words[1:]
    rest = words[1:]
    while rest and rest[0].startswith("-"):
        if module := re.fullmatch(r"-[A-Za-z]*m(.*)", rest[0]):
            rest = [module[1], *rest[1:]] if module[1] else rest[1:]
            return (rest[0].rsplit(".", 1)[-1] + ".py", rest[1:]) if rest else ("", [])
        if INLINE.match(rest[0]):
            return "", rest
        rest = rest[2 if rest[0] in ("-W", "-X") else 1:]
    return (rest[0], rest[1:]) if rest else ("", [])


def runs(script: str, name: str, folder: str) -> bool:
    """Whether a script has this name, in any letter case. A pattern counts when it finds such a file in the folder."""
    if PATTERN.search(script) and re.search(r"[A-Za-z]", os.path.basename(script)):
        return any(os.path.basename(f).casefold() == name for f in itertools.islice(glob.iglob(os.path.expanduser(script), root_dir=folder), 1000))
    return os.path.basename(script).casefold() == name


def own(script: str, folder: str) -> bool:
    """A script of this plugin, and not another project's file with the same name."""
    return "CLAUDE_PLUGIN_ROOT" in script or same(pathlib.Path(folder, os.path.expanduser(script)), pathlib.Path(__file__).with_name(os.path.basename(script).casefold()))


def git_command(words: list[str], folder: str) -> tuple[str, str]:
    """(the git command, the folder -C names)"""
    rest = words[1:]
    while rest and rest[0].startswith("-"):
        if rest[0] == "-C" and len(rest) > 1:
            folder = os.path.join(folder, os.path.expanduser(rest[1]))
        rest = rest[2 if rest[0] in ("-C", "-c", "--git-dir", "--work-tree") else 1:]
    return rest[0] if rest else "", folder


def only_reads(words: list[str]) -> bool:
    """Whether this command may name the approvals log or a lock."""
    if words[0] == "git":
        return git_command(words, "")[0] in GIT_READS and not any(w.startswith("--out") for w in words)
    if words[0] == "sort" and any(re.match(r"-[A-Za-z]*o|--o", w) for w in words[1:]):
        return False
    if words[0] == "uniq" and sum(not w.startswith("-") and w != "<" for w in words[1:]) > 1:
        return False                           # the second file is the one it writes
    return words[0] in READERS


def places(word: str, folder: str) -> list[pathlib.Path]:
    """The paths a word may name: the word, what follows its '=', and the files that a pattern fits."""
    out = []
    for text in {word, word.partition("=")[2]}:
        if text and "\n" not in text and len(text) < 1000:
            text = os.path.expanduser(text)
            found = itertools.islice(glob.iglob(text, root_dir=folder), 1000) if PATTERN.search(text) else []
            out += [pathlib.Path(folder, p).resolve() for p in (text, *found)]
    return out


def keeper(path: pathlib.Path) -> str:
    """Why no command writes to this path, or an empty string."""
    if in_approvals(path):
        return f"The approvals log is written only when a person approves. {APPROVE}"
    if path.name.casefold() == "lock.json" and path.parent.parent.name.casefold() == "verification":
        return f"{path.parent.name}/{path.name} is the lock on the tests, so no command writes, moves or restores it. If a test is wrong, ask {TESTER} to change it."
    return ""


def by_name(script: str, name: str, folder: str) -> str:
    """The refusal to approve. When the script may be another project's own, it says that the name is the reason."""
    if own(script, folder):
        return APPROVE
    return f"This was refused because the script is named {name}. {APPROVE} If it is another project's own script, ask the person to run it."


def typed_by_a_person(text: str) -> str:
    """The refusal for a text with a command that only a person may type, or an empty string."""
    found = TYPED.search(text)
    return "" if not found else APPROVE if found[1].casefold() == "approve" else ACCEPT


def refuse_command(command: str, cwd: str, role: str = "") -> str:
    """Why this shell line may not run, or an empty string."""
    try:
        parts = read(command, cwd)
    except Unreadable:
        if re.search(r"(?:^|[\s;&|(/])claude(?:-code)?\s+-", command):
            return SESSION
        return f"This line cannot be read, and it names something agents may not touch. Write it more simply. {APPROVE}" if CODE.search(command) else ""
    spoken = typed_by_a_person(command)
    if not spoken and any(told is not None and (part["fed"] or unseen(told)) for part in parts for told in [session(part["raw"])]):
        return SESSION
    for part in parts:
        words, folder = part["words"], part["folder"]
        writes = [p for t in part["targets"] for p in places(t, folder)]
        if words:
            if spoken and (words[0] != "git" and not only_reads(words) or any(w.startswith("alias.") for w in words)):
                return spoken                  # something other than a reader could type the command for the person
            script, told = script_of(part)
            if runs(script, "approve.py", folder):
                return by_name(script, "approve.py", folder)
            verify = runs(script, "verify.py", folder)
            if (verify or runs(script, "proof_pack.py", folder)) and any(w.startswith("--pr-r") for w in told):
                return "Only CI supplies --pr-reviews, from GitHub itself. Run the script without it: only CI can confirm the approval with a review."
            if verify and role in ("plan-coder", "app-tester") and "lock" in told:
                return f"{role} may not lock the tests: {TESTER} owns them, and the lock is taken before the code is written. Leave the lock as it is, and report what is wrong with it."
            if runs(script, "plan.py", folder):
                while told and told[0].startswith("-"):
                    told = told[1 if "=" in told[0] else 2:]
                if told and told[0] in ("approve", "mark-ready"):
                    return by_name(script, "plan.py", folder)
                if told and re.search(r"[$\x60]", told[0]) and own(script, folder):
                    return f"Write out what plan.py should do instead of '{told[0]}'. {APPROVE}"
            if not script and SCRIPTING.fullmatch(words[0]):
                code = [*words[1:], *part["bodies"]] if told else part["texts"]
                if any(CODE.search(text) for text in code):
                    return f"This code uses the approval script, the approvals log, a pull request review or a lock, and agents may not. {APPROVE}"
            if not only_reads(words) and not verify:
                base = git_command(words, folder)[1] if words[0] == "git" else folder
                writes += [p for w in words[1:] for p in places(w, base)]
            elif verify:                       # it writes the lock, but never the log
                writes += [p for w in words[1:] for p in places(w, folder) if in_approvals(p)]
        for path in writes:
            if why := keeper(path):
                return why
    return ""


# --- after a call -----------------------------------------------------------------------------

def touched(event: dict, cwd: pathlib.Path) -> set[pathlib.Path]:
    """The folders this call could have worked in."""
    given = event.get("tool_input") or {}
    out = {cwd}
    if path := file_of(event):
        out.add((cwd / os.path.expanduser(path)).resolve().parent)
    try:
        parts = read(str(given.get("command") or ""), str(cwd))
    except Unreadable:
        parts = []
    for part in parts:
        folder = git_command(part["words"], part["folder"])[1] if part["words"][:1] == ["git"] else part["folder"]
        out.add(pathlib.Path(folder).resolve())
        out |= {p.parent for w in [*part["words"][1:], *part["targets"]] if "/" in w for p in places(w, folder)}
    return {f for f in out if f.is_dir()}


def changed(event: dict, cwd: pathlib.Path) -> list[str]:
    """What no longer matches a lock, or a lock that is not the committed one."""
    locks: set[pathlib.Path] = set()
    tops: set[pathlib.Path] = set()
    for folder in touched(event, cwd):
        locks |= locks_above(folder)
        tops |= set(itertools.islice((up for up in (folder, *folder.parents) if (up / ".git").exists()), 1))     # none outside a repository
    out = []
    for top in sorted(tops):
        listed = git(str(top), "ls-files", "-coz", "--exclude-standard", "--", LOCKS) or ""
        locks |= {(top / rel).resolve() for rel in listed.split("\0") if rel and (top / rel).exists()}
        rows = (git(str(top), "diff", "--name-status", "--no-renames", "-z", "HEAD", "--", LOCKS) or "").split("\0")
        for state, rel in zip(rows[::2], rows[1::2]):
            if state == "D":
                out.append(f"{rel} is gone")
            elif state != "A":
                out.append(f"{rel} is not the committed lock (if {TESTER} locked the tests again, commit the lock)")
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


def file_of(event: dict) -> str:
    """The file a file tool writes, from the one key that tool uses."""
    key = {"Write": "file_path", "Edit": "file_path", "NotebookEdit": "notebook_path"}.get(str(event.get("tool_name")))
    return str((event.get("tool_input") or {}).get(key) or "") if key else ""


def decide(event: dict) -> dict | None:
    """The answer to one hook event. None lets the call go on."""
    tool, given, name = event.get("tool_name"), event.get("tool_input") or {}, event.get("hook_event_name")
    plugin, _, role = str(event.get("agent_type") or "").partition(":")
    role = role if plugin == "formal-verification" else ""       # another plugin's agent gets no role here
    cwd = pathlib.Path(event.get("cwd") or ".").resolve()
    if name in ("PostToolUse", "PostToolUseFailure"):
        found = changed(event, cwd) if role != TESTER else []
        if not found:
            return None
        why = f"{'; '.join(found)}. Put it back as it was. If a test is wrong, stop and ask {TESTER} to change it."
        out = {"decision": "block", "reason": why}
        if name == "PostToolUseFailure":       # the call already failed, so Claude reads this beside the error
            out["hookSpecificOutput"] = {"hookEventName": name, "additionalContext": why}
        return out
    why = ""
    if tool == "CronCreate":
        why = typed_by_a_person(json.dumps(given))
    elif tool == "Bash":
        why = refuse_command(str(given.get("command") or ""), str(cwd), role)
    elif tool in ("Write", "Edit", "NotebookEdit"):
        if not file_of(event):
            raise ValueError(f"the {tool} call names no file")
        why = refuse_file(file_of(event), role, cwd)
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
