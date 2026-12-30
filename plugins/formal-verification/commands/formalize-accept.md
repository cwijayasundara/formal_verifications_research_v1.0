---
description: Accept that locked tests changed, after you read the list in the result. Only a person can start this command
argument-hint: <name> <code>
arguments: name code
disable-model-invocation: true
---

A person typed that the changed tests of plan `$name` are right, for the list with the code `$code`. A hook recorded it before you saw this message; you record nothing.

Check first that a hook message says it is recorded. If there is none, the plugin's hooks did not run: say that nothing was accepted, ask the person to check `/hooks`, and stop. Never record it another way.

When it is recorded, run the check again and tell the person the new verdict:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/verify.py" run --root . --name "$name"
```

The result shows each accepted point with the person's name and the date. If it prints a new list with a new code, the tests or the list changed since: show that list. The person decides again.
