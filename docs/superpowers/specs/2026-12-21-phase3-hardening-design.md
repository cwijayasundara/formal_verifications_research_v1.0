# ProofLab Phase 3 — Frontier R&D & Continuous Hardening (Design)

**Date:** 2026-12-21
**Status:** Approved (with Python/TypeScript addendum)
**Scope:** ProofLab reference implementation (`reference/`) + watchlist doc + truthful claim updates

## Intent & Why

ProofLab currently realizes Phases 0–2 of `docs/implementation-plan.md`: empirical baseline, property/differential/mutation/evaluation layers, and selective formal verification (Verus + TLA+ + trust gate). Phase 3 is the only phase explicitly marked **not built** in `reference/README.md`, `reference/RESULTS.md` §8, `docs/formal-verification-whitepaper.md` §8, and `docs/interactive-guide.html`.

This design adds a small, honest, locally runnable Phase 3 demonstration of the four Phase 3 workstreams so the reference implementation covers Phases 0–3 and the "not built" claims can be replaced with measured evidence.

## Goals

1. **Deterministic Simulation Testing (DST):** a seeded, deterministic simulator for a small Tier 3-style stateful token service with injectable clock, RNG, disk, and fault injection; failures replay from a single integer seed; bounded seed sweep runs in local CI and a nightly workflow.
2. **Continuous fuzzing:** a deterministic seeded fuzz loop for the `// TRUSTED:` wrappers in `src/boundary.rs` with a replayable seed and invariant checks, run at a small budget in local CI and a larger budget in a nightly workflow.
3. **Incremental TCB shrinking:** a `tcb-audit` script that computes the TCB surface (trusted item count, trusted LoC, source LoC, ratio) into a checked-in deterministic report, validates `TRUSTED`/`TRUSTED-TEST` pairing, and supports `--write`/`--check` for quarterly audits.
4. **R&D watchlist:** a documented watchlist and semiannual architecture-note template for Rattle/AnTT, `verify-rust-std`, and Lean 4/Aeneas/LemmaScript, plus a cross-language applicability table for Python/TypeScript derived only from existing sourced material.
5. **Truthful documentation:** update README, RESULTS, whitepaper, and interactive guide so every claim matches measured evidence (REVIEW.md DOC-1).

## Non-Goals

- No production or distributed Tier 3 service; the subject is a small in-repo demonstration service built on the existing `auth` state machine.
- No 24/7 hosted OSS-Fuzz deployment.
- No new `// TRUSTED:` assumptions, no proof escapes (`assume`/`admit`/`sorry`/`external_body`/`unsafe`), and no changes to `src/pricing.rs` or `verification/tla/`.
- No R&D toolchain graduation (Rattle, LemmaScript, `verify-rust-std` remain watchlist items).
- No Python/TS code is added to the repo; the Python/TS question is answered in documentation only.

## Anti-Goals

- Fabricating metrics, coverage, or incident data.
- Pretending the demo simulates a real distributed system or that a demo TCB audit proves the TCB.
- Adding flaky, sleep-based, or non-deterministic tests.

## Constraints

- Toolchain present locally: stable Rust (default `rustc 1.99.1`), Verus `1.100.1-aarch64-apple-darwin`, Node 26, Python 3.15, TLA+ tools, `cargo-mutants`. **No nightly toolchain and no `cargo-fuzz`** are installed.
- Therefore continuous fuzzing is implemented as a deterministic seeded mutation fuzzer in stable Rust (no `libfuzzer-sys`/`cargo-fuzz` dependency). This deviation is documented in RESULTS.md limitations.
- No new crate dependencies (stdlib only for the new modules; avoids lockfile/offline risk).
- Verification gates stay outside the diff's writable scope; existing `REVIEW.md` rules still apply.
- New tests must be deterministic and fast enough for `verify.sh` (<2 minutes target).

## Approaches Considered

1. **A — Minimal honest demo (Chosen).** DST simulator over the auth state machine with injectable clock/RNG/disk/faults + seed replay; deterministic seeded boundary fuzzer; TCB audit script + report; watchlist doc; doc/claim updates. Runs entirely on the installed stable toolchain.
2. **B — Tooling + docs only.** TCB audit + watchlist + one seeded simulator test. Fast, but leaves the DST and continuous-fuzzing workstreams thin.
3. **C — Full Phase 3 lab.** A + `cargo-fuzz` (nightly), a new toy storage service with crash recovery, and a chaos loop. Most faithful, but requires a nightly toolchain and balloons a demonstration harness.

Approach A balances fidelity with the repo's demonstration scope and verifies locally.

## Design (Approach A)

### D1 — DST simulator (`reference/src/dst.rs`)

