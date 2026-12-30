#!/usr/bin/env python3
"""Commit gate and finish check, driven by Claude Code hooks.

A commit passes when a check was seen to succeed on the files as they stand now and the message says
which one, or when the message says why there was none. The hooks watch commands; they never take the
agent's word. This keeps honest work honest. It is not a security boundary: commits made outside
Claude Code are not seen, so CI must run the checks too ("gate.py commits" lists unstamped commits).

  gate.py hook                     read one hook event on stdin (hooks/hooks.json calls this)
  gate.py report                   what the gate did, or would have done
  gate.py commits --range A..B     list each commit's stamp; --fail exits 1 if one has none

Modes: off, observe (default: report only), enforce. A project sets its own in verification/gate.json,
read from the base branch so a change cannot loosen the gate that judges it:
  {"mode": "enforce", "checks": ["bash scripts/verify.sh"], "on_stop": "bash scripts/verify.sh"}
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import pathlib
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time

MODES = ("off", "observe", "enforce")
CONFIG = "verification/gate.json"
BASES = ("origin/HEAD", "origin/main", "origin/master", "main", "master")
MAX_BLOCKS = 2      # the commit after this many blocks in a row goes through
MAX_ROUNDS = 3      # failed finish checks before a person is asked
STOP_SECONDS = 540  # inside the 600 s hook limit

WORD = r"(?:verify|tests?|check|checks|ci|e2e)"
RUNNERS = rf"{WORD}(?:[:._-][\w:.-]*)?"
CHECKS = [re.compile(p) for p in (
    r"pytest\b", r"python[\d.]* -m (?:pytest|unittest)\b", r"python[\d.]* \S*(?:test_[\w.-]*|[\w-]*[._]test)\.py\b",
    r"python[\d.]* \S*(?:prove|capture_evidence)\.py\b", r"(?:tox|nox|ctest|jest|mocha|vitest|rspec|phpunit)\b",
    rf"(?:npm|pnpm|yarn|bun) run {RUNNERS}(?: |$)", r"(?:npm|pnpm|yarn|bun) (?:test|t)(?: |$)", r"playwright test\b",
    r"node .*--test\b", r"deno test\b", r"cargo (?:\+\S+ )?(?:test|nextest run|verus verify|kani)\b", r"go test\b", r"dotnet test\b",
    r"swift test\b", r"dafny verify\b", r"lake (?:build|test)\b", rf"(?:make|just) (?:.* )?{RUNNERS}(?: |$)",
    r"mvnw? .*\b(?:test|verify)\b", r"gradlew? .*\b(?:test|check)\b",
    rf"(?:(?:ba|z)?sh )?(?:\S*/)?(?:[\w.-]*[._-])?{WORD}(?:[._-][\w.-]*)?\.sh(?: |$)",
)]
# These print, list or skip; they check nothing.
IDLE = {"--help", "-h", "--version", "--collect-only", "--co", "--no-run", "--list", "--listTests", "--dry-run", "--setup-plan",
        "--clearCache", "--showConfig", "-DskipTests", "-Dmaven.test.skip=true"}
WRAPPERS = {"time", "env", "command", "nice", "npx", "bunx", "xvfb-run"}
RUN_WRAPPERS = {"uv": "run", "poetry": "run", "pipenv": "run", "hatch": "run", "pdm": "run", "rye": "run", "bundle": "exec", "pnpm": "exec"}
KEYWORDS = {"if", "then", "else", "elif", "do", "while", "until", "{", "!"}
# What may follow a check without changing the files it checked.
HARMLESS = {"echo", "printf", "true", "cd", "pwd", "date", "set", "export", "}", "ls", "cat", "exit", "mypy", "pyright", "tsc", "sleep"}
CANNOT_FAIL = {"echo", "printf", "true", "cd", "pwd", "date", "set", "export"}  # so a failing line was the check's doing
QUIET_GIT = {"add", "commit", "push", "status", "log", "show"}
NOT_CHECKS = re.compile(r"setup|clean|deploy|install|teardown|watch|check-env")
READERS = {"tail", "head", "tee", "cat"}
TRAILER = r"^[ \t\"']*%s[ \t]*[:=][ \t]*([^\n\"']+)"


# --- reading a shell command -------------------------------------------------------------------

def segments(command: str) -> list[dict] | None:
    """The simple commands in a line, each with the operator before and after it. None if it cannot be read."""
    text = re.sub(r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n.*?\n[ \t]*\2(?=\n|\)|$)", r"\3", command, flags=re.S)
    text = re.sub(r"(?m)^[ \t]*#.*$", "", text.replace("\\\n", " "))
    lexer = shlex.shlex(text, posix=True, punctuation_chars=";&|<>()\n")
    lexer.whitespace, lexer.commenters, lexer.whitespace_split = " \t\r", "", True
    try:
        tokens = list(lexer)
    except ValueError:
        return None
    out: list[dict] = []
    words: list[str] = []
    before, skip, comment, opens, writes = "", False, False, 0, False
    targets: list[str] = []  # the files it writes with > or >>

    def flush(op: str | None) -> None:
        nonlocal words, opens, writes, targets
        if words or targets:
            out.append({"words": words, "before": before, "after": op, "opens": opens, "closes": 0, "writes": writes, "targets": targets})
            words, opens, writes, targets = [], 0, False, []
        elif out and out[-1]["after"] is None:
            out[-1]["after"] = op

    for token in tokens:
        if comment and "\n" not in token:
            continue
        comment = False
        if skip:
            skip = False
            if token != "/dev/null" and not token.isdigit():
                writes = True
                targets.append(token)
            continue
        if not token or set(token) - set(";&|<>()\n"):
            comment = token == "#"
            if not comment:
                words.append(token)
            continue
        if "<" in token or ">" in token:
            skip = ">" in token or "<" in token
            if ">" not in token:  # reading a file changes nothing
                skip, comment = False, False
                words.append("<")
            continue
        if ")" in token:
            flush(None)
            if out:
                out[-1]["closes"] += token.count(")")
        op = token.replace("(", "").replace(")", "").replace("\n", "") or (";" if "\n" in token else "")
        if op:
            op = op if op in ("&&", "||", "|", "|&", "&") else ";"
            flush(op)
            before = op
        opens += token.count("(")
    flush("")
    if out and out[-1]["after"] in (None, ";"):
        out[-1]["after"] = ""
    return out


def bare(words: list[str]) -> list[str]:
    """Drop variable settings and wrappers, and reduce the program to its name."""
    words = list(words)
    while words:
        name = os.path.basename(words[0])
        if re.fullmatch(r"\w+=.*", words[0], re.S) or name in WRAPPERS:
            words = words[1:]
        elif name in RUN_WRAPPERS and words[1:2] == [RUN_WRAPPERS[name]]:
            words = words[2:]
            while words and words[0].startswith("-"):
                words = words[1:]
        elif name in ("timeout", "gtimeout") and len(words) > 2 and re.fullmatch(r"[\d.]+[smh]?", words[1]):
            words = words[2:]
        else:
            return [name] + words[1:]
    return words


def canon(words: list[str]) -> list[str]:
    """'bash ./scripts/verify.sh' and './scripts/verify.sh' are the same check."""
    words = bare(words)
    if words[:1] and words[0] in ("sh", "bash", "zsh") and len(words) > 1 and not words[1].startswith("-"):
        words = [os.path.basename(words[1])] + words[2:]
    return words


def is_check(words: list[str], checks: list[str] | None) -> bool:
    plain = bare(words)
    if IDLE & set(plain) or (plain[:1] == ["make"] and "-n" in plain):
        return False
    if checks:
        have = canon(words)
        return any(have[:len(want)] == want for want in (canon(p[-1]["words"]) for p in map(segments, checks) if p))
    return not NOT_CHECKS.search(" ".join(plain[:3])) and any(p.match(" ".join(plain)) for p in CHECKS)


def name_of(words: list[str]) -> str:
    return " ".join(bare(words))[:120]


def folders(parts: list[dict], cwd: str) -> list[str]:
    """The folder each command runs in. A path the shell would compute is unknown, so it leaves the folder as it was."""
    out, where, outer = [], cwd, []
    for part in parts:
        words = bare(part["words"])
        outer += [where] * part["opens"]
        if words[:1] in (["cd"], ["pushd"]) and len(words) > 1 and not re.search(r"[$\x60]", words[1]) and words[1] != "-":
            where = os.path.normpath(os.path.join(where, os.path.expanduser(words[1])))
        out.append(where)
        for _ in range(min(part["closes"], len(outer))):
            where = outer.pop()  # a cd inside ( ) ends with it
    return out


def harmless(part: dict) -> bool:
    words = bare(part["words"])
    if part["writes"] or not words:
        return False
    return (words[0] in HARMLESS or words[0] == "git" and words[1:2] != [] and words[1] in QUIET_GIT
            or words[:2] == ["ruff", "check"] and "--fix" not in words or words[0] == "eslint" and "--fix" not in words
            or bool(re.match(r"(?:npm|pnpm|yarn|bun) run (?:build|lint|typecheck)$", " ".join(words))))


def shell_options(parts: list[dict]) -> tuple[bool, bool]:
    """(stops at the first failure, fails when any part of a pipe fails)"""
    stops = piped = False
    for part in parts:
        if part["words"][:1] == ["set"]:
            flags = [w for w in part["words"][1:] if w.startswith("-")]
            stops = stops or any("e" in f for f in flags)
            piped = piped or ("pipefail" in part["words"] and any(f.endswith("o") for f in flags))
    return stops, piped


def checks_in(parts: list[dict], checks: list[str] | None) -> list[tuple[int, str]]:
    """Checks that must have passed if the whole line succeeded, on the files the line leaves behind.

    A later pipe, ';', '||' or '&' hides the result, and a later command that may edit files outdates it.
    """
    stops, piped = shell_options(parts)
    found = []
    for i, part in enumerate(parts):
        if part["before"] == "||" or not is_check(part["words"], checks):
            continue
        ok, stopped = True, False
        for j in range(i, len(parts)):
            op, words = parts[j]["after"], bare(parts[j]["words"])
            reads = parts[j]["before"] == "|" and words[:1] and words[0] in READERS
            if j > i and not (reads or harmless(parts[j]) or is_check(parts[j]["words"], checks)):
                ok = False
            quits = j + 1 < len(parts) and parts[j + 1]["words"] in (["exit", "1"], ["false"], ["return", "1"])
            if stopped:  # this is the 'exit 1' of 'check || exit 1'; anything after it ran only if the check passed
                stopped = False
            elif op == "||" and quits:
                stopped = True
            elif not (op in ("&&", "") or (stops and op == ";") or (piped and op == "|")):
                ok = False
        if ok:
            found.append((i, name_of(part["words"])))
    return found


def commits_in(parts: list[dict], cwd: str) -> list[dict]:
    """Every git commit in a line, and the folder it runs in."""
    out = []
    for i, (part, folder) in enumerate(zip(parts, folders(parts, cwd))):
        words = part["words"]
        while words and words[0] in KEYWORDS:
            words = words[1:]
        words = bare(words)
        if words[:1] != ["git"]:
            continue
        j = 1
        while j < len(words) and words[j].startswith("-"):
            if words[j] == "-C" and j + 1 < len(words) and not re.search(r"[$\x60]", words[j + 1]):
                folder = os.path.normpath(os.path.join(folder, words[j + 1]))
            j += 2 if words[j] in ("-C", "-c", "--git-dir", "--work-tree") else 1
        if words[j:j + 1] == ["commit"] and not {"--dry-run", "--help", "-h"} & set(words[j:]):
            out.append({"index": i, "cwd": folder, "args": words[j + 1:]})
    return out


def message_of(command: str, commit: dict) -> tuple[str | None, bool]:
    """(text that holds the commit message, whether all of it is visible). None: it will be written in an editor."""
    args, given, visible, files = commit["args"], False, True, []
    text = command if "<<" in command or not args else ""  # a heredoc body is only in the raw command
    for i, arg in enumerate(args):
        if re.match(r"-[a-zA-Z]*m", arg) and not arg.startswith("--") or re.match(r"--(?:message|trailer)\b", arg):
            given = True
            value = re.sub(r"^(?:-[a-zA-Z]*?m|--message=?|--trailer=?)", "", arg) or (args[i + 1] if i + 1 < len(args) else "")
            text += "\n" + value + "\n"
            inside = re.findall(r"\$\(\s*(?:cat\s+|<\s*)([^\s()<>|;&]+)\s*\)", value)
            files += inside
            if not inside and "<<" not in command and re.fullmatch(r"\s*(?:\$\(.*\)|\$\{?\w+\}?|\x60.*\x60)\s*", value, re.S):
                visible = False
        match = re.match(r"(?:-[a-zA-Z]*F|--file)(?:=?(.+))?$", arg)
        if match:
            given = True
            source = match.group(1) or (args[i + 1] if i + 1 < len(args) else "")
            found = re.findall(r"(?<!<)<\s*([^\s<>|;&]+)", command) if source == "-" else [source]
            files += found
            visible = visible and bool(found or "<<" in command)
    if not args:
        return text, False
    if not given:
        same = "--amend" in args and "--no-edit" in args
        return (git(commit["cwd"], "log", "-1", "--format=%B") if same else None), same
    for name in files:
        try:
            text += "\n" + pathlib.Path(commit["cwd"], os.path.expanduser(os.path.expandvars(name.strip("'\"")))).read_text()
        except (OSError, ValueError):
            visible = False
    return text, visible


def trailer(text: str, key: str) -> str:
    # A quoted -m "..." value starts mid-line in the raw command, so read each option as a new line.
    text = re.sub(r"(?:^|\s)(?:-[a-zA-Z]*m|--message|--trailer)[ =]?(?=[\"'])", "\n", text)
    found = re.findall(TRAILER % key, text, flags=re.I | re.M)
    # A message may carry several stamps, and each is a claim. Only the last reason counts.
    return ", ".join(f.strip() for f in found) if key == "Verified-By" else found[-1].strip() if found else ""


# --- the repository ---------------------------------------------------------------------------

def git(cwd: str, *args: str, env: dict | None = None) -> str | None:
    try:
        run = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=45, env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    return run.stdout.strip() if run.returncode == 0 else None


def fingerprint(root: str) -> str | None:
    """A hash of every file git would track here. Committing does not change it; editing does."""
    index = git(root, "rev-parse", "--path-format=absolute", "--git-path", "index")
    objects = git(root, "rev-parse", "--path-format=absolute", "--git-path", "objects")
    if not index or not objects:
        return None
    with tempfile.TemporaryDirectory() as td:
        if os.path.exists(index):
            shutil.copy2(index, td + "/index")
        os.mkdir(td + "/objects")
        env = {**os.environ, "GIT_INDEX_FILE": td + "/index", "GIT_OBJECT_DIRECTORY": td + "/objects",
               "GIT_ALTERNATE_OBJECT_DIRECTORIES": objects}
        if git(root, "add", "-A", env=env) is None:
            return None
        return git(root, "write-tree", env=env)


def config(root: str) -> dict:
    """The base branch's gate settings, then the user's own choice."""
    chosen = os.environ.get("CLAUDE_PLUGIN_OPTION_COMMIT_GATE", "observe").lower()
    out = {"mode": chosen if chosen in MODES else "observe", "checks": None, "on_stop": None, "source": "plugin option"}
    refs = [r for r in BASES if git(root, "rev-parse", "--verify", "--quiet", r + "^{commit}")]
    for ref in refs or ["HEAD"]:  # HEAD only when the base branch has a name we do not know
        text = git(root, "show", f"{ref}:{CONFIG}")
        if text is None:
            continue
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            out["source"] = f"plugin option ({ref}:{CONFIG} is not a JSON object)"
            return out
        if data.get("mode") in MODES:
            out["mode"] = data["mode"]
        checks = data.get("checks")
        if isinstance(checks, list) and checks and all(isinstance(c, str) for c in checks):
            out["checks"] = checks
        out["on_stop"] = data["on_stop"] if isinstance(data.get("on_stop"), str) else None
        out["source"] = f"{ref}:{CONFIG}"
        return out
    return out


# --- what happened this session (append-only, so parallel hooks cannot lose an entry) ----------

def data_dir() -> pathlib.Path:
    return pathlib.Path(os.environ.get("CLAUDE_PLUGIN_DATA") or pathlib.Path(tempfile.gettempdir()) / "formal-verification-gate")


def append(path: pathlib.Path, entry: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        handle.write(json.dumps({"at": int(time.time()), **entry}) + "\n")


def read(path: pathlib.Path) -> list[dict]:
    out = []
    for line in path.read_text().splitlines() if path.exists() else []:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def session_file(event: dict) -> pathlib.Path:
    return data_dir() / "sessions" / (re.sub(r"[^\w-]", "_", str(event.get("session_id") or "none"))[:80] + ".jsonl")


def streak(entries: list[dict], root: str, kind: str, ends: tuple[str, ...]) -> int:
    count = 0
    for entry in entries:
        if entry.get("root") == root:
            count = count + 1 if entry.get("event") == kind else 0 if entry.get("event") in ends else count
    return count


def verified_by(entries: list[dict], root: str, tree: str | None) -> tuple[list[str], str]:
    """(the checks that passed on these files, why there are none)."""
    runs = [e for e in entries if e.get("root") == root and e.get("event") in ("pass", "fail")]
    if not runs:
        return [], "no check was seen to pass in this session"
    if tree is None:
        return [], "git could not read every file here, so nothing shows that the check covers them"
    here = [e for e in runs if e.get("tree") == tree]
    if not here:
        return [], f"files changed after the last check ({runs[-1]['check']})"
    if here[-1]["event"] == "fail":
        return [], f"the last check failed ({here[-1]['check']})"
    return list(dict.fromkeys(e["check"] for e in here if e["event"] == "pass")), ""


def names_a(stamp: str, seen: list[str]) -> bool:
    """Every check the stamp claims is one that was seen, whatever its flags."""
    def words(text: str) -> set[str]:
        return {w.lower() for w in canon(re.sub(r"\(.*?\)", " ", text).split()) if not w.startswith("-")}
    if stamp in seen:
        return True
    known = [words(s) for s in seen]
    claims = [words(c) for c in re.split(r"[,;]| and ", re.sub(r"\(.*?\)", " ", stamp)) if c.strip()]
    return bool(claims) and all(any(c and (c <= k or k <= c) for k in known) for c in claims)


# --- hook events ------------------------------------------------------------------------------

def judge(command: str, commit: dict, parts: list[dict], conf: dict, entries: list[dict], root: str, cwd: str) -> str:
    """Why this commit should not go through yet, or an empty string."""
    message, visible = message_of(command, commit)
    stamp, reason = (trailer(message, k) for k in ("Verified-By", "Verification-Skip-Reason")) if message else ("", "")
    if reason and stamp.lower() in ("", "none"):
        return ""
    if stamp.lower() == "none":
        return "'Verified-By: none' needs a 'Verification-Skip-Reason: <why>' line"
    at = commit["index"]
    guarded = parts[at]["before"] == "&&" or (shell_options(parts)[0] and parts[at]["before"] == ";")
    where = folders(parts, cwd)
    seen = [c for i, c in checks_in(parts[:at + 1], conf["checks"])
            if i < at and git(where[i], "rev-parse", "--show-toplevel") == root] if guarded else []
    why = ""
    if not seen:
        seen, why = verified_by(entries, root, fingerprint(root))
    if not seen:
        return f"it says 'Verified-By: {stamp}', but {why}" if stamp else why
    if stamp and not names_a(stamp, seen):
        return f"it says 'Verified-By: {stamp}', but the checks seen on these files were: {', '.join(seen)}"
    if message is not None and visible and not stamp:
        return f"the message does not say how it was verified; add --trailer 'Verified-By: {seen[-1]}'"
    return ""


def before_command(event: dict) -> dict | None:
    command, cwd = str((event.get("tool_input") or {}).get("command") or ""), event.get("cwd") or "."
    if "commit" not in command:
        return None
    parts = segments(command)
    if parts is None:  # unreadable, so judge it on the session's record alone
        parts = [{"words": [], "before": "", "after": "", "opens": 0, "closes": 0, "writes": False}]
        found = [{"index": 0, "cwd": cwd, "args": []}] if re.search(r"\bgit\s+(?:-\S+\s+)*commit\b", command) else []
    elif any(bare(p["words"])[:2] in (["git", "init"], ["git", "clone"]) for p in parts):
        found = []  # a repository made on this line has no checks to run yet
    else:
        found = commits_in(parts, cwd)
    path, out = session_file(event), None
    by_root: dict[str, list[dict]] = {}
    for commit in found:
        root = git(commit["cwd"], "rev-parse", "--show-toplevel")
        if root:
            by_root.setdefault(root, []).append(commit)
    for root, group in by_root.items():  # one decision per repository, however many commits the line makes
        conf = config(root)
        if conf["mode"] == "off":
            continue
        entries = read(path)
        why = next(filter(None, (judge(command, c, parts, conf, entries, root, cwd) for c in group)), "")
        if not why:
            result = "allowed"
        elif conf["mode"] == "observe":
            result = "would-block"
            out = {"systemMessage": f"Commit gate (observe): this commit would be blocked: {why}."}
        elif streak(entries, root, "blocked", ("allowed", "escaped")) >= MAX_BLOCKS:
            result = "escaped"
            out = {"systemMessage": f"Commit gate: let through after {MAX_BLOCKS} blocks, still unverified: {why}."}
        else:
            result = "blocked"
            help_ = ("Run the project's check on its own (no pipe, ';' or '||' after it, not in the background)"
                     + (f": {' or '.join(conf['checks'])}" if conf["checks"] else "")
                     + ". Then commit with a 'Verified-By: <check>' line. If no check applies, add 'Verified-By: none' and"
                       " 'Verification-Skip-Reason: <why>'. Never state a check that did not run.")
            out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                          "permissionDecisionReason": f"Commit gate: {why}. {help_}"}}
        append(path, {"event": result, "root": root})
        append(data_dir() / "gate-log.jsonl", {"result": result, "root": root, "why": why, "mode": conf["mode"]})
        if result == "blocked":
            break
    return out


def after_command(event: dict, passed: bool) -> None:
    given, response = event.get("tool_input") or {}, event.get("tool_response")
    response = response if isinstance(response, dict) else {}
    # returnCodeInterpretation: a non-zero exit that was read as "no match" or "files differ", not as a failure.
    if given.get("run_in_background") or event.get("is_interrupt") or any(
            response.get(k) for k in ("backgroundTaskId", "interrupted", "returnCodeInterpretation")):
        return
    parts = segments(str(given.get("command") or "")) or []
    where = folders(parts, event.get("cwd") or ".")
    roots: dict[str, str | None] = {}
    for folder in dict.fromkeys(where):
        roots[folder] = git(folder, "rev-parse", "--show-toplevel")
    done: dict[tuple[str, str], None] = {}
    for root in dict.fromkeys(r for r in roots.values() if r):
        checks = config(root)["checks"]
        if passed:
            names = checks_in(parts, checks)
        else:  # blame the check only when nothing else on the line could have failed
            names = [(i, name_of(p["words"])) for i, p in enumerate(parts) if is_check(p["words"], checks)]
            others = [p for p in parts if not is_check(p["words"], checks) and (bare(p["words"]) or [""])[0] not in CANNOT_FAIL]
            names = [] if others or len(names) != 1 else names
        for i, check in names:
            if roots.get(where[i]) == root:
                done[(root, check)] = None
    trees = {root: fingerprint(root) for root, _ in done}
    for root, check in done:
        append(session_file(event), {"event": "pass" if passed else "fail", "root": root, "check": check, "tree": trees[root]})


def session_start(event: dict) -> None:
    root = git(event.get("cwd") or ".", "rev-parse", "--show-toplevel")
    if root and wants_stop_check():
        append(session_file(event), {"event": "start", "root": root, "tree": fingerprint(root)})
    old = time.time() - 30 * 86400
    for path in (data_dir() / "sessions").glob("*.jsonl"):
        if path.stat().st_mtime < old:
            path.unlink(missing_ok=True)


def wants_stop_check() -> bool:
    return os.environ.get("CLAUDE_PLUGIN_OPTION_CHECK_ON_FINISH", "").lower() in ("true", "1")


def run_check(command: str, root: str) -> tuple[bool, str]:
    proc = subprocess.Popen(["bash", "-c", command], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, text=True, errors="replace", start_new_session=True)
    try:
        output, _ = proc.communicate(timeout=STOP_SECONDS)
        return proc.returncode == 0, output[-3000:]
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        return False, f"stopped after {STOP_SECONDS} s"


def before_finish(event: dict) -> dict | None:
    """Run the project's own check when files changed and nothing has checked them since."""
    root = git(event.get("cwd") or ".", "rev-parse", "--show-toplevel") if wants_stop_check() else None
    if not root:
        return None
    conf = config(root)
    command = conf["on_stop"]
    path = session_file(event)
    entries = read(path)
    tree = fingerprint(root)
    starts = [e.get("tree") for e in entries if e.get("event") == "start" and e.get("root") == root]
    if conf["mode"] == "off" or not command or not starts or (tree is not None and tree == starts[0]):
        return None
    own = {command[:120]} | {name_of(p[-1]["words"]) for p in [segments(command)] if p}
    mine = [e for e in entries if e.get("root") == root]
    passes = [i for i, e in enumerate(mine) if e.get("event") == "pass" and e.get("check") in own]
    if passes and tree is not None and mine[passes[-1]].get("tree") == tree:
        return None
    since = mine[max(passes, default=-1) + 1:]
    if any(e.get("event") == "asked" for e in since):
        return None  # a person has been told; stay quiet until a check passes
    if sum(e.get("event") == "stop-fail" for e in since) >= MAX_ROUNDS:
        append(path, {"event": "asked", "root": root})
        return {"systemMessage": f"'{command}' still fails after {MAX_ROUNDS} rounds. It needs a person."}
    if conf["mode"] == "observe" and any(e.get("event") == "stop-fail" and e.get("tree") == tree for e in since):
        return None  # already reported for these files
    ok, output = run_check(command, root)
    after = fingerprint(root)
    append(path, {"event": "pass" if ok else "fail", "root": root, "check": command[:120], "tree": after})
    if ok:
        return None
    append(path, {"event": "stop-fail", "root": root, "tree": after})
    if conf["mode"] == "observe":
        return {"systemMessage": f"Finish check (observe): '{command}' fails."}
    return {"decision": "block", "reason": f"'{command}' fails on the current files. Fix the cause, not the check. Output:\n{output}"}


