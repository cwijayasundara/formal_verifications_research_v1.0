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

`cargo test` passes **32 tests** across eight integration binaries (24 after Phase 1 pruning + 8 Phase 3 DST/fuzz tests):

| Binary | Tests | Notes |
| --- | --- | --- |
| `auth_tests` | 9 | State machine transitions, boundary, terminal states, role/id immutability |
| `property` | 7 | 6 randomized `proptest` properties × 256 cases = **1,536 generated cases**, plus 1 fixed rejection test |
| `differential` | 1 | 5,000 deterministic samples vs legacy oracle |
| `trace_replay` | 1 | Replays 95 TLA+-generated traces / 332 steps |
| `trusted_boundary` | 3 | Empirical tests for the two `// TRUSTED:` wrappers |
| `unit_baseline` | 3 | Retained end-to-end order tests; 4 superseded example tests pruned |
| `dst` | 3 | Phase 3: seed replay determinism, 200-seed sweep with faults, divergence |
| `fuzz_boundary` | 5 | Phase 3: 10,000-iteration bounded fuzz + known-case/determinism tests |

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
- **v1 with the pruned examples restored** (`evaluation/pruned_examples.rs`, added 2026-12-29): **9/12 detected**. The extra catch is `P1-cutoff-exclusive`, by `shipping_free_at_exactly_5000`. Use this figure when asking what proofs add beyond tests: three defects, not four.
- **Formal layer** (`cargo verus verify` for pricing; `cargo test --test trace_replay` for auth): directly detected **8/12** (all 6 pricing defects via Verus; `A1` and `A6` via trace replay).
- **v2 (v1 + formal): 12/12 detected, 0 missed.**
- **Clean baseline:** `v1_pass=True examples_pass=True verus_pass=True trace_replay_pass=True` (no false positives).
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

### Maintainability sensors (demo; added 2026-12-22)

Commands:
- `python3 reference/scripts/sensors.test.py` → **8/8 passed** (the limit, layer and history rules are now tested in the plugin: `scripts/tests/test_quality.py`, 29 tests)
- `python3 reference/scripts/sensors.py run --json` → exit 0
- `python3 reference/scripts/sensors.py gap --json` → report only, on the measured data below
- `python3 reference/scripts/sensors.py mutation-report` → reads actual cargo-mutants `outcomes.json`
- `python3 reference/scripts/sensors.py run --history <tmp> && sensors.py trends --history <tmp>`

