# Phase 3 R&D Watchlist & Continuous Hardening

**Date:** 2026-12-21
**Source of truth:** `docs/implementation-plan.md` (Phase 3), `docs/formal-verification-whitepaper.md` (§4, §8), `reference/RESULTS.md`.

This document covers the Phase 3 workstreams that are not code: the R&D watchlist and the semiannual architecture note. The other Phase 3 workstreams (DST, deterministic fuzzing, incremental TCB tracking) are implemented in `reference/` and measured in `reference/RESULTS.md`.

## Cadence

- **Quarterly TCB audit:** run `node reference/scripts/tcb-audit.mjs --write` and commit the diff to `reference/verification/tcb-report.json`. Git history is the trend record. The report counts `TRUSTED` annotations and trusted LoC per language (Rust, Python, TypeScript) plus source LoC and ratio.
- **Semiannual architecture note:** fill in the template below, deciding whether any watchlist tool graduates to a Phase 2 pilot. Do **not** deploy unaudited research previews to production.

## Watchlist

Statuses below reflect the sourced research already in this repo; they are not live release claims. The entries for Bend, TLA-ts and Blood come from each project's own pages, read on 2026-12-30. Re-check upstream before each semiannual review.

| Item | What it is (per repo sources) | Why we watch | Graduation criteria (to a Phase 2 pilot) | Current decision |
| --- | --- | --- | --- | --- |
| **Anthropic Rattle / AnTT** | Research preview of an agent-friendly proof assistant and verified toolchain (`docs/formal-verification-whitepaper.md` §4; the repo is described as unmaintained and unaudited). | If end-to-end verified toolchains mature, they could shrink the trusted compiler/runtime boundary; Rattle's threat-model rigor is already borrowed as a Phase 2 practice. | Maintained release; independent audit; a time-boxed pilot proving one Tier 2 module with no proof escapes and reproducible CI. | **Watch — do not deploy.** |
| **Rust Foundation `verify-rust-std`** | Expanding formal coverage of Rust's standard library across Kani, Flux, ESBMC, KMIR, and VeriFast (`docs/implementation-plan.md` Phase 3). | Verified `std` reduces the trusted computing base beneath `cargo verus verify` harnesses. | Stable coverage of the `std` surface used by a pilot module; pinned toolchain CI integration. | **Watch.** |
| **Lean 4 / Aeneas / LemmaScript** | Lean 4 ecosystem plus Rust-to-Lean (Aeneas) and TypeScript-to-Lean (LemmaScript, tech preview) translation tools (`docs/implementation-plan.md` Phase 2/3). LemmaScript with Dafny is already used in the `reference/polyglot` pilot. | Lean would give TypeScript a second proof path and give Rust a second independent prover. | Stable release of the translation path; a pilot module verified end-to-end in CI; documented trusted boundary. | **Watch.** |
| **Bend** | A language whose compiler checks proofs; it has no proof search ([repository](https://github.com/bendlang/bend), [site](https://bend-lang.com), read 2026-12-30). The version, v2.0.41, was read on bend-lang.com, not on GitHub. | Code and its proofs would live in one language. | A release the project calls stable; an audit of the compiler; a pilot module checked in CI. | **Watch.** The project states "BEND IS YOUNG. EXPECT BUGS", and that the compiler is "99% AI-written and not yet fully audited". |
| **TLA-ts** | Turns TypeScript into TLA+, then checks it with its own TypeScript version of TLC and TLAPM, not the real TLC ([site](https://www.tla-ts.com), [repository](https://github.com/aidenybai/tla-ts), read 2026-12-30). | It could link TypeScript code to a TLA+ model directly. Its own checker is one more thing to trust. | Conformance results without failures or gaps in coverage; the same answers as the real TLC on a pilot model in CI. | **Watch.** The project gives no maturity label. Its README reports failures and incomplete coverage in its conformance results. |
| **Blood** | A general-purpose language that compiles to native code and WebAssembly ([site](https://blood-lang.org), [repository](https://github.com/anomalyco/blood), read 2026-12-30). | It was considered, and not adopted, in the 2026-12-30 design. | A 1.0 release; an audit of its crypto and TLS code; a pilot module checked in CI. | **Watch.** The project states "early pre-alpha", with no backward compatibility before 1.0. Its crypto and TLS code is unaudited. |

## Semiannual architecture note template

```markdown
# Phase 3 Semiannual Architecture Note — <YYYY-MM-DD>

**Reviewer:** <name>
**Evidence reviewed:** `reference/RESULTS.md`, `reference/verification/tcb-report.json`, upstream release notes/audits.

## 1. TCB trend
- Trusted items: <n> (previous <n>); trusted LoC: <n> (previous <n>); ratio: <x>.
- Highest-risk wrapper this period: <file:line>.
- Action: convert to verified module / tighten contract / leave as-is.

## 2. Watchlist decisions
| Item | New evidence | Decision (watch / pilot / drop) | Owner / follow-up |
| --- | --- | --- | --- |

## 3. Phase 3 exit gates
- Quarterly TCB audit completed: <yes/no>.
- Nightly DST or continuous fuzzing active: <yes/no> (workflow: `.github/workflows/phase3-nightly.yml`).
- Graduation decision for any R&D toolchain: <none / item + plan>.

## 4. Follow-ups
- <item, owner, date>
```

## Cross-language applicability (implemented in ProofLab)

Derived from `docs/implementation-plan.md` and whitepaper §8, and backed by the polyglot harness.

| Technique | Rust | Python | TypeScript |
| --- | --- | --- | --- |
| Property-based tests | `proptest` (`reference/tests/property.rs`) | Hypothesis (`reference/python/tests/test_pricing_properties.py`, seeded from `PROP_SEED`, 200 examples) | fast-check (`reference/ts/test/pricing.property.test.ts`, seed 42, 200 runs) |
| Differential vs legacy oracle | `reference/tests/differential.rs` | `reference/python/prooflab/pricing_legacy.py` + property test | `reference/ts/src/pricingLegacy.ts` + property test |
| State-machine model checking | TLA+/TLC (`reference/verification/tla/`) | same model + `traces.json` replay (`reference/python/tests/test_trace_replay.py`) | same model + replay (`reference/ts/test/traceReplay.test.ts`) |
| In-place formal proof | Verus (`reference/src/pricing.rs`) | Nagini, for the cart pilot only (`reference/polyglot/`) | LemmaScript + Dafny, for the cart pilot only (`reference/polyglot/`) |
| DST + seed replay | `reference/scripts/dst-replay.sh` | `python3 -m prooflab.dst_replay` | `node reference/ts/src/dstReplay.ts` |
| Seeded boundary fuzzing | `reference/scripts/fuzz-boundary.sh` | `python3 -m prooflab.fuzz_boundary` | `node reference/ts/src/fuzzBoundary.ts` |
| Trusted-boundary annotations + audit | `// TRUSTED:` in `src/boundary.rs` | `# TRUSTED:` in `prooflab/boundary.py` | `// TRUSTED:` in `src/boundary.ts` |
| Cross-language parity | `bash reference/scripts/cross-language-dst.sh` verifies identical DST hashes across all three | | |
| Maintainability sensors (demo) | Python lint/dependency rules only (`reference/scripts/sensors.py`) | | |

Honest note (corrected 2026-12-30): the Python and TypeScript ports in `reference/python` and `reference/ts` are verified empirically (properties, differential, fuzzing, TLA+ trace replay), not proved in-place. The pure pricing contract they mirror is proved in Rust/Verus. In-place proofs for both languages do exist in the `reference/polyglot` cart pilot, whose verdict is PARTLY PROVEN. The maintainability-sensor demo is narrow: lint/dependency checks cover Python `prooflab/*.py` only; the coverage-mutation gap fixture is synthetic; no LLM inferential modularity review or durable multi-run sensor history exists yet.

## Contract/VC prover prototype (2026-12-21)

`prover/` implements the pragmatic Stage 1 slice for pure Python/TypeScript decision logic: a shared JSON IR, Python `ast` + TypeScript compiler API frontends, SMT-LIB2 → Z3 checks, opaque-by-default calls with controlled `--unfold`, a declaration-level content-hash cache, deterministic JSON diagnostics, and a Rattle-adapted `prover/THREAT_MODEL.md` (design/terminology reused; no Rattle code vendored, linked, installed, or executed). Measured results are in `prover/RESULTS.md` (43 tests; clean pricing 3/3 proved in both languages with identical canonical IR; seeded defects caught with counterexamples). Limits: pure Int/Bool subset, module-local calls, positive literal divisors, Z3 trusted oracle with no checked proof certificates, and no in-place proof of arbitrary Python/TS — an AnTT-style kernel/frontend with certificates remains watchlist work.

## Phase 3 exit-gate status

| Exit gate (`docs/implementation-plan.md` §Phase 3) | Status | Evidence |
| --- | --- | --- |
| Quarterly TCB audit completed; net TCB surface trend flat or shrinking relative to feature growth | **Demo implemented; trend needs real history** | `node reference/scripts/tcb-audit.mjs --write/--check`; report in `reference/verification/tcb-report.json` (see `reference/RESULTS.md` Phase 3). One snapshot exists; trend requires future commits/audits. |
| At least one Tier 3 distributed/storage service running nightly DST or continuous fuzzing | **Partial (in-repo demo)** | Token service DST + deterministic boundary fuzzer for Rust/Python/TS run nightly at enlarged budgets in `.github/workflows/phase3-nightly.yml`; not a production distributed/storage service and not hosted 24/7 fuzzing. |
| Semiannual architecture note deciding whether to graduate any R&D toolchain | **Process ready** | Template above; no toolchain graduated (all watchlist items remain `watch`). |
