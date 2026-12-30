# ProofLab — Reference Implementation of `docs/implementation-plan.md`

ProofLab is a small, runnable Rust + Verus + TLA+ reference project with Python and TypeScript parity harnesses that realizes the Phase 0–3 deliverables of the Verifying Agent-Generated Code implementation plan on two demo modules:

- **Pricing** (`src/pricing.rs`): coupon, floor rounding, `$50` free-shipping cutoff, order total — in-place Verus contracts + SPOTs; mirrored in `python/prooflab/pricing.py` and `ts/src/pricing.ts` with property/differential tests.
- **Auth** (`src/auth.rs`): token issue/activate/refresh/revoke/expire state machine — TLA+/TLC model + trace replay against Rust, Python (`python/prooflab/auth.py`), and TypeScript (`ts/src/auth.ts`).
- **Phase 3 hardening:** seeded DST simulators, deterministic boundary fuzzers, a multi-language TCB audit, and a nightly workflow across all three languages.

All measurements are in [`RESULTS.md`](./RESULTS.md). The white paper is [`../docs/formal-verification-whitepaper.md`](../docs/formal-verification-whitepaper.md). The R&D watchlist is [`../docs/phase3-rd-watchlist.md`](../docs/phase3-rd-watchlist.md).

## Quickstart

```bash
# From the repo root
bash reference/scripts/fetch-tools.sh          # pinned Verus + tla2tools.jar into .tools/
bash reference/scripts/verify.sh               # fmt, clippy -D warnings, cargo test
bash reference/scripts/record-verified-hashes.sh  # Verus verify + verified-source hash
bash reference/scripts/run-tlc.sh              # TLC model check + state graph
python3 reference/scripts/tla-traces.py --max-depth 4
node reference/scripts/trust-gate.mjs
node reference/scripts/check-receipt.mjs reference/PR_RECEIPT.md
bash reference/scripts/dst-replay.sh --seed 42 --steps 100        # Rust DST replay
bash reference/scripts/fuzz-boundary.sh --seed 1 --iterations 10000
bash reference/scripts/verify-py.sh                                # Python parity harness (venv in .tools/py-venv)
bash reference/scripts/verify-ts.sh                                # TypeScript parity harness (npm ci first run)
node reference/scripts/tcb-audit.mjs --check                       # multi-language TCB report check
bash reference/scripts/cross-language-dst.sh                       # identical DST hashes across Rust/Python/TS
python3 reference/scripts/sensors.test.py                         # maintainability sensor tests (8 tests)
python3 reference/scripts/sensors.py run --json                    # size, complexity, layer and cycle limits (clean baseline)
python3 reference/scripts/sensors.py gap --json                    # measured coverage gap (data from scripts/test-gap.sh)
python3 reference/scripts/sensors.py mutation-report               # query cargo-mutants outcomes
bash reference/scripts/ci-local.sh                                 # full local CI mirror
```

Requirements: Rust (`cargo`, `rustup`), Node 26+ (with npm), Python 3.15+, OpenJDK 21 (`JAVA_HOME` or Homebrew `openjdk@21`), Verus toolchain `1.100.1-aarch64-apple-darwin` (installed automatically by `fetch-tools.sh` instructions if missing). `cargo-mutants` is installed via Homebrew on first use by `mutate-code.sh`. The Python harness installs `hypothesis==6.177.1` into `.tools/py-venv`; the TypeScript harness installs pinned `fast-check`, `typescript`, and `@types/node` into `reference/ts/node_modules` via `npm ci`.

## Implementation-plan deliverable map