| Sensor check | Result |
| --- | --- |
| Size and complexity limits (23 Python and TypeScript files: ProofLab core and the cart pilot) | **pass**, 0 findings, 0 exceptions; limits 200 file lines / 120 function lines / 6 args / 35 branches (current max: 190 / 110 / 5 / 30) |
| Layer rules `core-no-simulation` and `cart-no-boundary`, and import cycles | **pass**, 0 findings, in both languages |
| Coverage gap (measured 2026-12-29) | **flagged 0/6**, 0 of 144 changes unnoticed (first run: 4/6 and 12); see "Coverage gap" below |
| Coverage gap rules (synthetic fixture, now only for the sensor's own tests) | **flagged 1/3**: `src/mappers.ts` (statement 1.0, branch 0.75, 13/13 survivors) flagged; `src/routes.ts` (1.0, 0/8) and `src/legacy.ts` (0.4, 3/5) not flagged |
| Cargo-mutants report (actual outcomes) | `tested=19 caught=18 missed=0 timeout=0 unviable=1`; `src/auth.rs` only; `src/pricing.rs: 0 mutants generated` (Verus macro blind spot) |
| Sensor history/trends demo (temp history) | two clean runs recorded and read back; no lasting history is kept |

Extending the checks to TypeScript found two limits broken in `ts/src/dst.ts` (206 file lines, a 129-line `runSeed`). The function was split; old and new versions gave identical reports on 3,000 seeds of 150 steps.

How far to trust the TypeScript scanner: on 892 TypeScript files (this repository and installed packages, 10,773 functions), it was compared with a full JavaScript parser. Both flagged the same 278 argument and complexity findings (limits 6 and 15), with none on one side only. In 53 files the function lists differed, nearly all by one-line function types. Another 116 files were skipped because the parser could not read them.

Honest scope: the limits cover 23 small files; `.tsx`, JavaScript and path aliases are not read. No AI review of design or coupling was run, and there is no lasting sensor history. Exceptions and raised limits are visible and should be reviewed.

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

## Phase 3 — Frontier R&D & continuous hardening

All numbers below were produced by running the commands on 2026-12-21.

### Deterministic simulation testing (DST) and seed replay

Commands:
- `bash reference/scripts/dst-replay.sh --seed 42 --steps 100`
- `bash reference/scripts/dst-replay.sh --sweep 0 200 --steps 100`
- Python: `.tools/py-venv/bin/python -m prooflab.dst_replay ...` (same args)
- TypeScript: `node reference/ts/src/dstReplay.ts ...` (same args)

| Check | Result |
| --- | --- |
| Seed replay (`seed=42, steps=100`) | `trace_hash=e4c23079b3050775 final_digest=3972e90693deaa90 write_failures=0 reloads=18 violations=0` in Rust, Python, and TypeScript |
| Seed sweep (`200 seeds × 100 steps`) | `write_failures=705 reloads=2510 violations=0` in Rust, Python, and TypeScript |
| Cross-language parity | `bash reference/scripts/cross-language-dst.sh` → `trace_hash=e4c23079b3050775 final_digest=3972e90693deaa90 (rust=python=ts)` |

The simulator wraps the auth token state machine with an injectable logical clock, SplitMix64 RNG, in-memory disk with injected write failures and crash/reload, and checks usability and terminal-state non-resurrection invariants every step. It is an in-repo demo service, not a distributed system.

### Deterministic boundary fuzzing

| Language | Command | Result |
| --- | --- | --- |
| Rust | `bash reference/scripts/fuzz-boundary.sh --seed 1 --iterations 10000` | `seed=1 iterations=10000 failures=0` |
| Python | `verify-py.sh` property/fuzz test (`FUZZ_ITERATIONS` default 2000) | `seed=1 iterations=2000 failures=0` |
| TypeScript | `verify-ts.sh` fuzz test (`FUZZ_ITERATIONS` default 2000) | `seed=1 iterations=2000 failures=0` |

Targets are the `TRUSTED` boundary parsers (`decode_rule`, `parse_coupon_percent`, `normalize_coupon_code`) in each language; failures shrink the input and report the seed. No `cargo-fuzz`/libFuzzer integration: the installed toolchain has no nightly and `cargo-fuzz` is not installed.

### Python and TypeScript parity harnesses

| Harness | Command | Result |
| --- | --- | --- |
| Python | `bash reference/scripts/verify-py.sh` | **26 tests pass**; Hypothesis 4 properties × 200 derandomized examples = **800 generated cases**; TLA+ trace replay **95 traces / 332 steps / 0 divergences**; DST sweep (200×100) and boundary fuzz (2,000) clean |
| TypeScript | `bash reference/scripts/verify-ts.sh` | `tsc --noEmit` clean; **26 tests pass**; fast-check 4 properties × 200 runs (seed 42) = **800 runs**; TLA+ trace replay **95 traces / 332 steps / 0 divergences**; DST sweep (200×100) and boundary fuzz (2,000) clean |

In-place proofs: Python has no PDD in-place backend; TypeScript's LemmaScript is a tech preview and not installed. Both harnesses are empirical + trusted-boundary + TLA+ trace replay, and mirror the contract formula proved in Rust/Verus.

### TCB surface audit

Commands:
- `node --test reference/scripts/tcb-audit.test.mjs` → **6/6 passed**
- `node reference/scripts/tcb-audit.mjs --write` / `--check` → report current

| Language | Trusted items | Trusted LoC | Source LoC | Ratio |
| --- | --- | --- | --- | --- |
| Rust | 2 | 29 | 708 | 0.04096 |
| Python | 2 | 23 | 491 | 0.046843 |
| TypeScript | 2 | 29 | 598 | 0.048495 |
| **Total** | **6** | **81** | **1,797** | **0.045075** |

Definitions and per-item details live in `reference/verification/tcb-report.json`. One snapshot exists; the quarterly process (`--write` + commit) records the trend.

### Nightly hardening workflow

`.github/workflows/phase3-nightly.yml` runs on a daily schedule with enlarged budgets (`DST_SWEEP=2000`, `DST_STEPS=200`, `FUZZ_ITERATIONS=100000`, Rust DST sweep `0 2000` steps 200 and fuzz 100,000), plus cross-language parity and the TCB report check. The schedule has not been executed in this local environment; the workflow file is the configured nightly path.

## Cross-service scenarios (2026-12-27)

Command: `python3 reference/scripts/eval-scenarios.py`

| Scenario | Local contracts | Simulation (500 seeds) | Exhaustive (763 states) |
| --- | --- | --- | --- |
| `order_payment`, 6 seeded defects | 3/6 | 6/6 | 6/6 |

Clean code passes every layer. This is separate from the 12-defect benchmark and does not change its results. The services and defects are synthetic, and the exhaustive layer is bounded to one order and fixed fault budgets. Details: [`scenarios/order_payment/README.md`](scenarios/order_payment/README.md).

## Planning plane pilot (2026-12-29)

Plans for `pricing` and `auth` live in `reference/verification/plan/<name>/PLAN.json`; `INTENT_ARTIFACT.md`, `DECISIONS.json`, `plans/<name>.md` and `PLAN.html` are generated from them by `plugins/formal-verification/scripts/plan.py`.

- **Decision `DC-PRICING-2`** (what a non-dividing coupon rounds): settled for the shipped behaviour, `floor(subtotal × (100 − percent) / 100)`, so 101 cents at 10% leaves 90 payable. The earlier intent text said the discount is rounded down; it is corrected to match. The evaluator arm's objection is recorded on the decision as a take.
- **Refuted twin:** `refute-spot.py` appends `assert(apply_coupon(101, 10) == 91)` to a scratch copy of the SPOTs and runs `cargo verus verify`. Result: `refuted: 1/1 (verifier rejected apply_coupon(101, 10) == 91)`, exit 0, 25 s wall-clock on the environment above. No production source, contract or existing SPOT changed.
- **Plan-gate fixture matrix** (`plugins/formal-verification/scripts/tests/test_scripts.py`, `PlanGateTests`, 13 tests, all OK): 9 assert NOT PROVEN (plan missing, findings, draft, ready but not approved, edited after approval, decision settled by an agent, unplanned file change, unknown requirement ID, entrypoint not in the proof evidence), 2 assert PARTLY PROVEN (open decision on a requirement, single review family), 1 asserts PROVEN on a clean approved plan (with the Plan section in `VERIFICATION.md`, `REPORT.html` and `RECEIPT.md`), and 1 asserts a take does not revert the plan.
- **Pilot plans:** `python3 reference/scripts/plan-pilot.test.py`, 3 tests, OK: both plans validate, are approved by a person, and the settled examples are numbers the existing SPOTs prove.
- **Suites after the change (run 2026-12-29):** plugin script tests **49 tests**, plugin structure tests **9 tests**, pilot plan tests **3 tests**, `refute-spot.test.py` **5 tests**; `bash reference/scripts/ci-local.sh` → `ci-local: ok` (Verus 14 verified, 0 errors for `prooflab`; TLC 49 distinct states; spec mutation 9/9 killed; refuted twin 1/1); `bash prover/scripts/verify-prover.sh` → 96 tests, `verify-prover: ok`; README §4 docs check → `docs check: ok`. `claude plugin validate --strict --profile directory plugins/formal-verification` → Validation passed.
- **Honest scope:** the approvals and settlements were run by the agent on the author's explicit instruction of 2026-12-29 and are recorded under the author's name and role. No independent review was run (no subagent tool in this environment), so `readiness.reviews` is empty and a verdict on these plans would be PARTLY PROVEN. Evaluator re-run on the corrected intent (2026-12-29, `claude-opus-5-6` and `claude-sonnet-5-6`, three runs each): **84 reviews, 0 errors, $1.35**; defects caught in all six runs **12/12** (P3, rounding, now caught 6/6), **clean pricing approved 6/6** (was blocked 6/6), clean auth approved 5/6 (one design finding: `activate()` takes no `now`). Not deterministic; not in CI (full record: `reference/evaluation/README.md`).

## Python and TypeScript pilot (2026-12-29)

Command: `bash reference/scripts/polyglot-check.sh` (Nagini 1.3.1; LemmaScript 0.6.26 with Dafny 4.11.0; macOS arm64), on `reference/polyglot/`.

- **Proved, all inputs:** `subtotal` (a loop over a list), `apply_coupon`, `shipping_fee` and `amount_due` in Python, for carts of any size, and the same four in TypeScript, for carts of up to 1000 prices of up to 100000000 cents.
- **Worked examples:** 16/16 on the running code and 22/22 from the contract, of which 6 are rejected options that the verifier refuted.
- **Body mutants:** 38 killed, 0 survived, 0 unviable.
- **Parity:** 2,000 random carts plus every shared boundary case give the same answer in both languages.
- **Verdict:** PARTLY PROVEN. Both plan reviewers were Claude models (`claude-opus-5-6`, `claude-sonnet-5-6`), and two different families must approve. Since plugin 1.4.0 the two trusted inputs also need a person's sign-off, which nobody has given. Claude chose the decisions and recorded the approval on the author's instruction of 2026-12-29.
- **What review found and proof did not:** the first version proved three functions and passed every check, but no requirement covered the amount to pay, the coupon percent or Python input. Both reviewers found all three; the plan and code were revised and approved again.
- **Sabotage:** a scratch copy of the first version, with a made-up approver and made-up reviews, reached PROVEN. In that copy a wrong cutoff, a removed postcondition, `//@ skip` and `Assume(False)` were each NOT PROVEN.
- **Suites:** plugin scripts **94 tests**, structure **9**, pilot plans **3**, coverage matrix **3**; `ci-local: ok`.
- **Limits:** one small pure module written for this pilot. The proofs assume whole, safe-range JavaScript numbers and correctly typed Python values, which `boundary.ts` and `boundary.py` check. Code that calls the core directly must meet the contracts itself.
- **Existing pilots:** the `pricing` and `auth` plans stay approved, but under the 1.2.0 gate they also need `approvers.json` and a fresh approval before they could be PROVEN.

## Coverage gap (2026-12-29)

Command: `bash reference/scripts/test-gap.sh` (about 20 s; writes `reference/evaluation/coverage-gap.json`). For each file it runs the nearest tests once for line coverage, then once per small code change: the Python suite for the Python files, and the one matching test file for each TypeScript file. It is not in CI.

| File | Lines run | Changes unnoticed, first run | Changes unnoticed, tests added |
| --- | --- | --- | --- |
| `python/prooflab/pricing.py` | 100% | 0 of 23 | 0 of 23 |
| `python/prooflab/auth.py` | 98% | 4 of 26 | 0 of 26 |
| `python/prooflab/boundary.py` | 100% | 1 of 19 | 0 of 19 |
| `ts/src/pricing.ts` | 100% | 3 of 28 | 0 of 28 |
| `ts/src/auth.ts` | 98% | 4 of 30 | 0 of 30 |
| `ts/src/boundary.ts` | 100% | 0 of 18 | 0 of 18 |
| **Total** | | **12 of 144** | **0 of 144** |

- **What the first run found:** in both languages, no test covered a token whose expiry is exactly the largest allowed number, which error a second revoke gives, or expiring a token that is not due. Python also missed the letter `z` in a coupon code; TypeScript missed a subtotal of 0 and a negative or fractional total.
- **Fixed the same day:** five tests in each language now cover these. The code was already right in every case; only the tests were missing.
- **A stricter second run:** the first run used every test in the suite for each TypeScript change. The second uses only the matching test file, so other tests cannot hide a gap.
- **Limits:** line coverage only, no branch coverage. Changes are to comparisons, arithmetic, and/or, and whole numbers, on lines the tests run.

## Stronger empirical tests (2026-12-30)

The empirical tests changed. **On 12 held-out defects they now catch 11, up from 10. On the 12 known defects they catch 10, up from 8.** The figures above are from earlier runs and stay as they were.

### What changed

- **Boundary cases from the plan.** R1, R2 and R3 in the pricing plan declare the limits of their inputs. `plan.py boundaries` turns the limits into 58 cases, and Rust, Python and TypeScript test every one that their number types can hold. Rust skips 5 negative values.
- **An independent legacy oracle.** The legacy pricing code used to call the code it was meant to check. It now has its own constants and arithmetic in all three languages.
- **Better fuzz input.** The fuzzers only produced digits, `:` and `%`. They now also produce letters, whitespace and some non-ASCII text.
- **New seeds each night.** Pull requests use fixed seeds. The nightly workflow uses new ones and prints the commands to replay them. That workflow has not run yet.
- **Too-large subtotals are refused at the boundary,** as R4 in the plan says. This adds one trusted function in each language (`parse_subtotal_cents`).
- **Test-quality rules.** The review checklist has a new item, `TEST-2`.

### Two defects found and fixed

Both were in `parse_u64`, the Python number parser. Rust was right in both cases. This does not mean that all parsers agree: the coupon parsers still differ on some characters. See "Honest limitations".

- It accepted a number followed by a newline.
- It raised an exception on numbers of more than 4300 digits, instead of refusing them.

### Measured results

The author started these runs on 2026-12-30. Before the first one: `git worktree add ../prooflab-before main`.

```bash
python3 reference/scripts/eval-layers.py --stage v1 --counts-only --defects ~/.prooflab/holdout-defects.json --crate ../prooflab-before/reference
python3 reference/scripts/eval-layers.py --stage v1 --counts-only --defects ~/.prooflab/holdout-defects.json
bash reference/scripts/test-gap.sh
bash reference/scripts/ci-local.sh
```

| Measurement | Command | Result |
| --- | --- | --- |
| Held-out defects, before the changes | first | **10/12** by either (v1 10, no boundary cases on `main`) |
| Held-out defects, after the changes | second | **11/12** by either (v1 11, boundary cases 6) |
| Coverage gap (both `boundary` files changed since the last run) | third | **2 of 167** changes unnoticed, in 1 of 6 files. Both are harmless, see below |
| The 12 known defects, run again | fourth | **10/12** by either (v1 9, boundary cases 6); **12/12** with the formal layer. Earlier: 8/12 and 12/12 |
| Seconds per CI step | fourth | Slowest: seeded defects 146 s, spec mutation 102 s, polyglot proofs 62 s, code mutation 38 s, plugin tests 37 s |

The two unnoticed changes are in the trim loop of `ts/src/boundary.ts` (`<` to `<=` and `>` to `>=`). They matter only when both ends of the text meet, and the trimmed text is the same either way. We compared all strings of up to 6 characters over a small alphabet and found no difference. So no test can notice them. The earlier figure was 0 of 144.

The first `ci-local.sh` run on 2026-12-30 stopped at `plan-pilot.test.py`, because the pricing plan was not approved. After the approval, the full run ended with `ci-local: ok`.

With the pruned examples restored, v1 catches 11/12 held-out defects both before and after. All runs had 12 viable defects, 0 errors and 0 timeouts.

What the results show:

- **The held-out gain is one defect.** That is weak evidence, for the reasons below.
- **The boundary cases did not add a held-out catch.** They catch 6, but v1 alone already reaches 11. The likely cause of the gain is the independent legacy oracle. The counts cannot prove that.
- **On the known defects, both changes helped.** v1 now catches `P1`. Only the boundary cases catch `P4`.
- **The auth tests are the gap that is left.** The empirical tests still miss `A1` and `A6`; trace replay catches both. The boundary cases test only pricing and catch 6 held-out defects, which is all of the pricing half. So the held-out defect that is still missed is an auth defect.

How to read them:

- **The known defects were used to design these changes.** A better score on them proves little. The held-out defects are the fair test: whoever changed the tests has not seen them.
- **Compare "by either" with "by either".** Use that count from both runs. It is v1 or the plan's boundary cases. `main` has no boundary cases, so there it equals v1.
- **At most the pricing half of the held-out set can move.** Nothing in this change touches the auth tests, so a change in the auth half would not come from this work.
- **The held-out set is small.** A difference of one or two defects is weak evidence.
- **The "before" run is not exactly repeatable.** Its Rust property tests use random seeds.

### Counts that changed

| Item | Earlier figure | 2026-12-30 | How we know |
| --- | --- | --- | --- |
| Rust tests | 32 | **40** | `verify.sh` |
| Python tests | 26 | **37** | `verify-py.sh` |
| TypeScript tests | 26 | **36** | `verify-ts.sh` |
| Plugin script tests | 135 | **217** | `unittest discover`; earlier figure from the README on `main` |
| Plugin structure tests | 10 | **11** | `test_plugin.py`; earlier figure from the README on `main` |
| Checklist items | 12 | **13** | `checklist.json` |
| Checklist engine tests | 4/4 | **6/6** | `diff-checklist.test.mjs` |
| Items selected on the demo paths | 9 of 12 | **10 of 13** | the same paths, with `reference/` in front |
| Trusted boundaries in Rust | 2 | **3** | `trust-gate.mjs`, 0 escapes |

Two earlier plugin figures were published. The pilot section above says 94 and 9 (2026-12-29). The table uses the later ones, 135 and 10.

Trusted code, from `node reference/scripts/tcb-audit.mjs --check`:

| Language | Trusted items | Trusted LoC | Source LoC | Ratio |
| --- | --- | --- | --- | --- |
| Rust | 3 | 41 | 782 | 0.05243 |
| Python | 3 | 31 | 542 | 0.057196 |
| TypeScript | 3 | 45 | 666 | 0.067568 |
| **Total** | **9** | **117** | **1,990** | **0.058794** |

Verus still reports 14 verified, 0 errors.

### Open items for the author

- **Done 2026-12-30:** the author approved the pricing plan with its input limits, and signed off the new trusted function, `parse_subtotal_cents`. Claude recorded both on the author's instruction.
- **Done 2026-12-30:** the held-out runs and a full `ci-local.sh` run.

## Local CI aggregation

Command: `bash reference/scripts/ci-local.sh`

Runs stamp tests, `verify.sh`, Python/TypeScript harnesses, DST replay/sweep, boundary fuzz, cross-language parity, checklist/receipt/trust-gate/tcb-audit tests, maintainability sensor tests/run/gap-fixture report/mutation report, trust gate, TCB report check, receipt check, TLC, spec mutation (Verus + TLA+), seeded layered evaluation, code mutation, and Verus verification. Exit 0; full log in git-ignored `reference/RESULTS-ci.log`. The CI workflow at `.github/workflows/verification.yml` mirrors the empirical and formal/trust jobs and pins the tool downloads; `.github/workflows/phase3-nightly.yml` runs the enlarged Phase 3 budgets.

## Honest limitations

- **Demo scope, synthetic evidence.** ProofLab is a small demonstration module, not a production service; the 12 seeded defects and checklist items are synthetic/derived from decision cards and public boundary patterns, not historical production incidents.
- **No independent LLM reviewers/adversaries.** No subagent tool was available, so the PDD Kit two-reviewer / two-adversary agent loop and cross-model-family equivalent-mutant rule were not executed; spec mutation and SPOTs are the automated stand-ins. Equivalent-mutant claims were not made (0 survivors).
- **Trusted boundary remains empirical.** `decode_rule`, `parse_coupon_percent`, and caller-supplied `now` are outside the proofs; they are covered by tests, not proved.
- **Open: the coupon parsers do not agree on whitespace (recorded 2026-12-30).** `parse_coupon_percent` and `normalize_coupon_code` use the built-in trim of each language, and these differ. Before a `5`, Python accepts U+0085 and U+001C, Rust accepts only U+0085, and TypeScript accepts only U+FEFF. `normalize_coupon_code` trims in the same way, so one input can give different codes. This is older than the 2026-12-30 changes and is not fixed. `parse_subtotal_cents` is not affected: it trims the same four characters in all three languages.
- **Finite TLA+ model.** TLC exhaustively checks a bounded model (time/expiry ≤ 4, TTL 1–2, fixed initial state); trace replay checks model-to-code conformance only over bounded action traces up to depth 4. The Rust `is_usable` predicate (A2–A5 defects) was covered by empirical tests, not by the TLA+ transition trace replay.
- **Verus TCB and toolchain.** Trust in Verus, Z3, Rust/rustc, `vstd`, and the pinned toolchain is assumed; the manifest only guards against edits to the verified source after verification.
- **cargo-mutants macro blind spot.** `cargo-mutants` produced no mutants for `src/pricing.rs` because of the `verus!` macro; spec mutation and seeded defects cover that module. The one auth mutant that did not compile was classified unviable.
- **Observe mode only.** The stamp gate ran in tests in all modes; the PR/commit gate is configured in `observe` mode in CI as required by Observe-Before-Enforce. Org-level exit gates in `docs/implementation-plan.md` are not claimed.
- **Maintainability sensors are a narrow demo.** Limits and layer rules cover 23 small Python and TypeScript files; the coverage gap covers six Python and TypeScript files; no LLM inferential modularity/coupling review was run; and no durable real sensor-state history exists yet. Sensor suppressions and threshold raises are visible exceptions and should be treated as review entry points.
- **Phase 3 is a demo, not production hardening.** DST runs against an in-repo token-service simulation built on the auth state machine, and fuzzing is a deterministic seeded in-repo fuzzer for the boundary parsers — no production distributed/storage service, no nightly toolchain/`cargo-fuzz` or hosted 24/7 OSS-Fuzz deployment, and no Rattle/AnTT experiments. The nightly workflow is configured but was not run on a schedule from this local environment. The Python/TypeScript ports in `reference/python` and `reference/ts` have no in-place proofs; their formal artifact is TLA+ trace replay plus mirrored verified-core contracts. In-place proofs exist only for the `reference/polyglot` pilot. TCB tracking has one snapshot, so the trend gate needs future audits.
