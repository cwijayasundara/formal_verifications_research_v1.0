---
description: Write a verify skill for this project and test that agents can rely on it
argument-hint: [area or module]
---

Write or update the project's verify skill at `.claude/skills/verify/SKILL.md`. Focus: $ARGUMENTS (treat an empty request as the whole project).

The skill tells any agent how to check its own work here: what the project does, which command to run, and when to stop and ask. If the file exists, read it and improve it. Do not replace what a person wrote without saying what you changed.

## Steps

1. Find how the project is checked today: `PREFLIGHT.md`, `verification/*/ORACLES.md`, `AGENTS.md` or `CLAUDE.md`, CI workflows and package scripts. Respect any check the project reserves for a person.
2. Run the candidate fast check once. It should finish in under two minutes and need no network, secrets or sleeps. If it is slower, choose the tests nearest the code and list the rest under Full checks.
3. Write the skill in this shape, with real paths and commands only:

~~~markdown
---
name: verify
description: How to check a change to PROJECT. Use before saying a change works, and before committing.
---

# Verify PROJECT

## Feature map
- **Cart totals** (`src/cart.py`): takes prices in cents and a coupon percent; returns the amount due. Edges: empty cart, exactly 5000, 0% and 100%.

## Fast check
```bash
python3 -m unittest discover -s tests
```

## Full checks
What else exists, when to run it, and which ones only a person starts.

## When a check fails
Fix the cause for at most three rounds. Then stop and give the person the command, its output and your best guess.
Never weaken a test, a threshold or a proof to get a pass.

## Flaky tests
Never skip, sleep or retry. Find the cause. Print the seed of any random test.
~~~

4. Test it:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/verify_skill.py" --root .
```

This runs the fast check three times on a copy, then makes small code changes to the files in the feature map. Fix every `problem:` line, for at most three rounds.
5. For each change that `survived`, decide whether a test is missing or the change makes no difference. Add the missing tests, or list them for the person.

For a full measurement of the files, with line coverage:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/test_gap.py" --root . --file src/cart.py --tests "python3 -m unittest discover -s tests"
```

End with **Skill written**, **Test result** and **Gaps left**.
