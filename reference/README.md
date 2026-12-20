# ProofLab — Reference Implementation of `docs/implementation-plan.md`

ProofLab is a small, runnable Rust + Verus + TLA+ reference project that realizes the Phase 0–2 deliverables of the Verifying Agent-Generated Code implementation plan on two demo modules:

- **Pricing** (`src/pricing.rs`): coupon, floor rounding, `$50` free-shipping cutoff, order total — in-place Verus contracts + SPOTs.
- **Auth** (`src/auth.rs`): token issue/activate/refresh/revoke/expire state machine — TLA+/TLC model + trace replay against Rust.

All measurements are in [`RESULTS.md`](./RESULTS.md). The white paper is [`../docs/formal-verification-whitepaper.md`](../docs/formal-verification-whitepaper.md).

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
bash reference/scripts/ci-local.sh             # full local CI mirror
```

Requirements: Rust (`cargo`, `rustup`), Node 26+, Python 3.15+, OpenJDK 21 (`JAVA_HOME` or Homebrew `openjdk@21`), Verus toolchain `1.100.1-aarch64-apple-darwin` (installed automatically by `fetch-tools.sh` instructions if missing). `cargo-mutants` is installed via Homebrew on first use by `mutate-code.sh`.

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
| Phase 1: mutation testing | `scripts/mutate-code.sh` (cargo-mutants) + `scripts/mutate-spec.py` (spec clauses) |
| Phase 1: diff-triggered checklist | `evaluation/checklist.json`, `scripts/diff-checklist.mjs` + tests |
| Phase 1: seeded-defect evaluation harness | `evaluation/defects.json`, `evaluation/README.md`, `scripts/eval-layers.py` + tests, `evaluation/layer-results.json` |
| Phase 1: rule promotion/pruning evidence | `REVIEW.md`, `RESULTS.md` (pruning 28 → 24 tests) |
| Phase 2: intent artifacts + decision cards | `verification/intent/pricing-intent.md`, `verification/intent/auth-intent.md` |
| Phase 2: SPOTs | `verification/spots/pricing_spots.rs` |
| Phase 2: Verus in-place proofs | `src/pricing.rs` (same source compiled by `cargo` and verified by `cargo verus verify`) |
| Phase 2: TLA+ / model check + trace replay | `verification/tla/AuthToken.tla`, `.cfg`, `scripts/run-tlc.sh`, `scripts/tla-traces.py`, `tests/trace_replay.rs` |
| Phase 2: spec mutation checks | `scripts/mutate-spec.py` + `scripts/mutate-spec.test.py` |
| Phase 2: `// TRUSTED:` + trust gate | `src/boundary.rs`, `scripts/trust-gate.mjs` + tests, `verification/verified-sources.json`, `scripts/record-verified-hashes.sh` |
| Phase 2: PR-as-receipt | `PR_RECEIPT.md`, `scripts/check-receipt.mjs` + tests |
| Phase 2: CI pipeline | `.github/workflows/verification.yml`, `scripts/ci-local.sh` |
| Phase 3 | **Not built.** Frontier R&D (Rattle/AnTT, DST, `verify-rust-std`) is covered in the white paper from the sourced research only. |

## Scope and honesty

ProofLab is a demonstration harness, not a production service. The seeded defects and checklist items are synthetic/derived from decision cards and public boundary patterns, not historical production incidents. No independent LLM reviewer/adversary agents were run (no subagent tool). See "Honest limitations" in [`RESULTS.md`](./RESULTS.md) and the white paper.
