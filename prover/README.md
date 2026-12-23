# Polyglot Contract Prover (Python + TypeScript)

An agent-friendly contract/verification-condition prover for a small **pure subset** of Python and TypeScript. Both frontends emit one shared JSON IR; an SMT encoder generates quantifier-free SMT-LIB2 obligations, and the repository's pinned Z3 binary discharges them. Results are `proved`, `counterexample` (with parameter values), `unknown`, or `error`; unsupported constructs are rejected with stable diagnostic codes and are never reported as proved. With `--certify`, a separate checker must also accept a proof of every obligation, so a result no longer rests on Z3 alone.

This is the pragmatic Stage 1 slice described in `docs/superpowers/specs/2026-12-21-polyglot-contract-prover-design.md`. It is not a dependent-type kernel or a general Python/TS verifier. Guarantees and assumptions are in [`THREAT_MODEL.md`](./THREAT_MODEL.md) (structure adapted from Anthropic's Rattle threat model; no Rattle code is used).

## Agent-friendly properties (borrowed from AnTT/Rattle design)

- **No mutable goal state**: declarative contracts, stateless JSON-in/JSON-out checking, deterministic diagnostics.
- **Opaque-by-default with controlled unfolding**: callers use callee contracts; `--unfold name` exposes callee bodies.
- **Preconditions are checked at call sites**: each call the body can execute must satisfy the callee's `requires` under the conditions on the path to it (`if`/`?:` branches, short-circuit `and`/`or`). A failure is a `counterexample` with a `precondition_violation` diagnostic. Calls that appear only inside contracts are not executed and carry no obligation.
- **Declaration-level cache**: content-hash keys include the function, callee contracts, and only the unfolded bodies; changing an unrelated function keeps cached proofs, changing a callee contract invalidates callers, and changing a callee body does not invalidate an opaque caller.
- **Deterministic output**: sorted results/diagnostics, stable JSON keys, no timestamps.
- **Honest outcomes**: `unknown`/`error`/`unsupported` are distinct from `proved`; weakened contracts are the human's responsibility (see threat model).

## Verified subset

- **Types**: `Int` (mathematical integers) and `Bool`. Python uses `int`/`bool`; TypeScript uses `bigint`/`boolean` (JS `number` rejected; `bigint` literals above `2^53-1` are rejected because IR integers are JSON numbers in this stage).
- **Expressions**: integer/bool literals, variables, `+ - * // %` (floor semantics; divisor must be a positive integer literal), comparisons, `and/or/not` (Python) or `&&/||/!` (TS), `if/else` expressions or `?:`, `floorDiv`/`floorMod` builtins, calls to other functions in the same file, fresh immutable local bindings, final `return`.
- **Contracts**: Python decorators `@requires("...")` / `@ensures("...")` (from `proverlib.contracts`, no-ops at runtime); TypeScript leading comments `//@ requires: ...` and `//@ ensures: ...`; postconditions use `result`. TypeScript contract comments go on their own lines directly above the function; a contract-like comment that is misspelled, misplaced, or in another comment style (`//@ ensure:`, `// @ensures:`, `/*@ ... */`) is reported as `malformed_contract`, never ignored.
- **Rejected** (stable codes): imports, loops, recursion/cycles, mutation/reassignment, try/except, classes/objects, strings, floats/`number`, attributes/subscripts, lambdas/comprehensions, async, malformed contracts (`unsupported_import`, `unsupported_statement`, `unsupported_expression`, `unsupported_type`, `unsupported_recursion`, `unsupported_divisor`, `missing_contract`, `malformed_contract`, `invalid_ir`, `unbound_variable`, `frontend_error`, `no_functions`).

## Layout

```
prover/
  proofcheck.py          CLI entry point
  proverlib/             IR, Python frontend, SMT encoder, Z3 runner, certificates, cache, checker, CLI
  ts/dump_ir.mjs         TypeScript compiler API frontend (typescript 5.9.3 pinned)
  examples/python/       pricing.py (proved) + buggy_pricing.py (seeded defects)
  examples/ts/           pricing.ts (proved) + buggy_pricing.ts (seeded defects)
  tests/                 unittest suite (96 tests)
  scripts/verify-prover.sh
  scripts/fetch-cert-tools.sh      pinned cvc5, Ethos and proof rules for --certify
  scripts/measure-certificates.py  proof sizes and timings
  THREAT_MODEL.md        Rattle-adapted threat model
  RESULTS.md             measured results
```

## Usage

```bash
# From the repo root
PYTHONPATH=prover .tools/py-venv/bin/python prover/proofcheck.py prover/examples/python/pricing.py --no-cache --json
PYTHONPATH=prover .tools/py-venv/bin/python prover/proofcheck.py prover/examples/ts/pricing.ts --no-cache --json
PYTHONPATH=prover .tools/py-venv/bin/python prover/proofcheck.py prover/examples/python/pricing.py --unfold apply_coupon
bash prover/scripts/fetch-cert-tools.sh
PYTHONPATH=prover .tools/py-venv/bin/python prover/proofcheck.py prover/examples/python/pricing.py --certify --json
bash prover/scripts/verify-prover.sh
```

`proofcheck.py <files...> [--unfold a,b] [--cache-dir DIR] [--no-cache] [--json] [--z3 PATH] [--timeout SECONDS] [--certify] [--cert-tools DIR]`

- Exit 0 iff every function is `proved`, results are non-empty, and there are no diagnostics.
- Exit 1 on counterexample/unknown/error/unsupported/diagnostics.
- Exit 2 on usage errors (missing file, unsupported extension).
- Default cache dir: `.tools/prover-cache` (`PROVER_CACHE_DIR` overrides); cache stores only `proved` results. `--no-cache` bypasses it.
- Default Z3: `.tools/verus-arm64-macos/z3` (`Z3_BIN` or `--z3` overrides).

### Certificate-checked results (`--certify`)

By default `proved` means that Z3 answered `unsat`. With `--certify`, cvc5 1.5.0 also writes a proof for each obligation and Ethos 0.3.0 checks it against the same query. A function is `proved` only if every proof is accepted.

- Every JSON result has `certificate_checked`. When it is `true`, `certificate` names the solver, the checker and the number of obligations.
- Anything else is not `proved` and exits 1: `certificate_missing` and `certificate_incomplete` give `unknown`; `certificate_rejected` and `certificate_tool_error` give `error`.
- `--certify` ignores the cache. `--timeout` applies to each solver and checker run.
- Tools: `.tools/cert` (`PROVER_CERT_TOOLS` or `--cert-tools` overrides). `verify-prover.sh` downloads them if they are missing.
- Limit: a parameter named after an SMT function, such as `div`, gives `certificate_missing`, because cvc5 refuses the name. Rename the parameter.

## Measured results

See [`RESULTS.md`](./RESULTS.md): 96 prover tests pass; Python and TypeScript pricing examples prove 3/3 functions each; the 3 seeded defects per language are caught with concrete counterexamples; cache and opaque/unfold behavior are covered by tests. All 5 pricing obligations per language are certificate-checked with `--certify`.

## Limits

This stage verifies only the pure subset and trusts both frontends, the IR/SMT encoder and the contracts. It also trusts Z3 and the cache by default, or Ethos and its rule files with `--certify`. Python/TypeScript runtime behavior, strings, floats, collections, loops, recursion, and cross-module calls are out of scope. Use `--certify` for high-assurance runs and pair proofs with tests/DST/fuzzing/trace replay. The TypeScript example uses the prover builtin `floorDiv` and needs a runtime shim to execute directly; the Python example is runnable as ordinary Python.
