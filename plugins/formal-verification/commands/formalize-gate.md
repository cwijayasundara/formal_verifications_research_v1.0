---
description: Set up or review the commit gate that checks work was verified before Claude commits
argument-hint: [report | setup]
---

Help the person with the commit gate. The request is: $ARGUMENTS (treat an empty request as `report`).

The gate runs from hooks. It watches the check commands Claude runs and, at each `git commit`, asks two things: did a check pass on the files as they are now, and does the message say which one (`Verified-By: <check>`) or why there was none (`Verified-By: none` with `Verification-Skip-Reason: <why>`)?

## report

Run this and explain the result in plain words:

```bash
CLAUDE_PLUGIN_DATA="${CLAUDE_PLUGIN_DATA}" python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gate.py" report --root .
```

Go through each `would-block` line with the person: was it a real gap, or a false alarm? A false alarm usually means the project's check is missing from `checks`. Suggest `enforce` only once the false alarms are gone. To list stamps in history, including commits made outside Claude Code:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gate.py" commits --root . --range "origin/main..HEAD"
```

## setup

1. Find the project's real check commands (`PREFLIGHT.md`, CI workflows, package scripts). Run each once to confirm that it works.
2. Propose `verification/gate.json` and write it only after the person agrees:

```json
{"mode": "observe", "checks": ["bash scripts/verify.sh"], "on_stop": "bash scripts/verify.sh"}
```

- `mode`: `observe`, `enforce` or `off`. Start with `observe`.
- `checks`: command prefixes that count. They replace the built-in list, so leave out narrow or partial checks.
- `on_stop`: a check under ten minutes, run when Claude finishes with unchecked changes. It runs only if the person also turns on "Run the project check when Claude finishes" in the plugin's settings.

3. Say that the file takes effect once it is on the base branch: a change cannot loosen the gate that judges it.

## Rules

- Never edit `verification/gate.json` or the plugin's settings to get a commit through, and never write a `Verified-By` line for a check that did not run.
- The gate is a reminder, not a security boundary. It sees only Claude Code's Bash commands. CI must run the checks as well.

End with **Mode**, **What it caught**, and **Next step**.
