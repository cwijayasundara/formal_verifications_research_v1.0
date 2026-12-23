# Certificate-Checked Proofs for the Contract Prover — Design

**Date:** 2026-12-23
**Status:** Approved by the user on 2026-12-23 and implemented. Measurements are in `prover/RESULTS.md`.
**Scope:** an opt-in `--certify` mode in `prover/`, with tests and docs. The default mode keeps its current behaviour.

## Intent

A `proved` result today means Z3 answered `unsat`, and we trust Z3. With `--certify`, `proved` also requires that a separate program has checked a proof of every obligation. Z3 then leaves the trusted base for that result.

This is not an AnTT or Rattle implementation. It checks solver certificates for generated formulas. It has no dependent types and no proof language.

## What the obligations need

The three pricing functions produce five obligations per language. I generated the Python ones and ran them through the pinned Z3; all are `unsat`. The TypeScript ones have the same contracts and bodies (existing parity test).

| Obligation | Reasoning needed |
| --- | --- |
| `apply_coupon` postcondition | reflexivity |
| `shipping_fee` postcondition | reflexivity |
| `order_total` calls `apply_coupon` | propositional |
| `order_total` calls `shipping_fee` | **nonlinear**: `subtotal * (100 - percent) >= 0`, then `div` by 100 |
| `order_total` postcondition | reflexivity |

The fragment is therefore not purely linear. The IR allows `*` between variables, and pricing uses it. A linear-only certificate checker could not certify `order_total`.

## Approaches

| | A. cvc5 + Ethos (recommended) | B. cvc5 + Logos | C. cvc5 + Carcara (Alethe) | D. Small checker in this repo |
| --- | --- | --- | --- | --- |
| Checker | C++ program reading cvc5's published rule files | Lean program with a machine-checked soundness proof | Rust program with built-in rules | Python we write |
| Nonlinear step | rules exist (`arith_mult_sign`, `arith_mult_pos`) | same rules | cvc5 1.5.0 emits `la_mult_sign`; cvc5's docs promise only linear arithmetic | we write the rule |
| Unjustified steps | reported as `incomplete` | reported as `incomplete` | cvc5 emits `hole` for rules it cannot translate | none by design |
| Compares proof assumptions with our query | yes (`--reference`) | no; we would write that | takes the problem file as input | yes |
| Install on this Mac | prebuilt, about 0.3 MB | Lean toolchain plus a build of about six minutes | build from source; the only prebuilt binary is Linux | none |
| New trusted code | Ethos and the rule files | Lean, an unverified parser, our comparison | Carcara | all of it, with no outside review |

A, B and C also need cvc5 1.5.0: a prebuilt 38 MB macOS arm64 download. cvc5 only finds proofs, so it does **not** have to be trusted.

**Recommendation: A.** It covers the nonlinear step, rejects proofs of the wrong problem, and is the lightest install. Its rules come from the same definition that Logos has proved sound for cvc5's "safe" fragment, which is stronger support than C or D has. That proof covers the rules, not the Ethos program.

**B is the stronger later upgrade.** Logos reads the same proof files, so moving to it, or running both, would not change the rest of this design. **D** repeats the homegrown-kernel risk that the 2026-12-21 design rejected, and it would also need its own proof search. Z3's own proof output was not pursued: recent releases describe Lean reconstruction, but they are well past our pinned 4.16.0, and that route also needs Lean.

**Verified first.** The main risk was whether cvc5's proof of the nonlinear obligation would contain trusted steps. It does not: Ethos reports `correct`.

## Design

**Flow, per obligation:**

1. Run Z3 as today. A counterexample, `unknown` or error is reported as today.
2. On `unsat`, run cvc5 on the same query in safe mode and collect its proof.
3. Screen the proof. Only the commands a proof needs are allowed (`define`, `assume`, `assume-push`, `step`, `step-pop`), and they may bind only `@t<n>` and `@p<n>`. This matters because a proof file could otherwise use `include` to load its own rules, or `reset` to switch off the assumption comparison.
4. Run Ethos with our pinned rule files, `--reference=<our query>` and `--require-proof-of-false`.
5. Accept only exit code 0 with the exact verdict `correct`.

**Outcomes.** A function is `proved` only if every one of its obligations is accepted.

| Situation | Status | Diagnostic |
| --- | --- | --- |
| cvc5 or Ethos not installed, or wrong version | `error` | `certificate_tool_error` |
| cvc5 times out or gives no proof | `unknown` | `certificate_missing` |
| Proof uses an unjustified step | `unknown` | `certificate_incomplete` |
| Proof malformed, rejected, or for another query | `error` | `certificate_rejected` |

**JSON.** Every result gains `certificate_checked` (true or false). When true, it also gains `certificate` with the solver, checker, versions and obligation count. Existing fields are unchanged.

**Cache.** `--certify` neither reads nor writes the cache, so a tampered or uncertified entry can never appear as certificate-checked.

**Tools.** `prover/scripts/fetch-cert-tools.sh` downloads cvc5 1.5.0, Ethos 0.3.0 and the matching rule files into git-ignored `.tools/`, checking a pinned SHA-256 for each. Ethos 0.3.0 is the exact commit cvc5 1.5.0 pins. `verify-prover.sh` runs the script, so missing tools fail the run rather than skipping tests.

**Code.** A new `proverlib/certificate.py` holds the screening and the two tool calls. `checker.py` and `cli.py` get small changes.

## Tests (written first)

- Pricing: 3/3 functions certificate-checked in Python and in TypeScript.
- Tampering, each expecting rejection: a changed step, a deleted step, a truncated file, an empty file, an added false assumption, a valid proof of a different query, a trusted step, an injected `include`, and an injected `reset`.
- Tool failures: missing binary, timeout, crash, unexpected output, and output that merely contains the word `correct`.
- Coverage of `div`, `mod`, negative literals, booleans, if-then-else and opaque or unfolded calls. Anything that cannot be certified is recorded in `RESULTS.md` with the reason.
- Seeded defects still give the same counterexamples, and default-mode results stay the same.

## What stays trusted

Both language front ends, the IR, the SMT encoder, the contracts themselves, Ethos and its rule files, our screening and driver code, and the Python and Node runtimes. The cache and Z3 stay trusted for results without `--certify`.

## Changes made during the build

- Proofs may not declare symbols. When a proof repeated the query's declarations, Ethos treated them as new symbols and rejected every assumption. cvc5's `--proof-print-reference` makes the proof use the query's own declarations.
- The rule files are pinned by a digest of their content, because GitHub can regenerate source archives.

## Not included

Logos, saving proof files for later re-checking, making `--certify` the default, and support for new language features.

## Sources

- cvc5 proofs: [CPC](https://cvc5.github.io/docs/latest/proofs/output_cpc.html), [Alethe](https://cvc5.github.io/docs/latest/proofs/output_alethe.html), [1.5.0 source](https://github.com/cvc5/cvc5/tree/cvc5-1.5.0)
- [Ethos 0.3.0 manual](https://github.com/cvc5/ethos/blob/ethos-0.3.0/user_manual.md), [Logos](https://github.com/cvc5/logos), [Carcara](https://github.com/ufmg-smite/carcara), [Z3 release notes](https://github.com/Z3Prover/z3/blob/master/RELEASE_NOTES.md)
