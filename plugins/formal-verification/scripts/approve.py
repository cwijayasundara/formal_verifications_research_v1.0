#!/usr/bin/env python3
"""Record an approval that a person typed.

  approve.py hook     read one UserPromptExpansion event on stdin (hooks/hooks.json calls this)

Claude Code sends that event only when a person types /formal-verification:formalize-approve <name> <code>. The code is
the start of the plan's hash, shown on the brief, so a person approves the version they read. The approval goes into
PLAN.json and into a log in the person's home folder, which guard.py keeps agents out of. An agent with a shell can
still forge local files: this keeps honest work honest, and a GitHub review checked in CI is the real gate.
"""
from __future__ import annotations

import datetime
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import plan as core  # noqa: E402
import plan_shape  # noqa: E402
from gate import git  # noqa: E402

COMMAND = "formal-verification:formalize-approve"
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
    newest = {(str(e.get("root")), str(e.get("name"))): e for e in entries()}
    keys = ("plan_sha256", "by", "source_commit")
    return any(all(k in e and e[k] == approved[-1].get(k) for k in keys) for e in newest.values())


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
    by = git(str(root), "config", "user.name")
    if not by:
        raise Refused('Git does not know your name. Run: git config --global user.name "Your Name". Then approve again.')
    now = datetime.datetime.now().astimezone()
    for step in ("approve",) if state == "ready" else ("mark-ready", "approve"):
        refusals = core.apply_event(plan, {"event": step, "by": by, "role": "approver", "on": now.date().isoformat()})
        if refusals:
            raise Refused("; ".join(refusals))
        plan["approvals"][-1]["via"] = "typed"
    entry = {"plan_sha256": digest, "name": name, "root": str(root), "by": by, "source_commit": plan["approvals"][-1].get("source_commit"),
             "at": now.isoformat(timespec="seconds"), "session_id": event.get("session_id")}
    log = log_path()
    log.parent.mkdir(parents=True, exist_ok=True)
    cut = log.exists() and log.read_bytes()[-1:] not in (b"", b"\n")      # an entry that was cut off must not swallow this one
    with log.open("a") as handle:              # first, so a plan never says "typed" without its log entry
        handle.write("\n" * cut + json.dumps(entry) + "\n")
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
        if event.get("command_name") != COMMAND or event.get("command_source") != "plugin":
            return 0
    except (ValueError, AttributeError) as exc:
        print(f"formal-verification approve hook: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    try:
        out = {"hookSpecificOutput": {"hookEventName": "UserPromptExpansion", "additionalContext": record(event)}}
    except (Refused, core.PlanError) as exc:
        out = {"decision": "block", "reason": f"Not approved. {exc}"}
    except Exception as exc:                   # anything unexpected is a refusal, never an approval
        out = {"decision": "block", "reason": f"Not approved. The approval could not be recorded: {type(exc).__name__}: {exc}"}
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    if sys.argv[1:] != ["hook"]:
        sys.exit("usage: approve.py hook   (a person approves by typing /" + COMMAND + " <name> <code>)")
    sys.exit(hook())