| Plan deliverable | ProofLab artifact |
| --- | --- |
| Phase 0: repo-local `verify` skill | `.pi/skills/verify/SKILL.md`, `scripts/verify.sh` |
| Phase 0: base-branch `REVIEW.md` | `REVIEW.md` (repo root) |
| Phase 0: bounded retry/escalation | `.pi/skills/verify/SKILL.md` (3 rounds) |
| Phase 0: commit stamp + `off`/`observe`/`enforce` + escape hatch | `scripts/check-verify-stamp.sh`, `scripts/check-verify-stamp.test.sh`, `.github/workflows/verification.yml` |
| Phase 0: flaky-test policy | `REVIEW.md`, `.pi/skills/verify/SKILL.md` |
| Phase 1: property-based tests | `tests/property.rs` (`proptest`, four property classes) |
| Phase 1: differential harness + allowlist | `src/pricing_legacy.rs`, `tests/differential.rs` |
| Boundary cases from the plan's input limits (2026-12-30) | `verification/plan/pricing/boundaries.json`, `tests/boundaries.rs`, `python/tests/test_boundaries.py`, `ts/test/boundaries.test.ts` |
| Phase 1: mutation testing | `scripts/mutate-code.sh` (cargo-mutants) + `scripts/mutate-spec.py` (spec clauses) |
| Phase 1: diff-triggered checklist | `evaluation/checklist.json`, `scripts/diff-checklist.mjs` + tests |
| Phase 1: seeded-defect evaluation harness | `evaluation/defects.json`, `evaluation/README.md`, `scripts/eval-layers.py` + tests, `evaluation/layer-results.json` |
| Phase 1: rule promotion/pruning evidence | `REVIEW.md`, `RESULTS.md` (pruning 28 → 24 tests) |
| Phase 0/1: maintainability sensors (lint thresholds + guidance, dependency rules, coverage-mutation gap, mutation report, sensor history/trends) | `scripts/sensors.py` + `scripts/sensors.test.py`, `evaluation/sensors-config.json`, `evaluation/coverage-gap.json` (measured by `scripts/test-gap.sh`), `evaluation/sensor-fixtures/coverage-mutation-gap.json` (synthetic, for the sensor's own tests); `REVIEW.md` SENS-1 (Python lint/deps only; no LLM inferential review) |
| Phase 2: intent artifacts + decision cards | `verification/intent/pricing-intent.md`, `verification/intent/auth-intent.md` |
| Phase 2: SPOTs | `verification/spots/pricing_spots.rs`; the rejected rounding reading as a refuted twin: `scripts/refute-spot.py` + tests |
| Planning plane: approved plans and generated views | `verification/plan/pricing/PLAN.json`, `PLAN.html`, `INTENT_ARTIFACT.md`, `plans/pricing.md`; same for `auth` |
| Phase 2: Verus in-place proofs | `src/pricing.rs` (same source compiled by `cargo` and verified by `cargo verus verify`) |
| Phase 2: TLA+ / model check + trace replay | `verification/tla/AuthToken.tla`, `.cfg`, `scripts/run-tlc.sh`, `scripts/tla-traces.py`, `tests/trace_replay.rs` |
| Phase 2: spec mutation checks | `scripts/mutate-spec.py` + `scripts/mutate-spec.test.py` |
| Phase 2: `// TRUSTED:` + trust gate | `src/boundary.rs`, `scripts/trust-gate.mjs` + tests, `verification/verified-sources.json`, `scripts/record-verified-hashes.sh` |
| Phase 2: PR-as-receipt | `PR_RECEIPT.md`, `scripts/check-receipt.mjs` + tests |
| Phase 2: CI pipeline | `.github/workflows/verification.yml`, `scripts/ci-local.sh` |
| Phase 3: DST + seed replay | `src/dst.rs`, `src/rng.rs`, `tests/dst.rs`, `scripts/dst-replay.sh`, `src/bin/dst-replay.rs`; Python `prooflab/dst.py`, TypeScript `src/dst.ts` |
| Phase 3: continuous/deterministic fuzzing | `src/fuzz.rs`, `tests/fuzz_boundary.rs`, `scripts/fuzz-boundary.sh`; Python `prooflab/fuzz.py`, TypeScript `src/fuzz.ts` |
| Phase 3: incremental TCB tracking | `scripts/tcb-audit.mjs` + tests, `verification/tcb-report.json`, `scripts/cross-language-dst.sh` |
| Phase 3: nightly hardening + R&D watchlist | `.github/workflows/phase3-nightly.yml`, `../docs/phase3-rd-watchlist.md` (demo scope; no production Tier 3 service or hosted 24/7 fuzzing) |

## Scope and honesty

ProofLab is a demonstration harness, not a production service. The seeded defects and checklist items are synthetic/derived from decision cards and public boundary patterns, not historical production incidents. The maintainability-sensor lint/dependency checks cover Python `python/prooflab/*.py` only; the coverage-mutation gap fixture is synthetic; no LLM inferential modularity review or durable sensor history exists yet. Phase 3 DST/fuzzing run against an in-repo token-service demo and boundary parsers, not a production distributed service; no hosted 24/7 OSS-Fuzz deployment and no R&D toolchain graduation. The Python and TypeScript ports in `python/` and `ts/` have no in-place proofs (the cart pilot in `polyglot/` does), so their formal artifact is TLA+ trace replay plus mirrored contracts of the Rust/Verus-proved pricing core. No independent LLM reviewer/adversary agents were run (no subagent tool). See "Honest limitations" in [`RESULTS.md`](./RESULTS.md) and the white paper.
