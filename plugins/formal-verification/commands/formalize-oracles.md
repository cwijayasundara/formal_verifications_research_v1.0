---
description: Build empirical oracles (verify loop, property, differential, mutation canary) before formal work
argument-hint: <name>
arguments: name
---

Build the empirical layer for `$name` so formal verification starts from a working reality check. You may add test files and verification artifacts; you never weaken existing tests, skip a test, sleep-pad a retry, or edit production code without approval. Read `verification/$name/INTENT_ARTIFACT.md` first; if it is unapproved, stop and say so.

**Precondition:** the plan must be `approved` (`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" validate` prints `state: "approved"`). Requirement IDs, entrypoints and files come from `verification/$name/PLAN.json`; if the plan is not approved, stop and point to `/formal-verification:formalize-intent $name`.

## 1 — Verify loop and feature map

Find the repository's real build/test commands from `PREFLIGHT.md`. If a repo-local `verify` skill or script exists, use it. Otherwise write a short, fast verification recipe in `verification/$name/ORACLES.md` with:

- the exact commands that run the app/service or library tests;
- the **feature map** for the chosen surface: inputs, boundary values, expected observable outcomes;
- the **3-round escalation rule**: fix locally up to three times, then stop and escalate with the exact command, output, and hypothesis;
- the **flaky-test rule**: never skip, sleep-pad, or blind-retry; fix the root cause or delete the test with a written reason.

## 2 — Property and differential oracles

Run the `empirical-oracle-engineer` agent (foreground and wait) or do it yourself. Add tests in the target repository only where the human has approved test-file edits; keep them in the project's normal test location.

Cover four universal property classes where they fit:

1. **Round-trip:** `decode(encode(x)) == x`.
2. **Invariants:** things that must always hold (balance never negative; fee is zero iff total ≥ threshold).
3. **Idempotency:** applying an operation twice equals once.
4. **Equivalence:** optimized/new implementation matches a naive/reference one.

Add **differential tests** for migrations or rewrites: compare old and new on deterministic seeds and sampled inputs, normalize irrelevant noise, and encode intended differences in a version-controlled allowlist. Do not hide unexpected mismatches.

Boundary cases are mandatory: include both sides of every threshold (for example 4999, 5000, 5001), 0%, 100%, empty, huge, and malformed input when the intent says behavior must match exactly.

## 3 — Prove the tests can fail (canary)

Make one deliberate one-line break in a test or implementation copy that should turn the relevant tests red, run them in a scratch copy or approved edit, confirm a failure, and restore immediately. Record the command and what failed in `ORACLES.md`. A test suite that has never failed proves nothing.

Optionally run mutation testing for the module (`cargo-mutants`, `StrykerJS`, or the project's tool) and record the command and counts; report survivors honestly.

## 4 — Capture evidence

Run the real test command from the workspace root and record it with the plugin's evidence script (do not type test counts by hand):

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/capture_evidence.py" \
  --root "<workspace>" --kind oracles \
  --out "verification/$name/evidence/oracles.json" \
  --track "<source file>" -- <test command...>
```

If the command fails, the evidence records the failure; do not edit the JSON to improve it. Write `verification/$name/ORACLES.md` summarizing: commands run, property classes, differential allowlist, boundary cases, canary result, and known gaps. Do not claim a property is proved by tests; it is **Tested**.

## 5 — Finish

End with three lines:

- **Empirical baseline:** commands and whether they pass (from the captured evidence).
- **Gaps:** properties or boundaries not yet checked.
- **Next command:** `/formal-verification:formalize-spec $name` with a one-line reason.
