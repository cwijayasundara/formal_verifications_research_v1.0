# ProofLab Measured Results

All figures below were produced by running the commands in this document on the repository's `reference/` harness. The white paper cites these numbers. Seeded defects and checklist items are synthetic demo artifacts, not production incident data.

## Environment

| Tool | Version / pin |
| --- | --- |
| OS / arch | macOS 26.7.3, arm64 |
| Rust | `rustc 1.99.1` (default); Verus toolchain `1.100.1-aarch64-apple-darwin` |
| Verus | `release/0.2026.12.13.c2ee748` (`cargo verus`), `vstd = 0.0.0-2026-12-13-1030` |
| TLA+ tools | `tla2tools.jar` v1.8.0 (TLC Version 2026.12.16.022133) |
| Java | OpenJDK 21.0.13 |
| Node | v26.13.0 |
| Python | 3.15.2 |
| cargo-mutants | 27.1.0 |
| `proptest` | 1.12.0 |

Tool binaries live in git-ignored `.tools/`; `reference/scripts/fetch-tools.sh` downloads the pinned Verus and TLA+ archives. `reference/scripts/record-verified-hashes.sh` runs Verus and records the SHA-256 of the exact verified `src/pricing.rs`.

## Phase 0 — Baseline loop and verifier hygiene

| Check | Command | Result |
| --- | --- | --- |
| Commit-stamp gate tests | `bash reference/scripts/check-verify-stamp.test.sh` | **7/7 passed** (off/observe/enforce, missing stamp, `none` without/with reason, two-block escape hatch reset) |
| Fast empirical loop | `bash reference/scripts/verify.sh` | exit 0; `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings`, full `cargo test`; ~1–4s local (untimed in CI logs) |
| PR receipt validator | `node reference/scripts/check-receipt.mjs reference/PR_RECEIPT.md` | **7 requirements valid** |
| Receipt validator tests | `node --test reference/scripts/check-receipt.test.mjs` | 4/4 passed (valid, missing header, invalid status, missing Verified-By) |

## Phase 1 — Higher-leverage oracles and feedback loops

### Test suite (after pruning, Task 9)

`cargo test` passes **24 tests** across six integration binaries:

| Binary | Tests | Notes |
| --- | --- | --- |
| `auth_tests` | 9 | State machine transitions, boundary, terminal states, role/id immutability |
| `property` | 7 | 6 randomized `proptest` properties × 256 cases = **1,536 generated cases**, plus 1 fixed rejection test |
| `differential` | 1 | 5,000 deterministic samples vs legacy oracle |
| `trace_replay` | 1 | Replays 95 TLA+-generated traces / 332 steps |
| `trusted_boundary` | 3 | Empirical tests for the two `// TRUSTED:` wrappers |
| `unit_baseline` | 3 | Retained end-to-end order tests; 4 superseded example tests pruned |

### Property-based tests

Four universal classes covered:

- **Round-trip:** `rule_codec_round_trip` (`decode_rule(encode_rule(rule)) == Some(rule)`).
- **Invariants:** `coupon_never_increases_price_and_floor_formula`, `shipping_biconditional` (`fee == 0` iff total ≥ 5000; fee ∈ {0, 500}).
- **Idempotency:** `coupon_code_normalization_idempotent`.
- **Equivalence:** `order_total_matches_reference` against an independent u128 reference.
- **Extremes:** `coupon_extremes` (0%, 100%).

Run: `cargo test --manifest-path reference/Cargo.toml --test property -- --nocapture`

### Differential testing

Command: `cargo test --manifest-path reference/Cargo.toml --test differential -- --nocapture`

```
differential: seed=0xc0ffee samples=5000 matches=4943 allowlisted=57 mismatches=0
```

The only allowlisted difference is the intended migration change: the legacy oracle applies the shipping cutoff to the pre-discount subtotal.

### Diff-triggered reliability checklist

`reference/evaluation/checklist.json` holds 12 trigger/check/origin items. `node --test reference/scripts/diff-checklist.test.mjs` passes 4/4. On the demo changed paths (`src/pricing.rs`, `src/auth.rs`, `src/boundary.rs`, `scripts/trust-gate.mjs`, `verification/tla/AuthToken.tla`, `tests/unit_baseline.rs`) the engine selects **9 items** out of 12 (`AUTH-1`, `AUTH-2`, `AUTH-3`, `PRI-1`, `PRI-2`, `MUT-1`, `TEST-1`, `TRUST-1`, `TRUST-2`).