- **Deterministic PRNG:** in-repo `SplitMix64` seeded from `u64`; no external crates.
- **Injectable interfaces:**
  - `SimClock` — logical time (`u64`), advance by seeded steps.
  - `SimRng` — deterministic operation/fault decisions.
  - `SimDisk` — in-memory `BTreeMap` store with a deterministic fault policy (write failures injected from the RNG) and crash/reload support (reload falls back to the last successfully persisted snapshot).
- **Service subject:** `TokenService` over the existing `auth::Token` state machine, storing tokens in `SimDisk` keyed by id. Operations: `issue`, `activate`, `refresh`, `revoke`, `expire_if_due`, `tick`, `reload`.
- **Faults:** deterministic write failure and crash/reload injection; coverage counters record how many fault paths fired so tests can assert they were exercised.
- **Invariants checked every step:**
  1. Terminal states: `Revoked` and `Expired` tokens never become `Active`/`Issued` again.
  2. Usability: `is_usable(now) == (state == Active && now < expires_at)`.
  3. Persistence: state after reload equals the last successfully persisted snapshot; no corruption or panic.
- **Replay:** `run_seed(seed, steps) -> SimReport { seed, steps, trace_hash (FNV-1a 64 of operation/state trace), final_digest, faults_fired, violations }`; `run_sweep(start_seed, count, steps)`.
- **Interfaces:**
  - Integration tests `reference/tests/dst.rs`: replay determinism (same seed twice → identical report); bounded sweep (e.g. 500 seeds × 100 steps) with zero violations; assert fault coverage > 0; invariant unit checks for terminal states/usability.
  - Binary `reference/src/bin/dst-replay.rs` (or `examples/`) parsing `--seed N --steps M` and `--sweep START COUNT`, printing the report and exiting non-zero on violation; script `reference/scripts/dst-replay.sh` wraps it.
- **Registry:** export `pub mod dst;` from `src/lib.rs`.

### D2 — Deterministic boundary fuzzer (`reference/src/fuzz.rs`)

- **Targets:** `boundary::decode_rule`, `boundary::encode_rule`, `boundary::parse_coupon_percent`, `boundary::normalize_coupon_code` (the `// TRUSTED:` wrappers plus their codec).
- **Generator:** seeded `SimRng` producing (a) arbitrary Unicode/byte-ish strings from a mixed alphabet (colons, digits, signs, `%`, whitespace, control/unicode chars, long inputs) and (b) structured inputs; deterministic with a recorded seed; pruning/shrinking to a minimal failing input when an invariant fails.
- **Invariants:**
  - Never panics on any input.
  - `decode_rule`: accepts only exactly-2-component colon-separated `u64` pairs; `encode_rule` → `decode_rule` round-trips for all `PriceRule` values; a rejected input cannot be a well-formed pair.
  - `parse_coupon_percent`: `Some(v)` implies `v <= 100`; `"N"`, `"N%"`, and whitespace-padded forms agree; `None` for empty/non-numeric/`>100`.
  - `normalize_coupon_code` is idempotent and case/trim-normalizing.
- **Interfaces:**
  - Integration test `reference/tests/fuzz_boundary.rs` runs a bounded budget (e.g. 20,000 iterations) deterministically inside `cargo test`.
  - Binary `reference/src/bin/fuzz-boundary.rs` + script `reference/scripts/fuzz-boundary.sh [--iterations N] [--seed S]` for larger budgets; prints failing seed + shrunk input and exits non-zero on failure.
  - No `cargo-fuzz`/nightly integration (documented limitation).

### D3 — TCB audit (`reference/scripts/tcb-audit.mjs`)

- Scans `reference/src/**/*.rs` for `// TRUSTED:` annotations and their following `// TRUSTED-TEST: <path>::<fn>` lines (same matching semantics as `trust-gate.mjs`), validates test targets exist, and measures:
  - `trustedItems` — count of `TRUSTED:` annotations.
  - `trustedLoc` — non-blank lines of each annotated function (brace-matched from the `fn` following the annotation; if an annotation has no following fn, counted as the annotation line and flagged).
  - `sourceLoc` — non-blank lines across `src/**/*.rs`.
  - `trustedRatio` — `trustedLoc / sourceLoc`.
- Deterministic JSON output (no timestamps/commit IDs). Modes: default prints JSON; `--write` writes `reference/verification/tcb-report.json`; `--check` recomputes and fails if the committed report is stale; `--root <dir>` for fixture tests.
- `reference/scripts/tcb-audit.test.mjs`: fixture-based unit tests (counts/LoC, missing `TRUSTED-TEST` fails, orphan annotation fails, `--write`/`--check` round trip, stale report fails).
- Quarterly audit = run `--write` and commit the diff so git history shows TCB trend. No history file.
- Wire tests + `--check` into `ci-local.sh` and `.github/workflows/verification.yml`.

