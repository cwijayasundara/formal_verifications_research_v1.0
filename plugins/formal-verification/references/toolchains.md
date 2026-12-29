# Toolchain Selection Guide

Choose the lightest formal layer that answers the risk, and keep the trusted boundary small. Prefer in-place contracts beside existing code over a rewrite.

| Target | Primary backend | Command / evidence | Good for | Limits |
| --- | --- | --- | --- | --- |
| Rust | **Verus** | `cargo verus verify` → `evidence/proof.json` | In-place `requires`/`ensures` over all valid inputs for pure/systems logic | Proof engineering effort; Z3 variance on hard lemmas; toolchain must prove the same source that ships |
| Rust (bounded safety) | **Kani** | `cargo kani` → `evidence/proof.json` | UB, panics, overflow, memory safety up to explicit unwind bounds | Bounded loops/inputs; not unbounded functional proofs |
| Rust / C / Go / TS (protocols, state machines) | **TLA+ / TLC** or **Quint** | `java -jar tla2tools.jar ...` or `quint` → `evidence/model_check.json` | Consensus, leases, tokens, locks, retries, state machines; TLC returns counterexample traces | Checks the model, not the code; add trace replay to check conformance; finite bounds |
| TypeScript | **LemmaScript** (tech preview) | project `//@` contract command → `evidence/proof.json` | In-place TS contracts lowering to Lean 4 | Tech preview; subset/runtime limits; verify toolchain support before claiming |
| C / C# | **Pulse (PAL / palcs)** | project verifier command → `evidence/proof.json` | Separation logic for C/C#, crypto/auth/policy libraries | Specialist tooling; language subset |
| Multi-language / greenfield | **Dafny** or **Lean 4** | `dafny verify` / `lake build` → `evidence/proof.json` | Verification-aware reference modules, pure cores extracted behind thin bindings | Second implementation or spike; proof-engineering cost |
| Go | **Gobra** (per the PDD Kit README, fetched 2026-12-29; not installed here, so `preflight` reports it missing) or a TLA+ model for protocols | In-place contracts where the toolchain accepts the code |
| Python / other | **Property + differential tests** plus explicit trusted boundary | test command → `evidence/oracles.json` | Empirical oracles on all reachable paths; isolate pure decision logic for a verified core | Not an all-input proof; state the trusted boundary in `requirements.json` |
| Any language | **Mutation testing** | `cargo-mutants`, StrykerJS, or project mutator → `evidence/spec_mutation.json`/`oracles.json` | Checking that tests/specs can fail; anti-vibe-verification gate | Compute cost; equivalent mutants need a person + independent reviewer |

## Default recommendation by risk tier

- **Tier 3** (crypto, consensus, ledgers, compilers, kernels): TLA+/Quint model + trace replay, DST/fuzzing, and Lean/Verus/F* proofs where mature; external audit of assumptions.
- **Tier 2** (auth, permissions, billing, pricing, parsers, migrations): Verus/Kani/LemmaScript/Pulse/Dafny in-place contracts + SPOTs + spec mutation, with property/differential tests and an explicit trusted boundary.
- **Tier 1** (product logic, CRUD, UI flows): verify loop, property/differential tests, diff-triggered checklist, mutation on core logic.
- **Tier 0** (docs, glue, styling): lint/type check/smoke tests only; do not spend proof effort here.

## Trust boundary patterns

Mark external dependencies with a justification and a mapped empirical test:

```rust
// TRUSTED: external text parsing sits outside the verified arithmetic core; malformed input is rejected
// TRUSTED-TEST: tests/trusted_boundary.rs::parse_coupon_percent_accepts_values_in_range
pub fn parse_coupon_percent(raw: &str) -> Option<u64> { ... }
```

Never add `assume`, `admit`, `sorry`, `axiom`, `external_body`, `assume_specification`, or `unsafe` to make verification pass. If an external dependency cannot be tested, the requirement is **Trusted**, not **Proven**, and the verdict is at best **PARTLY PROVEN** when it is critical.

## Tool pins and missing tools

- Check availability with `check_preflight.py`; never install or upgrade tools silently.
- Pin compiler/verifier versions in the project lockfile or `PREFLIGHT.md`.
- Record the exact command and source hashes in evidence (`capture_evidence.py`).
- If a toolchain is unavailable, still build empirical oracles; state plainly that formal claims wait.