### Seeded-defect layered evaluation

Command: `python3 reference/scripts/eval-layers.py --stage all` (see `reference/evaluation/README.md`; output `reference/evaluation/layer-results.json`).

- **12 seeded defects** (6 pricing, 6 auth), each applied as a single exact edit to a scratch copy.
- **v1 empirical suite** (`property`, `differential`, `auth_tests`, `trusted_boundary`): **8/12 detected**.
- **Formal layer** (`cargo verus verify` for pricing; `cargo test --test trace_replay` for auth): directly detected **8/12** (all 6 pricing defects via Verus; `A1` and `A6` via trace replay).
- **v2 (v1 + formal): 12/12 detected, 0 missed.**
- **Clean baseline:** `v1_pass=True verus_pass=True trace_replay_pass=True` (no false positives).
- Defects missed by v1 and caught by formal: `P1-cutoff-exclusive`, `P4-cap-boundary-skips-discount` (Verus), `A1-revoke-issued-rejected`, `A6-refresh-escalates-role` (TLA+ trace replay).

### Code mutation testing

Command: `bash reference/scripts/mutate-code.sh` (installs `cargo-mutants` 27.1.0 if missing).

```
19 mutants tested in ~26s: 18 caught, 1 unviable, 0 missed, 0 timeout
```

- `cargo-mutants` listed 19 mutants for `src/auth.rs` and **0 for `src/pricing.rs`** because the `verus!` macro body is not parsed by the syn-based mutator. Pricing is instead covered by the spec-clause mutation harness and seeded-defect evaluation below.
- Unviable mutant: `src/auth.rs:38:9: replace Token::issue -> Result<Token, AuthError> with Ok(Default::default())` (does not compile; excluded from the viable score).
- Viable score: **18/18 killed** (0 survived).

### Pruning before/after

| State | Total passing tests | `unit_baseline` tests |
| --- | --- | --- |
| Before pruning | **28** | 7 |
| After pruning | **24** | 3 |

Removed example tests strictly superseded by the Verus contracts + SPOTs: `coupon_ten_percent_of_1000_is_900`, `coupon_rounds_down`, `shipping_free_at_exactly_5000`, `shipping_costs_500_below_5000`. Retained: `order_total_*` (2), `max_subtotal_constant_is_bounded`, plus all property, differential, auth, trace-replay, and trusted-boundary tests. Suite green after pruning (`verify.sh` exit 0).

## Phase 2 — Selective PDD-style formal verification

### Verus in-place contracts + SPOTs

Command: `cd reference && PATH="../.tools/verus-arm64-macos:$PATH" cargo verus verify`

```
verification results:: 2408 verified, 0 errors   (vstd)
verification results:: 14 verified, 0 errors     (prooflab)
```

- Verified functions in `src/pricing.rs`: `apply_coupon`, `shipping_fee`, `order_total` (all-input contracts; input domains pinned in `verification/intent/pricing-intent.md`).
- SPOTs in `verification/spots/pricing_spots.rs`: **7 concrete proof functions** covering the 4999/5000 cutoff both sides, coupon-before-cutoff at 5000/10%, 5000/0%, 100% coupon, floor rounding (101 at 10% = 90), and 0% identity.
- Proof escapes in verified sources: **0** (`assume`, `admit`, `sorry`, `axiom`, `external_body`, `unsafe` absent).
- Intent artifacts: `verification/intent/pricing-intent.md` (`DC-PRICING-1..4`) and `verification/intent/auth-intent.md` (`DC-AUTH-1..4`).

### Spec-clause mutation

Command: `python3 reference/scripts/mutate-spec.py --backend all`

```
V1-cutoff-ge-to-gt | verus | killed | proof
V2-factor-100-to-101 | verus | killed | proof
V3-ensures-weakened-le | verus | killed | proof
V4-remove-apply-coupon-requires | verus | killed | proof
V5-shipping-ensures-always-zero | verus | killed | proof
V6-order-total-fee-branches-swapped | verus | killed | proof
T1-refresh-resurrects-revoked | tla | killed | tlc
T2-expire-sets-active | tla | killed | tlc
T3-refresh-changes-role | tla | killed | tlc
spec mutation: 9/9 killed, 0 survived, 0 unviable
```

Selftest: `python3 reference/scripts/mutate-spec.test.py` (5/5) and `python3 reference/scripts/mutate-spec.py --selftest` (6/6).

