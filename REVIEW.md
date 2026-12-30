# REVIEW.md — Base-Branch Review Rules

> CI must fetch this file from `origin/main` (or the base branch) before invoking a reviewer. PRs cannot modify the rules that judge them. This demo copy lives on the feature branch; the workflow shows the base-branch fetch.

## Severity Tags

- **Important:** Functional bug, security flaw, broken contract, proof escape, or unguarded regression. Blocks merge.
- **Nit:** Style/readability suggestion. Non-blocking; batch or skip if trivial.
- **Pre-existing:** Defect already present on the base branch. Log an issue; do not block the author for it.

## Non-Negotiable Rules

1. Never skip, sleep-pad, or blind-retry a flaky test. Fix the root cause or delete the test with a written rationale.
2. Any change under `reference/src/pricing.rs`, `reference/src/auth.rs`, or `reference/verification/` requires a matching property/proof/model check to stay green.
3. No new `assume`, `admit`, `sorry`, `axiom`, `external_body`, or `unsafe` in verified sources. No new `// TRUSTED:` assumptions without a `// TRUSTED-TEST:` empirical test and human sign-off.
4. Keep verification gates outside the diff's writable scope. Explain any `Verified-By: none` with `Verification-Skip-Reason:`.
5. A documentation claim about a measurement must match `reference/RESULTS.md` or the sourced research synthesis. No fabricated incidents or metrics.

## Diff-Triggered Reliability Checklist

Evaluate only items whose trigger matches the diff (typically 3–10 items). Origin refers to a decision card, a public pattern/source, or a plan deliverable — never an invented production incident.

- **PRI-1** — Trigger: `reference/src/pricing.rs`, `**/pricing*.rs`. Check: Is the `$50` cutoff applied to the discounted total, inclusive (`>=`), with floor rounding? Origin: DC-PRICING-1/2/3.
- **PRI-2** — Trigger: `reference/src/pricing.rs`, `**/pricing*.rs`. Check: Do coupon extremes (0%, 100%) and `MAX_SUBTOTAL_CENTS` avoid overflow and preserve invariants? Origin: DC-PRICING-2/4.
- **PRI-3** — Trigger: `reference/src/pricing_legacy.rs`, `**/legacy*.rs`. Check: Is every legacy/new mismatch within the approved-diff allowlist predicate? Origin: DC-PRICING-3.
- **AUTH-1** — Trigger: `reference/src/auth.rs`, `**/auth*.rs`. Check: Are revoked and expired states terminal, and can refresh/activate resurrect them? Origin: DC-AUTH-2/3.
- **AUTH-2** — Trigger: `reference/src/auth.rs`, `**/auth*.rs`. Check: Is usability biconditional (active AND `now < expires_at`) and are role/id immutable? Origin: DC-AUTH-2/4.
- **AUTH-3** — Trigger: `reference/src/auth.rs`, `reference/verification/tla/**`. Check: Does the TLA+ model still match the Rust transition relation (trace replay)? Origin: DC-AUTH-3.
- **TRUST-1** — Trigger: `reference/src/boundary.rs`, `**/boundary*.rs`. Check: Does every `// TRUSTED:` wrapper still have a passing empirical test and zero proof escapes? Origin: Implementation plan Phase 2 trust gate.
- **TRUST-2** — Trigger: `reference/scripts/trust-gate.mjs`, `reference/verification/verified-sources.json`. Check: Does the trust gate pass and does the verified-source hash match the verified bytes? Origin: Implementation plan Phase 2 trust gate.
- **GATE-1** — Trigger: `reference/scripts/check-verify-stamp.sh`, `.github/workflows/**`. Check: Do stamp-gate tests cover off/observe/enforce and the escape hatch? Origin: Implementation plan Phase 0 commit stamps.
- **TEST-1** — Trigger: `reference/tests/**`, `**/*_test.*`. Check: Are new tests deterministic (seeded) and free of skip/sleep/blind retry? Origin: Implementation plan Phase 0 flaky-test policy.
- **TEST-2** — Trigger: `**/tests/**`, `**/test/**`, `**/test_*.py`, `**/*_test.*`, `**/*.test.*`, `**/*.spec.*`, `**/*legacy*`, `**/*Legacy*`. Check: Does each oracle share no code with its subject, does each mock say what it leaves out, and does each removed test show that no catch was lost? Origin: Empirical and browser evidence design 1.5 test-quality rules.
- **MUT-1** — Trigger: `reference/src/**`, `reference/verification/**`. Check: When behavior changes, are code and spec mutation scores still recorded with survivors visible? Origin: Implementation plan Phase 1/2 mutation gates.
- **SENS-1** — Trigger: `reference/scripts/sensors.*`, `reference/evaluation/sensors-config.json`, `reference/verification/quality.json`, `reference/evaluation/sensor-fixtures/**`. Check: Are sensor runs deterministic, do findings carry self-correction guidance, are suppressions reasoned and visible, and is synthetic coverage-mutation data labeled as synthetic (no fabricated history/coverage metrics)? Origin: Implementation plan Phase 0/1 maintainability-sensor deliverables.
- **DOC-1** — Trigger: `docs/**`, `**/*.md`. Check: Do all links resolve and do all numbers match RESULTS.md or sourced docs? Origin: Implementation plan audit/metrics.
