---
description: Check size, complexity and layer rules for Python and TypeScript, or set the rules for this project
argument-hint: [check | setup | trends]
---

Help the person keep the code easy to change. The request is: $ARGUMENTS (treat an empty request as `check`).

These checks catch what agents tend to do over time: files and functions that keep growing, too many arguments, deep branching, imports across layers and import cycles. They do not show that the code is correct, so they never count as evidence for a proof or a test.

## check

On a branch, look only at what this work added or made worse:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/quality.py" check --root . --since main
```

Use the project's own base branch. Leave out `--since` to see everything. Exit code 1 means a finding; 2 means the check could not run, which is never a pass.

Fix each finding at its cause, for at most three rounds. If the code is right as it is, ask the person before you add an exception with a real reason, on the function's first line or alone on the line above:

```python
def record(a, b, c, d, e, f, g):  # sensor-suppress: max-args -- mirrors the bank's wire format
```

## setup

1. Run `check` without `--since` to see how the code stands.
2. Read how the project is layered (folders, README, architecture notes). Propose `verification/quality.json` and write it only after the person agrees:

```json
{
  "include": ["src/*"],
  "limits": {"max-file-lines": 400, "max-function-lines": 80, "max-args": 6, "max-cyclomatic": 15},
  "layers": [
    {"name": "core-stays-pure", "from": ["src/core/*"], "forbid": ["src/web/*", "requests"], "why": "Core has no I/O. Pass the data in."}
  ]
}
```

- A layer rule needs a `why`: it is what the next agent reads when it breaks the rule.
- Do not raise a limit to hide old findings. `--since` already lets old code stay while new code meets the limit.
- `--since main` compares with the commit where this branch left main. The rules are read from there too, so a change cannot loosen the rules that judge it.

3. Offer to add the `--since` command to the project's check script and CI. CI needs the base branch fetched.

## trends

If the project keeps a history (`check --history FILE`), show what fails often, what never fails and which sizes grow:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/quality.py" trends --history FILE
```

A rule that fails often usually means the instructions are unclear or the rule is wrong. Discuss it with the person.

## Limits to say plainly

TypeScript is read by a small scanner, not the compiler. It does not read `.tsx` or JavaScript, and it does not follow path aliases from `tsconfig.json`.

End with **Findings**, **Fixed** and **Exceptions asked for**.
