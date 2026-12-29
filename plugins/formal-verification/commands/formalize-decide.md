---
description: List open decisions and settle, reopen, take a stance, or see what changed since approval, as a person
argument-hint: <name>
arguments: name
---

This command is for a teammate who is not driving the planning session. It never edits requirements, code, or approvals, and it records only what a person asks for.

## 1 — Show the open decisions

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" validate
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" diff --since approved
```

Print every decision whose status is `open` or `reopened` with its options and worked-example tables, and every take recorded so far. Point the reader to `verification/$name/PLAN.html` for the flow map.

## 2 — Record what the person asks for

Run only the command the person names, with their name and role:

```bash
# settle an open decision with the person's one-sentence reason
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" settle --decision DC-AREA-1 --option a --why "<reason>" --by "<person>" --role "<role>"
# register a stance without settling
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" take --decision DC-AREA-1 --stance supports|objects --note "<note>" --by "<person>" --role "<role>"
# reopen a settled decision (its previous answer stays in history)
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" reopen --decision DC-AREA-1 --by "<person>" --role "<role>"
# accept or reject one trusted input (rejecting needs a note)
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" sign-trust --trust js-number --stance accepts|rejects --note "<note>" --by "<person>" --role "<role>"
```

Several people can each answer in `PLAN.html` and send back their `plan-responses.json`. Apply them one at a time with `plan.py apply --responses <file>`. Takes and comments keep other files valid; a settled decision changes the plan, so the next person reopens the page.

A settle or reopen changes the plan's binding content, so an approved plan reverts to `draft` until a person marks it ready and approves it again. A take or a trust sign-off never does.

## 3 — Finish

End with three lines:

- **State:** draft / ready / approved.
- **Open decisions:** the IDs still open, or "none".
- **Next command:** `/formal-verification:formalize-status $name`.
