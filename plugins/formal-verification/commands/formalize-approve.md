---
description: Approve the plan you just read. Only a person can start this command
argument-hint: <name> <code>
arguments: name code
disable-model-invocation: true
---

A person typed the approval of the plan `$name`, version `$code`. A hook recorded it before you saw this message; you record nothing.

Check first that a hook message says the approval is recorded. If there is none, the plugin's hooks did not run: say that nothing was approved, ask the person to check `/hooks`, and stop. Never record the approval another way.

When it is recorded, tell the person in two lines:

- **Approved:** plan `$name`, version `$code`, and by whom. Any later change to the plan's content needs a new approval.
- **Next command:** `/formal-verification:formalize-review $name`, or `/formal-verification:formalize-build $name` when `verification/$name/PLAN.json` has `"profile": "build"`.

For a build, the approval is the go-ahead: read `${CLAUDE_PLUGIN_ROOT}/commands/formalize-build.md` and carry on from there with the name `$name`, without waiting for the person to type it.