### D4 — Nightly workflow (`/.github/workflows/phase3-nightly.yml`)

- `schedule` (daily/nightly cron) + `workflow_dispatch`.
- Runs the DST sweep and boundary fuzzer at larger budgets via `dst-replay.sh` / `fuzz-boundary.sh`, using the stable toolchain; on failure the log shows the seed and replay command.
- Uses pinned Rust `1.100.1` consistent with the existing workflow.

### D5 — R&D watchlist (`docs/phase3-rd-watchlist.md`)

- Watchlist table for Rattle/AnTT, `verify-rust-std` (Kani/Flux/ESBMC/KMIR/VeriFast), and Lean 4/Aeneas/LemmaScript, grounded strictly in existing sourced facts from `docs/` and the whitepaper's sources — status, graduation criteria, current decision (watch / no deploy).
- Semiannual architecture-note template.
- Cross-language applicability table for Python/TypeScript derived from `docs/implementation-plan.md` and whitepaper §8 (property tests, differential, mutation, TLA+ trace replay, no in-place backend for Python, LemmaScript tech preview for TS, port-core escape hatch, DST/fuzzing patterns).
- Phase 3 exit-gate status table mapping each gate in `docs/implementation-plan.md` to artifact + measured evidence.

### D6 — Documentation and claim updates

- `reference/README.md`: Phase 3 row in the deliverable map; add quickstart commands for `dst-replay.sh`, `fuzz-boundary.sh`, `tcb-audit.mjs`; adjust "Phase 0–2" wording to 0–3.
- `reference/RESULTS.md`: add "Phase 3" section with only actually observed numbers (DST sweep, fuzz iterations, TCB report totals, script results); rewrite the §8 "Phase 3 is not built" limitation to state what exists and what remains (no production service, no hosted 24/7 fuzzing, no R&D graduation).
- `docs/formal-verification-whitepaper.md`: update the §8 "Phase 3 is not built" bullet (and any nearby Phase-3 framing) to describe the demo artifacts accurately; do not add unsourced claims.
- `docs/interactive-guide.html`: update the single "Phase 3 is not built." card to match; keep the rest of the guide unchanged.
- Keep `reference/PR_RECEIPT.md` valid (extend or leave as-is; `check-receipt.mjs` must pass).

## Verification

Run after implementation and record observed output in RESULTS.md:

1. `bash reference/scripts/verify.sh` — fmt, clippy `-D warnings`, full `cargo test` (including new `dst` and `fuzz_boundary` tests).
2. `node --test reference/scripts/tcb-audit.test.mjs` and `node reference/scripts/tcb-audit.mjs --check`.
3. `bash reference/scripts/dst-replay.sh --seed <witness> --steps 200` — deterministic replay output.
4. `bash reference/scripts/fuzz-boundary.sh --iterations 20000` — budget + pass result.
5. `bash reference/scripts/ci-local.sh` — full local CI including Verus, TLC, spec/code mutation, eval layers, trust gate, receipt check.
6. `bash reference/scripts/trust-gate.mjs` — must still pass with no new `TRUSTED` items.

## Addendum (approved): Python & TypeScript parity harness

**Scope change:** the user approved the design above and required the same verification techniques be implemented for Python and TypeScript, not only Rust. The original non-goal "No Python/TS code is added to the repo" is replaced by this addendum.

### New directory layout

- `reference/python/` — Python 3.15 package `prooflab` mirroring the Rust demo modules: `pricing.py`, `pricing_legacy.py`, `auth.py`, `boundary.py`, `rng.py`, `dst.py`, `fuzz.py`, plus CLIs `dst_replay.py`, `fuzz_boundary.py`; `requirements.txt` pins `hypothesis==6.177.1`; tests under `python/tests/`.
- `reference/ts/` — Node 26 native-TypeScript package mirroring the same modules: `src/pricing.ts`, `src/pricingLegacy.ts`, `src/auth.ts`, `src/boundary.ts`, `src/rng.ts`, `src/dst.ts`, `src/fuzz.ts`, `src/dstReplay.ts`, `src/fuzzBoundary.ts`; `package.json` pins `fast-check@5.0.1` plus `typescript` and `@types/node` (exact resolved versions, `package-lock.json` committed); `tsconfig.json` (`strict`, `noEmit`, `erasableSyntaxOnly`); tests under `ts/test/` using `node:test`.
- Both implement the same semantics as the Rust modules so cross-language behavior is comparable.

### Layers per language

