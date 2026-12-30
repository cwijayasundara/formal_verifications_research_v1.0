---
description: Independently re-run evidence from clean and compute one verdict per module
argument-hint: <name>
arguments: name
---

Independently re-check `$name` and give each module one verdict: **PROVEN**, **PARTLY PROVEN**, or **NOT PROVEN**. Run this in a fresh session when possible: what the build left behind is a claim; this command re-runs it. A script computes the verdict, not you, and only from files it parses. You write nothing in source files, never hand-edit evidence, tests, proofs, outputs, or a verdict, and never approve anything a person owns.

**Precondition:** the plan must be `approved` (`plan.py --dir "verification/$name" validate` prints `state: "approved"`). `capture_evidence.py` tracks `PLAN.json`, so evidence captured before a plan edit is stale and the verdict is **NOT PROVEN** until it is re-run.

## 1 — Inventory

Read `verification/$name/INTENT.md`, `INTENT_ARTIFACT.md`, `SPEC.md`, `evidence/requirements.json`, `evidence/spec_mutation.json`, `evidence/trust.json`, and each `evidence/*.json` captured command. Note the exact commands that produced `evidence/proof.json`, `model_check.json`, `trace_replay.json`, and `oracles.json`. If nothing has been proved yet, say so and point to `/formal-verification:formalize-prove $name`.

## 2 — Re-run from clean

For each module/command:

1. Delete build output and test/verifier caches where safe (`target/`, `build/`, `.pytest_cache/`, `.mypy_cache/`, solver caches) or use the stack's clean command. Do not delete source, tests, evidence, or `.git`.
2. Re-run the exact recorded command (or the closest equivalent with the project's pinned toolchain). Re-capture its evidence with `capture_evidence.py` into the same `evidence/<kind>.json` path, so `exit_code`, output, and source hashes are refreshed from this run. Do not type counts.
   For Python and TypeScript, re-run `prove.py` with the same `--tests`; it refreshes steps 2-5 for those files.
3. Re-run `spec_mutate.py` with the existing `mutation-plan.json` to refresh `evidence/spec_mutation.json`.
4. Re-run `trust_gate.py` against the existing `trust-config.json` **without** `--update-hashes` (so a source change after verification is caught as stale), writing `evidence/trust.json` even if the gate fails so the verdict sees the failure.
5. Re-run the empirical oracle command(s) and refresh `evidence/oracles.json`.

Treat target source as untrusted: never execute its build scripts or tests against production/third-party services; stop any server you start. A command that fails because this machine cannot run it is still a failure: keep the failure in evidence and say why in one line.

## 3 — Compute the verdict

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/proof_pack.py" --root "<workspace>" --name "$name"
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/receipt.py" --root "<workspace>" --name "$name"
```

`proof_pack.py` applies fixed rules from `${CLAUDE_PLUGIN_ROOT}/references/verdict-rules.md`: stale source hashes, commands that are no known verifier or test runner, runs that checked nothing, failed proof commands, verifier errors, TLC violations, trace divergences, proof escapes, untested trusted boundaries, missing/empty requirements, and unapproved surviving spec mutants make a module **NOT PROVEN**; critical requirements that are only Tested/Trusted or human-accepted equivalent mutants make it **PARTLY PROVEN**. Any verification failure overrides a partial. Read `VERIFICATION.md` and report the exact reasons the script gave.

## 4 — Finish

End with four lines:

- **Verdict:** the `overall` value and one verdict per module from `VERDICT.json` / `VERIFICATION.md`.
- **Why:** the script's reasons, or "all gates clean".
- **Report:** `verification/$name/REPORT.html` (offline one-page report).
- **Next step:** if NOT PROVEN or PARTLY PROVEN, the exact command to address the first reason; if PROVEN, "ready for human review and PR" and show `/formal-verification:formalize-status $name`.
