---
description: Where am I? Progress, stale evidence, and the exact next command
argument-hint: <name>
arguments: name
---

Report where verification of `$name` stands in one screen. This command inspects and never modifies source or evidence; it calls the deterministic status script:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/status.py" --root "<workspace>" --name "$name"
```

If the script prints an error (for example python3 is missing), say so in one line and read the artifact table manually from `verification/$name/`.

## The plan first

Run `plan.py --dir "verification/$name" validate` and `plan.py --dir "verification/$name" diff --since approved`. Print the state (`draft`, `ready`, `approved`), open decisions, review families, and what changed since the last approval. If the plan is not approved, the next command is `/formal-verification:formalize-intent $name` or `/formal-verification:formalize-decide $name`.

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
