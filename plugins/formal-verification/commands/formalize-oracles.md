---
description: Build empirical oracles (verify loop, property, differential, mutation canary) before formal work
argument-hint: <name>
arguments: name
---

Build the empirical layer for `$name` so formal verification starts from a working reality check. You may add test files and verification artifacts; you never weaken existing tests, skip a test, sleep-pad a retry, or edit production code without approval. Read `verification/$name/INTENT_ARTIFACT.md` first; if it is unapproved, stop and say so.

**Precondition:** the plan must be `approved` (`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" validate` prints `state: "approved"`). Requirement IDs, entrypoints and files come from `verification/$name/PLAN.json`; if the plan is not approved, stop and point to `/formal-verification:formalize-intent $name`.

## Test-quality rules

1. Test behaviour a caller or user can see, not internals or exact markup.
2. An oracle must not call the code it checks. A restated formula is allowed, but needs hand-worked examples beside it.
   Example: a legacy pricing oracle called the pricing code it was meant to check. It agreed with that code and hid a real defect. The oracle must compute the price itself.
3. Mock only what you do not control, and say what the mock leaves out.
4. Test only what the plan lists.
5. Remove a test only with proof that nothing is lost.
   For Python and TypeScript, save a report with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/test_gap.py" ... --out` before you remove the test. Then run `test_gap.py --baseline <that report>` with a different `--out`. A `LOST` line means a catch was lost. Exit 2 means the two runs cannot be compared, which proves nothing. For Rust, compare `cargo-mutants` and any seeded-defect run before and after.

## 1 — Verify loop and feature map

Find the repository's real build/test commands from `PREFLIGHT.md`. If a repo-local `verify` skill or script exists, use it. Otherwise write a short, fast verification recipe in `verification/$name/ORACLES.md` with:

- the exact commands that run the app/service or library tests;
- the **feature map** for the chosen surface: inputs, boundary values, expected observable outcomes;
- the **3-round escalation rule**: fix locally up to three times, then stop and escalate with the exact command, output, and hypothesis;
- the **flaky-test rule**: never skip, sleep-pad, or blind-retry; fix the root cause, or delete the test with a written reason and the proof that rule 5 asks for.

## 2 — Property and differential oracles

Run the `empirical-oracle-engineer` agent (foreground and wait) or do it yourself. Add tests in the target repository only where the human has approved test-file edits; keep them in the project's normal test location.

Cover four universal property classes where they fit:

1. **Round-trip:** `decode(encode(x)) == x`.
2. **Invariants:** things that must always hold (balance never negative; fee is zero iff total ≥ threshold).
3. **Idempotency:** applying an operation twice equals once.
4. **Equivalence:** optimized/new implementation matches a naive/reference one. The reference must share no code with the subject.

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

Give the test runner itself after `--` (`pytest`, `python3 -m unittest`, `node --test`, `cargo test` or `playwright test`), not a shell or script around it. A run with no tests, or where every test is skipped, does not count.

If the command fails, the evidence records the failure; do not edit the JSON to improve it. Write `verification/$name/ORACLES.md` summarizing: commands run, property classes, differential allowlist, boundary cases, canary result, and known gaps. Do not claim a property is proved by tests; it is **Tested**.

## 5 — Finish

End with three lines:

- **Empirical baseline:** commands and whether they pass (from the captured evidence).
- **Gaps:** properties or boundaries not yet checked.
- **Next command:** `/formal-verification:formalize-spec $name` with a one-line reason.