def hook() -> int:
    try:
        event = json.load(sys.stdin)
        name = event.get("hook_event_name")
        out = None
        if name == "PreToolUse":
            out = before_command(event)
        elif name in ("PostToolUse", "PostToolUseFailure"):
            after_command(event, name == "PostToolUse")
        elif name == "SessionStart":
            session_start(event)
        elif name == "Stop":
            out = before_finish(event)
        if out:
            print(json.dumps(out))
        return 0
    except Exception as exc:  # a broken gate must not stop work; exit 1 is reported and does not block
        print(f"formal-verification gate skipped: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


# --- commands for people ----------------------------------------------------------------------

def report(root: str) -> int:
    top = git(root, "rev-parse", "--show-toplevel") or root
    conf = config(top)
    rows = [r for r in read(data_dir() / "gate-log.jsonl") if r.get("root") == top]
    if conf["source"].startswith("plugin option") and rows:
        conf["mode"] = rows[-1]["mode"]  # only hooks are told the option, so use what they last saw
    print(f"Mode: {conf['mode']} (from {conf['source']})")
    print(f"Checks: {', '.join(conf['checks']) if conf['checks'] else 'common test commands'}")
    for result, count in collections.Counter(r["result"] for r in rows).most_common():
        print(f"{result}: {count}")
    for row in [r for r in rows if r.get("why")][-10:]:
        print(f"- {time.strftime('%Y-%m-%d %H:%M', time.localtime(row['at']))} {row['result']}: {row['why']}")
    if not rows:
        print("No commits seen in this repository yet.")
    return 0


def commits(root: str, span: str, fail: bool) -> int:
    log = git(root, "log", "--no-merges", "--format=%h%x00%s%x00%B%x01", span, "--")
    if log is None:
        print(f"cannot read commits in {span}", file=sys.stderr)
        return 2
    bad = 0
    for record in filter(None, (r.strip() for r in log.split("\x01"))):
        sha, subject, body = record.split("\0")
        stamp, reason = trailer(body, "Verified-By"), trailer(body, "Verification-Skip-Reason")
        missing = stamp.lower() in ("", "none") and not reason
        bad += missing
        note = f" ({reason})" if reason else " (no reason given)" if missing else ""
        print(f"{sha} {stamp or 'none'}{note} | {subject}")
    print(f"{bad} without a stamp or a reason")
    return 1 if fail and bad else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Commit gate and finish check.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("hook")
    sub.add_parser("report").add_argument("--root", default=".")
    listing = sub.add_parser("commits")
    listing.add_argument("--root", default=".")
    listing.add_argument("--range", required=True, dest="span")
    listing.add_argument("--fail", action="store_true")
    args = parser.parse_args()
    return hook() if args.cmd == "hook" else report(args.root) if args.cmd == "report" else commits(args.root, args.span, args.fail)


if __name__ == "__main__":
    sys.exit(main())