### TLA+ model check and trace replay

Commands:
- `bash reference/scripts/run-tlc.sh`
- `python3 reference/scripts/tla-traces.py --max-depth 4`
- `cargo test --manifest-path reference/Cargo.toml --test trace_replay -- --nocapture`

Results:

- TLC: **90 states generated, 49 distinct states, 0 states left on queue**, complete state-graph depth **9**, no invariant violation; TLC's optimistic fingerprint-collision probability estimate **1.1E-16**.
- Invariants checked: `TypeOK`, `TerminalNeverUsable`, `IssuedNeverUsable`, `NoResurrection`, `RoleNeverChanges`.
- Trace replay: **95 traces, 332 steps, 0 divergences** (all action paths up to depth 4 from the TLC state graph).
- Note: `tla-traces.py` sorts traces deterministically so regenerating from a new TLC run produces byte-identical `traces.json` / `traces.rs` (verified by two consecutive runs with identical SHA-256).

### Trust gate + receipt

Commands:
- `node --test reference/scripts/trust-gate.test.mjs`
- `node reference/scripts/trust-gate.mjs`
- `node reference/scripts/check-receipt.mjs reference/PR_RECEIPT.md`

Results:

- Trust-gate tests: **6/6 passed** (clean fixture; seeded `admit()` escape in a manifest source; seeded escape in a non-manifest `verification/` source; missing TRUSTED justification or TRUSTED-TEST; stale manifest hash; `assume()` in comment ignored).
- Actual gate: **`trust gate: 1 verified sources, 2 trusted boundaries, 0 escapes`**.
- Trusted wrappers (`// TRUSTED:`): `decode_rule`, `parse_coupon_percent` in `src/boundary.rs`, each mapped to a passing empirical test in `tests/trusted_boundary.rs`.
- Receipt: `receipt valid: 7 requirements`; statuses Proven/Tested/Trusted/Not applicable; Spec Mutation Score 9/9 killed; Proof Escapes 0; New trusted assumptions 2.

## Local CI aggregation

Command: `bash reference/scripts/ci-local.sh`

Runs stamp tests, `verify.sh`, checklist/receipt/trust-gate tests, trust gate, receipt check, TLC, spec mutation (Verus + TLA+), seeded layered evaluation, code mutation, and Verus verification. Exit 0; full log in git-ignored `reference/RESULTS-ci.log`. The CI workflow at `.github/workflows/verification.yml` mirrors the empirical and formal/trust jobs and pins the tool downloads.

## Honest limitations

- **Demo scope, synthetic evidence.** ProofLab is a small demonstration module, not a production service; the 12 seeded defects and checklist items are synthetic/derived from decision cards and public boundary patterns, not historical production incidents.
- **No independent LLM reviewers/adversaries.** No subagent tool was available, so the PDD Kit two-reviewer / two-adversary agent loop and cross-model-family equivalent-mutant rule were not executed; spec mutation and SPOTs are the automated stand-ins. Equivalent-mutant claims were not made (0 survivors).
- **Trusted boundary remains empirical.** `decode_rule`, `parse_coupon_percent`, and caller-supplied `now` are outside the proofs; they are covered by tests, not proved.
- **Finite TLA+ model.** TLC exhaustively checks a bounded model (time/expiry ≤ 4, TTL 1–2, fixed initial state); trace replay checks model-to-code conformance only over bounded action traces up to depth 4. The Rust `is_usable` predicate (A2–A5 defects) was covered by empirical tests, not by the TLA+ transition trace replay.
- **Verus TCB and toolchain.** Trust in Verus, Z3, Rust/rustc, `vstd`, and the pinned toolchain is assumed; the manifest only guards against edits to the verified source after verification.
- **cargo-mutants macro blind spot.** `cargo-mutants` produced no mutants for `src/pricing.rs` because of the `verus!` macro; spec mutation and seeded defects cover that module. The one auth mutant that did not compile was classified unviable.
- **Observe mode only.** The stamp gate ran in tests in all modes; the PR/commit gate is configured in `observe` mode in CI as required by Observe-Before-Enforce. Org-level exit gates in `docs/implementation-plan.md` are not claimed.
- **Phase 3 is not built.** DST/chaos, continuous fuzzing, 24/7 OSS-Fuzz, and Rattle/AnTT experiments are discussed in the white paper from the sourced research only.
