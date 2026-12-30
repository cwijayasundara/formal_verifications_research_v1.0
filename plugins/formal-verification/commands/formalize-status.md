---
description: Where am I? Progress, stale evidence, and the exact next command
argument-hint: <name>
arguments: name
---

Report where the build or verification of `$name` stands in one screen. This command inspects and never modifies source or evidence; for a verification it calls the deterministic status script:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/status.py" --root "<workspace>" --name "$name"
```

If the script prints an error (for example python3 is missing), say so in one line and read the artifact table manually from `verification/$name/`.

## The plan first

**A build** has `"profile": "build"` in `verification/$name/PLAN.json`. Skip the status script, which knows only the verification stages. Use the table in step 1 of `${CLAUDE_PLUGIN_ROOT}/commands/formalize-build.md` to find the step, and only read: do not carry the step out. Report:

- the step the build is at, the plan's state and its open decisions;
- the verdict in `RESULT.json` and its reasons, and that it holds only for the files as they were at that run. `verify.py run --root . --name "$name"` checks them again;
- the problems in `app-test/REPORT.md`, if it exists;
- **Next command:** the approval command at the end of `plan.py --dir "verification/$name" brief` when the plan waits for approval, otherwise `/formal-verification:formalize-build $name`.

**Any other plan:** run `plan.py --dir "verification/$name" validate` and `plan.py --dir "verification/$name" diff --since approved`. Print the state (`draft`, `ready`, `approved`), open decisions, review families, and what changed since the last approval. If the plan is not approved, the next command is `/formal-verification:formalize-intent $name` or `/formal-verification:formalize-decide $name`.

## What to report

1. Follow the script output:
   - the stage table (intent, preflight, assess, intent-artifact, oracles, spec, prove, verify) and which artifacts exist;
   - **Where you are:** the furthest completed stage;
   - **What is stale:** source files newer than proof evidence, or "nothing detected";
   - **Verdict:** if `VERDICT.json` exists, show `PROVEN`, `PARTLY PROVEN`, or `NOT PROVEN` and the reasons from `VERIFICATION.md`;
   - **Next command:** the exact slash command to paste, with a one-line reason.
2. If `verification/$name/REPORT.html` exists, mention that it opens offline and when it was generated.
3. Never claim a module is proven unless `VERDICT.json` says `PROVEN`; a built proof file or a model's message is not a verdict.
4. Never approve or tick a human gate (intent approval, spec changes, new `// TRUSTED:` assumptions, accepted equivalents) on the person's behalf.
