# Toolchain Selection Guide

**Which evidence counts.** Tools marked \* are worth using to find bugs, but the plugin cannot read their output yet, so their evidence does not count and a requirement that rests on it is **NOT PROVEN**. See "Which tools count" in `verdict-rules.md`.

Choose the lightest formal layer that answers the risk, and keep the trusted boundary small. Prefer in-place contracts beside existing code over a rewrite.

| Target | Primary backend | Command / evidence | Good for | Limits |
| --- | --- | --- | --- | --- |
| Rust | **Verus** | `cargo verus verify` → `evidence/proof.json` | In-place `requires`/`ensures` over all valid inputs for pure/systems logic | Proof engineering effort; Z3 variance on hard lemmas; toolchain must prove the same source that ships |
| Rust (bounded safety) | **Kani**\* | `cargo kani`; not evidence yet | UB, panics, overflow, memory safety up to explicit unwind bounds | Bounded loops/inputs; not unbounded functional proofs |
| Rust / C / Go / TS (protocols, state machines) | **TLA+ / TLC** or **Quint**\* | `java -jar tla2tools.jar ...` → `evidence/model_check.json`; `quint` is not evidence yet | Consensus, leases, tokens, locks, retries, state machines; TLC returns counterexample traces | Checks the model, not the code; add trace replay to check conformance; finite bounds |
| TypeScript | **LemmaScript + Dafny** through `prove.py` | `prove.py` → `evidence/proof.typescript.json` | In-place `//@` contracts, loops and termination, for all inputs | Subset of TypeScript; numbers are modelled as unbounded integers; tech preview |
| Python (typed) | **Nagini** through `prove.py` | `prove.py` → `evidence/proof.python.json` | In-place contracts, loops and heap data, for all inputs | Statically typed subset; Python 3.12-3.14 and Java 11+; termination only where `MustTerminate` is written |
| Python (any) | **CrossHair** through `prove.py` | same file, status `confirmed` | Finds counterexamples in ordinary code with `pre:`/`post:` docstrings | Path search, not a proof: at best **PARTLY PROVEN** |
| C / C# | **Pulse (PAL / palcs)**\* | project verifier command; not evidence yet | Separation logic for C/C#, crypto/auth/policy libraries | Specialist tooling; language subset |
| Multi-language / greenfield | **Dafny**\* or **Lean 4**\* | `dafny verify` / `lake build`; not evidence yet when run directly | Verification-aware reference modules, pure cores extracted behind thin bindings | Second implementation or spike; proof-engineering cost |
| Go | **Gobra**\* (per the PDD Kit README, fetched 2026-12-29; not installed here, so `preflight` reports it missing) or a TLA+ model for protocols | In-place contracts where the toolchain accepts the code |
| Other | **Property + differential tests** plus explicit trusted boundary | test command → `evidence/oracles.json` | Empirical oracles on all reachable paths; isolate pure decision logic for a verified core | Not an all-input proof; state the trusted boundary in `requirements.json` |
| Any language | **Mutation testing** | `spec_mutate.py` or `prove.py` → `evidence/spec_mutation.json`; `cargo-mutants` and StrykerJS are for your own review | Checking that tests/specs can fail; anti-vibe-verification gate | Compute cost; equivalent mutants need a person + independent reviewer |

## Default recommendation by risk tier

- **Tier 3** (crypto, consensus, ledgers, compilers, kernels): TLA+ (or Quint\*) model + trace replay, DST/fuzzing, and Verus (or Lean\*, F\*) proofs where mature; external audit of assumptions.
- **Tier 2** (auth, permissions, billing, pricing, parsers, migrations): Verus/LemmaScript/Nagini (or Kani\*, Pulse\*, Dafny\*) in-place contracts + SPOTs + spec mutation, with property/differential tests and an explicit trusted boundary.
- **Tier 1** (product logic, CRUD, UI flows): verify loop, property/differential tests, diff-triggered checklist, mutation on core logic.
- **Tier 0** (docs, glue, styling): lint/type check/smoke tests only; do not spend proof effort here.

## Python and TypeScript with `prove.py`

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/fetch_provers.py" --root "<workspace>"          # shows the pins; a person approves --yes
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/prove.py" --root "<workspace>" --name "$name" --tests "<test command>"
```

It proves every planned entrypoint as shipped, runs and proves the worked examples, checks that rejected options are refuted, mutates the function bodies, runs the trust gate, and writes the evidence and `requirements.json`.

What a green verifier does **not** say, and how it is handled:

- **Imports are trusted.** Both verifiers believe an imported function's contract. `prove.py` proves local imports too; anything else becomes a named assumption.
- **An endless loop satisfies any result.** Nagini checks results only of runs that finish. Loops and recursion without `MustTerminate` or `Decreases` become the assumption `terminates-<function>`. Dafny checks termination itself.
- **JavaScript numbers are not integers.** Assumption `js-number`: check `Number.isSafeInteger` at the boundary and test it.
- **Python types are not enforced.** Assumption `python-types`: check values where untyped data enters.
- **Pure TypeScript functions are transparent.** Their worked examples can prove from the body, not the contract, so rely on the mutation result there.
- **Escapes are refused:** `Assume`, `@ContractOnly`, `Requires(False)`, `# crosshair: off`, `//@ assume|skip|extern|axiom|declare-type`, and Dafny's `assume`, `{:axiom}`, `{:extern}`, `{:verify false}`.

Name each accepted assumption in the plan's `trusted_inputs` as `<id>: why it holds`. A person then accepts or rejects each one on its card in `PLAN.html`. If a true worked example over a list does not prove, add single assertions to `verification/<name>/proof-hints.json`; the verifier proves each hint, so it cannot hide a false one.

Copy `runtime/nagini_contracts/` beside Python code that ships with Nagini contracts. It makes the contracts do nothing in production, and `FV_CONTRACTS=check` checks preconditions in tests.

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
- Record the exact command and source hashes in evidence (`capture_evidence.py`). It reads the tool and its counts from the output; `verdict-rules.md` lists the tools it can read. Evidence from any other tool does not count.
- If a toolchain is unavailable, still build empirical oracles; state plainly that formal claims wait.