| Layer | Python | TypeScript |
|---|---|---|
| Property tests | Hypothesis (`derandomize=True`, 200 examples), four property classes | fast-check (seeded/deterministic), four property classes |
| Differential vs legacy oracle | `pricing_legacy.py` + allowlist property | `pricingLegacy.ts` + allowlist property |
| TLA+ trace replay | replay `verification/tla/traces.json` against `auth.py` | replay `verification/tla/traces.json` against `auth.ts` |
| In-place proof | none (documented; Python has no backend) — pure pricing contract is the proven Rust/Verus spec, mirrored by property tests | none (LemmaScript is a tech preview and not installed) — same trusted-boundary treatment |
| DST | seeded simulator over auth state machine, injectable clock/rng/disk + faults, replay CLI | same |
| Boundary fuzzing | seeded deterministic fuzzer for `boundary.py` parsers | same |
| TCB annotations | `# TRUSTED:` / `# TRUSTED-TEST:` in `boundary.py` | `// TRUSTED:` / `// TRUSTED-TEST:` in `boundary.ts` |

### Cross-language DST parity

All three DST implementations use the same SplitMix64 PRNG, the same operation mix, and the same canonical byte encoding for `trace_hash` (FNV-1a 64) and `final_digest`, so the same `(seed, steps)` must produce identical `trace_hash` and `final_digest` in Rust, Python, and TypeScript. A script `reference/scripts/cross-language-dst.sh` runs the three replay CLIs with a fixed seed and fails if the hashes differ.

### Dependencies and setup

- Python: `.tools/py-venv` created by `reference/scripts/verify-py.sh` if missing (`python3 -m venv`), then `pip install -r reference/python/requirements.txt`. `.tools/` is already git-ignored.
- TypeScript: `reference/ts/node_modules/` added to `.gitignore`; `verify-ts.sh` runs `npm ci` if `node_modules` is missing, then `tsc --noEmit` and `node --test`.
- No new Rust crate dependencies.

### TCB audit extension

The `tcb-audit.mjs` report scans all three languages (`src/**/*.rs`, `python/prooflab/**/*.py`, `ts/src/**/*.ts`): per-item `{language, file, line, justification, test, trustedLoc}` and per-language + total totals `{trustedItems, trustedLoc, sourceLoc, trustedRatio}`. `trustedLoc` for Python is the indentation-delimited function after the annotation; for Rust/TS it is the brace-matched function after the annotation. `sourceLoc` is non-blank lines in scanned sources. Test target existence is checked with a language-neutral function regex (`fn|def|function`). Existing `trust-gate.mjs` scope is unchanged (Rust proof escapes); tcb-audit validates annotations across all three languages.

### Scripts, CI, and nightly budgets

- New scripts: `verify-py.sh`, `verify-ts.sh`, `cross-language-dst.sh`; Rust `dst-replay.sh`, `fuzz-boundary.sh` as above.
- Environment budgets: Python/TS tests read `DST_SWEEP` (default 200), `DST_STEPS` (default 100), `FUZZ_ITERATIONS` (default 2000); Rust tests use fixed bounded defaults (200 seeds × 100 steps, 10,000 fuzz iterations). Nightly workflow raises budgets (`DST_SWEEP=2000`, `DST_STEPS=200`, `FUZZ_ITERATIONS=100000`).
- `ci-local.sh` and `.github/workflows/verification.yml` gain `verify-py.sh`, `verify-ts.sh`, `tcb-audit` tests + `--check`, and `cross-language-dst.sh`; `.github/workflows/phase3-nightly.yml` runs larger budgets for all three languages.
- `verification/tcb-report.json` includes the Python and TypeScript sources once they exist.

### Documentation updates (in addition to original D6)

- `reference/RESULTS.md` records measured Python/TS test counts, Hypothesis/fast-check example counts, trace-replay step totals, DST/fuzz results, cross-language hash parity, and TCB totals per language.
- `docs/phase3-rd-watchlist.md` cross-language applicability table cites the actual Python/TS harness paths.
- `docs/formal-verification-whitepaper.md` and the interactive-guide card mention the three-language ProofLab coverage.
- Verification adds `bash reference/scripts/verify-py.sh`, `bash reference/scripts/verify-ts.sh`, `bash reference/scripts/cross-language-dst.sh`, `node --test reference/scripts/tcb-audit.test.mjs`, `node reference/scripts/tcb-audit.mjs --check` to the mandatory run list and `ci-local.sh`.

## Left to the Builder

- Exact PRNG/operation mix and step counts in `dst.rs`, and exact invariant helper structure.
- Input alphabet/mutation strategy and shrinker details in `fuzz.rs`.
- Brace-matching implementation details in `tcb-audit.mjs` (while keeping documented counting definitions).
- Exact wording of the watchlist and doc updates, as long as all claims match measured results and sourced research.
- Whether the replay/fuzz entry points are `src/bin/` binaries or examples (choose whichever keeps `cargo clippy --all-targets` and `cargo verus verify` green).
