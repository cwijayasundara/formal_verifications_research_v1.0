# Threat Model — Polyglot Contract Prover

> Adapted from [`anthropics/rattle` `rattle/docs/THREAT_MODEL.md`](https://github.com/anthropics/rattle/blob/main/rattle/docs/THREAT_MODEL.md) (Apache-2.0). Rattle is a research preview — not maintained, not accepting contributions, not security audited. **No Rattle or AnTT code is vendored, linked, installed, or executed here.** Only the threat-model structure, terminology, and agent-friendliness principles (no mutable goal state, opaque-by-default definitions with controlled unfolding, declaration-level caching, trusted-frontend honesty) are reused. The guarantees below are for this prover, not for Rattle.

Given a correct trusted base, this prover is designed so a `proved` result means the declared contract holds for all inputs in the verified subset, without reading Z3's internal reasoning, and without silent passes for unsupported constructs.

## What a proved result guarantees

Assuming the trusted base below is correct, for a function checked in the verified subset with status `proved`:

- For every mathematical-integer / boolean parameter value satisfying all declared `requires` clauses, the pure body expression satisfies all declared `ensures` clauses (with `result` bound to the body value).
- The subset has no loops, recursion, exceptions, mutation, globals, or I/O, so a verified result is a statement about total expressions on mathematical integers/booleans; no runtime exceptions exist inside the subset semantics.
- Calls to other module functions are **opaque by default**: the caller is proved using each callee's declared contract. This assume-guarantee step is sound only if each callee is itself proved (or accepted as trusted) under the same contract; the module report shows callee statuses separately.
- Every call the body can execute satisfies the callee's `requires` clauses. Calls that appear only inside contract expressions are not executed and are not checked; outside the callee's precondition they are unconstrained terms.
- In TypeScript, a comment that looks like a contract but is not a valid one directly above a function is a `malformed_contract` error. The detection is a pattern match on contract-like comments, so prose that does not resemble a contract is still ignored.
- Unsupported constructs (`unsupported_*` diagnostics), solver `unknown`, timeouts, errors, and missing preconditions/ensures are **never** reported as `proved`.

## What is trusted

- **Z3 (4.16.0, pinned in `.tools/`)**: an unverified SMT solver. The prover trusts its `unsat` answer. There are **no proof terms or checked certificates** yet; Z3 is an oracle, not a kernel.
- **Frontends / lowering to IR**: Python 3.15 `ast`/CPython and the TypeScript 5.9.3 compiler parser, plus `proverlib.py_frontend`, `proverlib.ts_bridge`, and `prover/ts/dump_ir.mjs`. A frontend bug that changes the meaning of a program or contract would verify the wrong thing — analogous to Rattle's trusted source-to-MIR frontend. Only the supported subset is modeled; rejected constructs are errors, not assumptions.
- **IR validation and SMT encoding**: `proverlib.ir`, `proverlib.smt`, and `proverlib.z3_runner`. In particular, lowering relies on: Python `int` and TypeScript `bigint` modeled as mathematical integers; JS `number`/floats rejected; floor division/modulo modeled by SMT `div`/`mod` only with a **positive integer literal** divisor (where Z3 matches floor semantics); no variable shadowing; module-local calls only.
- **Specifications/definitions**: the `requires`/`ensures` clauses themselves, including imported/assumed callee contracts. A weaker or wrong contract can prove a wrong program; `prover/tests/test_evaluation.py` includes a weakened-contract witness. Spec quality belongs to humans and intent artifacts, not to the prover.
- **Cache and build**: `--cache-dir` entries keyed by SHA-256 content hashes, treated as trusted storage. A tampered cache directory can return a false `proved`; use `--no-cache` for high-assurance runs. The Python/Node runtimes, OS, and pinned toolchain are trusted.
- **Z3 invocation**: the driver that invokes Z3 and parses its status/model is trusted.

## What is not claimed

- **No certificate checking**: a `proved` result is "Z3 returned `unsat` for this encoding", not a recheckable proof object. Kernel-checked proof certificates are future work.
- **No claims about**: time, memory usage, stack overflow, side channels, liveness, or IO.
- **Outside the subset**: strings, floats/`number`, collections, classes/objects, decorators other than contracts, imports, mutation, loops, recursion, exceptions, async, metaclasses, monkey-patching, `eval`, FFI, and any runtime behavior of CPython/Node are not modeled or verified.
- **Not verified**: module-level code other than contract decorators/comments; callee bodies when opaque; cross-module calls; cache integrity; Z3 soundness; frontend correctness; the mathematical semantics of the source languages beyond the pinned subset rules.
- **No production claim**: this is a demonstration prototype for pure decision logic, not an audit of arbitrary Python/TS code.

## Assumptions

- Inputs are mathematical integers/booleans within declared `requires`; Python has arbitrary precision, TypeScript verified code uses `bigint` only. TypeScript `bigint` literals above `2^53-1` are rejected (the IR encodes integer literals as JSON numbers).
- Functions are pure, non-recursive, module-local, and use only the supported statements/expressions.
- Division/modulo divisor is a positive integer literal; no overflow/representation concerns exist in the modeled integer semantics.
- The Z3 binary is the pinned one from `reference/scripts/fetch-tools.sh` (Verus toolchain); `Z3_BIN`/`--z3` overrides are trusted.
- No hostile source files, dependencies, build scripts, or cache directories; no attacker on the build machine.

## Run the system

A `proved` result never means "stop testing." Pair proofs with the repository's empirical layers — property/differential tests, TLA+ trace replay, DST, and boundary fuzzing — and execute the actual program. The Python example is importable and runnable (`proverlib.contracts` decorators are no-ops at runtime); the TypeScript example uses the prover builtin `floorDiv` and needs a runtime shim to execute directly. Proofs do not cover the trusted boundary around the verified subset.
