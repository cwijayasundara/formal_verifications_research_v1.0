#!/usr/bin/env python3
"""Record what a person typed: the approval of a plan, or that a change of locked tests is right.

  approve.py hook     read one UserPromptExpansion event on stdin (hooks/hooks.json calls this)

Claude Code sends that event only when a person types /formal-verification:formalize-approve <name> <code>. The code is
the start of the plan's hash, shown on the brief, so a person approves the version they read. The approval goes into
PLAN.json and into a log in the person's home folder, which guard.py keeps agents out of. An agent with a shell can
still forge local files: this keeps honest work honest, and a GitHub review checked in CI is the real gate.

/formal-verification:formalize-accept <name> <code> works the same way for the list that verify.py run prints when tests
changed after they were locked. Its code is the start of a hash over LOCK.json and that list. It goes only into the log.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import plan as core  # noqa: E402
import plan_shape  # noqa: E402
from gate import git  # noqa: E402

COMMAND = "formal-verification:formalize-approve"
ACCEPT = "formal-verification:formalize-accept"
CODE = 8


class Refused(Exception):
    """The approval was not recorded. The message says why and what to do."""


def log_path() -> pathlib.Path:
    return pathlib.Path.home() / ".claude" / "formal-verification" / "approvals.jsonl"


def entries() -> list[dict]:
    try:
        lines = log_path().read_text(errors="replace").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        out += [entry] if isinstance(entry, dict) else []
    return out


def is_typed(plan: dict) -> bool:
    """Whether a person typed the last approval on this computer: same content, name and baseline as one log entry.

    Only the newest entry of each plan counts, so going back to an older version needs a new approval.
    """
    approved = [a for a in plan.get("approvals") or [] if isinstance(a, dict) and a.get("event") == "approved"]
    if not approved or approved[-1].get("via") != "typed":
        return False
    newest = {(str(e.get("root")), str(e.get("name"))): e for e in entries() if "accept_sha256" not in e}
    keys = ("plan_sha256", "by", "source_commit")
    return any(all(k in e and e[k] == approved[-1].get(k) for k in keys) for e in newest.values())


def accept_hash(lock: bytes, look: list[str]) -> str:
    """What an acceptance stands for: this lock, and this list."""
    return hashlib.sha256(json.dumps([hashlib.sha256(lock).hexdigest(), sorted(look)]).encode()).hexdigest()


def accepted(digest: str) -> dict | None:
    """The log entry of the person who accepted this on this computer."""
    return next((e for e in reversed(entries()) if e.get("accept_sha256") == digest), None)


def find_root(cwd: pathlib.Path, name: str) -> pathlib.Path:
    """The nearest folder, from cwd up to the top of the repository, that has this plan; else the only project below that has it."""
    if re.fullmatch(r"[\w-]+", name):
        for folder in (cwd, *cwd.parents):
            if (folder / "verification" / name / "PLAN.json").is_file():
                return folder
            if (folder / ".git").exists():
                listed = git(str(folder), "ls-files", "-coz", "--exclude-standard", "--", f":(glob)**/verification/{name}/PLAN.json") or ""
                found = sorted({(folder / rel).parents[2] for rel in listed.split("\0") if rel and (folder / rel).is_file()})
                if len(found) > 1:
                    raise Refused(f"Several projects here have a plan named '{name}': {', '.join(p.relative_to(folder).as_posix() for p in found)}. "
                                  "Open the folder of the one you mean in Claude Code, and approve there.")
                if found:
                    return found[0]
                break
    raise Refused(f"There is no plan named '{name}' here. Check the name, or write the plan: /formal-verification:formalize-build for something new, "
                  "/formal-verification:formalize-intent for code that exists.")


def person(root: pathlib.Path) -> str:
    by = git(str(root), "config", "user.name")
    if not by:
        raise Refused('Git does not know your name. Run: git config --global user.name "Your Name". Then type the command again.')
    return by


def write_down(entry: dict) -> None:
    log = log_path()
    log.parent.mkdir(parents=True, exist_ok=True)
    cut = log.exists() and log.read_bytes()[-1:] not in (b"", b"\n")      # an entry that was cut off must not swallow this one
    with log.open("a") as handle:
        handle.write("\n" * cut + json.dumps(entry) + "\n")


def accept(event: dict) -> str:
    """Accept the changed tests that the last result lists, and return what to tell Claude."""
    given = str(event.get("command_args") or "").split()
    if len(given) != 2:
        raise Refused(f"Type /{ACCEPT} <name> <code>. The code is the {CODE} characters that verify.py run prints under its list.")
    name, code = given
    root = find_root(pathlib.Path(event.get("cwd") or ".").resolve(), name)
    folder = root / "verification" / name
    try:
        look = (json.loads((folder / "RESULT.json").read_text())["accept"] or {}).get("list")
        lock = (folder / "LOCK.json").read_bytes()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        look = None
    if not isinstance(look, list) or not look or not all(isinstance(x, str) for x in look):
        raise Refused(f"The last result of {name} lists nothing to accept. Ask Claude to run verify.py run, and read what it prints.")
    digest = accept_hash(lock, look)
    if code.lower() != digest[:CODE]:
        raise Refused(f"The code {code} does not match the tests and the list as they are now. Ask Claude to run verify.py run again, read the new list, and use the code under it.")
    if accepted(digest):
        raise Refused(f"This list of {name} is already accepted. Run the check again.")
    by = person(root)
    write_down({"accept_sha256": digest, "list": look, "name": name, "root": str(root), "by": by,
                "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "session_id": event.get("session_id")})
    return f"{by} accepted the changed tests of '{name}', code {digest[:CODE]}: {len(look)} point{'s' * (len(look) != 1)} on the list. It is recorded. Run verify.py run again for a new result."


def record(event: dict) -> str:
    """Approve the plan and return what to tell Claude."""
    given = str(event.get("command_args") or "").split()
    if len(given) != 2:
        raise Refused(f"Type /{COMMAND} <name> <code>. The code is the {CODE} characters shown on the plan's brief.")
    name, code = given
    root = find_root(pathlib.Path(event.get("cwd") or ".").resolve(), name)
    plan_dir = root / "verification" / name
    plan = core.load_plan(plan_dir)
    wrong = plan_shape.problems(plan)          # first: a hash of a badly shaped plan can crash
    if wrong:
        raise Refused("The plan has problems. Ask Claude to fix them, then read the new brief: " + "; ".join(wrong))
    digest = core.plan_hash(plan)
    if code.lower() != digest[:CODE]:
        raise Refused(f"The code {code} does not match the plan as it is now. Open the current brief, read it, and use the code on it.")
    findings = core.validate(plan)
    if findings:
        raise Refused("The plan has problems. Ask Claude to fix them, then read the new brief: " + "; ".join(findings))
    waiting = [str(d.get("id")) for d in plan.get("decisions") or [] if d.get("status") in ("open", "reopened")]
    if waiting:
        raise Refused(f"These decisions still need your answer: {', '.join(waiting)}. Settle them with /formal-verification:formalize-decide {name}, "
                      "then read the new brief.")
    state = core.effective_state(plan)
    if state == "approved" and is_typed(plan):
        raise Refused(f"This version of {name} is already approved. Nothing to do.")
    by, now = person(root), datetime.datetime.now().astimezone()
    for step in ("approve",) if state == "ready" else ("mark-ready", "approve"):
        refusals = core.apply_event(plan, {"event": step, "by": by, "role": "approver", "on": now.date().isoformat()})
        if refusals:
            raise Refused("; ".join(refusals))
        plan["approvals"][-1]["via"] = "typed"
    entry = {"plan_sha256": digest, "name": name, "root": str(root), "by": by, "source_commit": plan["approvals"][-1].get("source_commit"),
             "at": now.isoformat(timespec="seconds"), "session_id": event.get("session_id")}
    write_down(entry)                          # first, so a plan never says "typed" without its log entry
    core.save_plan(plan_dir, plan)
    note = ""
    try:
        core.refresh_views(plan_dir, plan)
    except Exception as exc:                   # the approval itself stands
        note = f" The plan's pages could not be refreshed: {exc}."
    return f"{by} typed the approval of plan '{name}', version {digest[:CODE]}. It is recorded and the plan is approved.{note}"


def hook() -> int:
    try:
        event = json.load(sys.stdin)
        act = {COMMAND: (record, "approved", "approval"), ACCEPT: (accept, "accepted", "acceptance")}.get(event.get("command_name"))
        if act is None or event.get("command_source") != "plugin":
            return 0
    except (ValueError, AttributeError) as exc:
        print(f"formal-verification approve hook: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    try:
        out = {"hookSpecificOutput": {"hookEventName": "UserPromptExpansion", "additionalContext": act[0](event)}}
    except (Refused, core.PlanError) as exc:
        out = {"decision": "block", "reason": f"Not {act[1]}. {exc}"}
    except Exception as exc:                   # anything unexpected is a refusal
        out = {"decision": "block", "reason": f"Not {act[1]}. The {act[2]} could not be recorded: {type(exc).__name__}: {exc}"}
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    if sys.argv[1:] != ["hook"]:
        sys.exit("usage: approve.py hook   (a person approves by typing /" + COMMAND + " <name> <code>, or accepts changed tests with /" + ACCEPT + " <name> <code>)")
    sys.exit(hook())
