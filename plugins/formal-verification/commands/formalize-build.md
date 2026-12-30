---
description: Build a feature from a plan you approve, with tests written first and a script that checks the result
argument-hint: <name> <what to build>
arguments: name
---

Build what the person asked for, from an agreed plan to checked code. `$name` is the folder under `verification/`; the request is everything after it in `$ARGUMENTS`. If the first word is part of the request and not a label, choose a short label (letters, digits, `-`, `_`), say which, and use it everywhere below.

You lead the work. You write the plan and the project setup; `plan-test-writer` writes the tests, `plan-coder` writes the code, and `app-tester` uses the result. Run each agent in the foreground and wait for it. If agents cannot be started here, say so and stop: one session that writes both the tests and the code cannot check itself.

Run every command from the project folder. Run one plain command per call, without `&&`, `;`, `|` or an inline script: some sessions refuse those. Read `${CLAUDE_PLUGIN_ROOT}/references/build.md` before you write a plan; it has a complete example and says which check fits which need.

## 1. See where things stand

Take the first row that fits and continue at its step. Tell the person in one line where the build is.

| What you find in `verification/$name/` | Continue at |
| --- | --- |
| no `PLAN.json` | step 2 |
| `PLAN.json` without `"profile": "build"` | stop: this name belongs to a verification. Ask for another name |
| `plan.py validate` shows findings, or a decision is `open` or `reopened` | step 2 |
| the state is not `approved` | step 3 |
| no `checks.json` or no `LOCK.json`, or `plan_sha256` in the lock differs from the one `plan.py validate` prints | step 4 |
| a file that the plan lists does not exist | step 5 |
| no `RESULT.json`, or its verdict is `NOT VERIFIED` | step 6 |
| no `app-test/REPORT.md` | step 7 |
| all of these exist | step 6, then step 8: files may have changed since |

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" validate
```

It prints the plan's `plan_sha256`; the approval code on the brief is its first 8 characters. A new request for a plan that is already built is a change to the plan: go to step 2.

## 2. Write the plan

**Prepare the project.** The plan needs a commit to start from.

- No git repository, or no commits: tell the person you will run `git init` and make a first commit, then do it. Add a `.gitignore` for `.venv/`, `node_modules/` and `__pycache__/`.
- Uncommitted changes to code: ask the person to commit or stash them first, because the build could not tell them from its own.
- Missing test tools: say which tool, why, and the install command, and wait for a yes. Python's `unittest` and Node's `node --test` need no install.
- Settings files that the tests need, such as `package.json`, `pyproject.toml`, `tsconfig.json` or `playwright.config.ts`: write and commit them yourself now, in the project folder. They are locked with the tests, and no agent below may write them.

**Write `verification/$name/PLAN.json`** as in the example:

1. `request`: the person's words, unchanged. `source_commit`: the current commit, from `git rev-parse HEAD`.
2. `requirements`: `R1`, `R2` and so on, each one behaviour a person could check. Give each a risk, its kinds of checks and examples with exact values.
3. `files`: every code file the build will create or change, with each `__init__.py`. Only these files may change. Documents and dependency locks such as `package-lock.json` need no entry. Leave tests and settings out, and give no code file a test-like name or folder.
4. `stateful`: for anything with several users or with time, who acts, what they can do, what must always hold and how far the checks go.
5. `decisions`: one for every question whose answer changes the behaviour. Give each option a worked example with the same input, so the difference shows. Look for limits (is exactly 50 included?), rounding, empty and wrong input, two people at once, retries, and what happens on failure.

**Ask.** Put the open decisions to the person with AskUserQuestion, at most four at a time, with the worked examples in the options. Record each answer in the person's words:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" settle --decision DC-AREA-1 --option a --why "<the person's reason>" --by "<the person's name>" --role "<their role>"
```

Then add the settled example to the requirement it belongs to. An answer that raises a new question gets a new decision. If AskUserQuestion is not available, leave the decisions `open`, print each question with its options and worked examples, and stop. Never answer for the person.

Finish with `plan.py validate`, fix every finding, and rewrite each example it warns about.

## 3. Get the approval

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" brief
```

Show the whole brief as it is printed. If it says "Not ready", fix what it lists and show it again. Then stop and wait: the person approves by typing the command at the end of the brief. A hook records it. You cannot start that command, and a guard refuses other ways.

If the person wants a change, change the plan and show the new brief; its code is new. If the design changes later, for example because another file is needed, do the same: change the plan, show the brief, wait for the approval, then return to step 4.

## 4. Tests first

Start `formal-verification:plan-test-writer` with the plan's name and nothing about how you would write the code. It writes the tests and `checks.json`, locks them and commits them.

Check that `verification/$name/LOCK.json` is committed: `git status --short` shows no change to it. If the agent reports a gap or a contradiction in the plan, take it to the person (step 2).

## 5. Code

Start `formal-verification:plan-coder` with the plan's name. It writes one requirement at a time and runs `verify.py run --quick` after each. If it reports that a test contradicts the plan, or that it needs a file the plan does not list, go to step 6 for the test or step 3 for the file.

## 6. Check everything

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/verify.py" run --root . --name "$name"
```

This runs every check again in clean copies and prints one verdict:

- `VERIFIED` or `PARTLY VERIFIED`: go to step 7.
- `NOT VERIFIED`: send each reason, word for word, to the agent that owns it, then run it again.

| The reason is about | Goes to |
| --- | --- |
| a failed check, a missing file, a file no requirement lists | `plan-coder` |
| small changes the tests did not notice, code no test runs, or missing evidence of a kind | `plan-test-writer`: add tests |
| test data outside the folder of the tests | `plan-test-writer`: move it there |
| a test that contradicts the plan | `plan-test-writer`, with the sentence of the plan it contradicts |
| a changed or missing test | `plan-test-writer`: restore it from git |
| a small change that earlier tests noticed and today's do not | `plan-test-writer`: put the check back. If the plan does not ask for it, the person |
| the plan, its approval or `source_commit` | the person (step 3) |

Only `plan-test-writer` changes a test. It locks again, and its reason stays in the lock and in every later result.

If the result has a part "What a person can accept", show the person that list and the command under it, word for word, and wait. Only the person can type it.

A round is one trip to an agent and one new run. After at most 3 rounds, stop. Show the person the command, its output and your best guess at the cause, and ask how to go on.

## 7. Use the real thing

Start `formal-verification:app-tester` with the plan's name and how to start the app. Tell it nothing about the code, the tests or what you expect it to find. It writes `verification/$name/app-test/REPORT.md`.

For each problem it reports, repeat its steps once yourself. A confirmed problem goes back to step 4 as a new test, then to steps 5 and 6. It counts toward the same 3 rounds. If the plan does not say what should happen, ask the person (step 2).

The report can only find problems. It never makes a verdict better.

## 8. Report

If any file changed since the last full run, run step 6 again first. Then tell the person, in plain words:

- **Verdict:** the first line `verify.py` printed. Say "verified" only if it printed `VERIFIED` on the files as they are now. With `PARTLY VERIFIED`, say what is not certain.
- **What works:** one line for each requirement, with how it was checked.
- **What was not checked:** the limits from the result, what is out of scope, and what `app-tester` could not try. Say "proved" only for a requirement with a proof check.
- **Tests changed after the lock:** how often and why, if at all.
- **Next:** how to start the app, and an offer to commit the code. A pull request with a person's GitHub review, checked in CI, is the real gate: local files can be changed by hand. `references/build.md` has a workflow for it.
