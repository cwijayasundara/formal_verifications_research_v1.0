---
name: verify
description: Fast, deterministic verification loop for the ProofLab pricing and auth modules. Use before committing or claiming a change works.
---

# ProofLab Verify Skill

## Purpose

Give an agent fast, trustworthy empirical feedback close to the code it exercises, then hand formal claims to the dedicated Verus/TLA+ checks. Keep this loop under 2 minutes for standard changes.

## Feature Map

1. **Checkout pricing** (`reference/src/pricing.rs`):
   - Inputs: `subtotal_cents` in `0..=MAX_SUBTOTAL_CENTS`, coupon `percent` in `0..=100`.
   - Observable behavior: floor-rounded coupon discount, free shipping iff discounted total `>= 5000`, order total = discounted total + shipping fee.
   - Boundary cases: 4999/5000/5001 before and after coupon; 0%, 10%, 100%; subtotal 101 at 10% → 90.
2. **Legacy migration oracle** (`reference/src/pricing_legacy.rs`):
   - Only allowed difference from the new implementation: free-shipping cutoff is evaluated on the pre-discount subtotal. Any other mismatch fails.
3. **Auth token lifecycle** (`reference/src/auth.rs`):
   - States: `issued → active → revoked | expired`.
   - Observable behavior: usable iff `active` and `now < expires_at`; revoked/expired terminal; role/id/issued_at immutable across refresh.
4. **Trusted boundary** (`reference/src/boundary.rs`):
   - String parsing/normalization outside the verified arithmetic core. Each `// TRUSTED:` wrapper has an empirical test named by `// TRUSTED-TEST:`.
5. **Maintainability sensors** (`reference/scripts/sensors.py`, `reference/python/prooflab/*.py`):
   - Deterministic lint thresholds (file/function size, args, cyclomatic complexity) with self-correction guidance and reasoned `# sensor-suppress: <rule> -- <reason>` suppressions; dependency/layer rules; coverage gap report (measured by `reference/scripts/test-gap.sh`, which runs the full Python and TypeScript test suites many times, so a person starts it); cargo-mutants report; sensor history/trend diagnostics. Scope is Python lint/deps only; no LLM inferential review.

## Commands

Run from the repo root unless noted:

```bash
# Fast empirical loop (fmt, clippy, all tests)
bash reference/scripts/verify.sh

# Formal checks (tools fetched into git-ignored .tools/)
bash reference/scripts/fetch-tools.sh
(cd reference && PATH="../.tools/verus-arm64-macos:$PATH" cargo verus verify)
bash reference/scripts/run-tlc.sh

# Gates and evaluation
node reference/scripts/trust-gate.mjs
python3 reference/scripts/mutate-spec.py --backend all
python3 reference/scripts/sensors.test.py
python3 reference/scripts/sensors.py run
python3 reference/scripts/sensors.py gap
python3 reference/scripts/sensors.py mutation-report
```

## Bounded Retry & Escalation Protocol

- Fix failing checks locally for up to **3 rounds**.
- On persistent failure after round 3, stop and escalate to a human with:
  1. the exact command run,
  2. the full failure output,
  3. your best hypothesis for the cause.
- Do not weaken gates, edit `REVIEW.md` rules, or add proof escapes to get green.

## Flaky-Test Policy

- Never skip a test (`#[ignore]`/`.skip`), add arbitrary `sleep`s, or retry blindly.
- Find and fix the deterministic root cause. If a test is unfixable, delete it and record why in the PR/commit message.
- New randomized tests must use fixed seeds and print them so failures replay.
