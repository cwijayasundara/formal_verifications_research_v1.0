# Polyglot Contract Prover (Python + TypeScript) — Design

**Date:** 2026-12-21
**Status:** Approved (user approved Approach 1 and asked to reuse where possible from Rattle)
**Scope:** new top-level `prover/` tool + docs + tests + evaluation; reuse existing repo harnesses

## Intent & Why

ProofLab verifies Rust pricing in place with Verus, models auth in TLA+, and mirrors both empirically in Python/TypeScript. Python has no in-place proof backend here and TypeScript's LemmaScript is only a tech preview. The next feasible step is an **agent-friendly contract/VC prover for a pure subset of Python and TypeScript**: extract annotated pure functions from each language, generate SMT verification conditions, discharge with Z3, and report deterministic, machine-readable results.

Rattle/AnTT is not usable as a dependency here (research preview, unmaintained, unaudited, Rust-like language with no Python/TS frontend, and no Lean/Dafny/AnTT installed). Following the approved recommendation, we **reuse Rattle's design and threat-model discipline**, not its code.

## Goals

1. Define a shared, minimal pure-function subset for Python and TypeScript with precise semantics.
2. Two frontends: Python `ast` and TypeScript compiler API (`typescript` package), both emitting one canonical JSON IR.
3. Verification pipeline: IR → SMT-LIB2 → Z3 (`reference/../.tools/verus-arm64-macos/z3`), with outcomes `proved`, `counterexample`, `unknown`, `unsupported`, `error` — never a silent pass.
4. Agent-friendly properties borrowed from AnTT/Rattle:
   - **No mutable goal state**: stateless per-declaration obligations, declarative contracts, deterministic JSON diagnostics with stable codes.
   - **Opaque-by-default with controlled unfolding**: calls to other verified functions use their contracts; `--unfold name` exposes the body definition.
   - **Declaration-level caching** keyed by content hashes and the unfolding set; changing an unrelated declaration does not invalidate a cached proof.
   - **Deterministic behaviour**: fixed sorting, stable JSON keys, no timestamps in results.
5. Examples: pure-subset pricing modules in Python and TypeScript, proving the same contract; seeded buggy variants caught with counterexample values.
6. Honest threat model adapted from Rattle's `THREAT_MODEL.md`, documenting what is trusted (Z3, frontends, definitions, runtime), what is not claimed (time/memory/side channels/liveness), and the "run the program" requirement.

## Non-Goals

- Not a new proof assistant kernel, dependent type theory, or cubical type theory implementation.
- Not verifying arbitrary Python/TypeScript: dynamic features (mutation, reflection, `eval`, monkey-patching, classes/metaclasses, decorators other than contracts, imports, loops, recursion, exceptions) are **explicitly rejected** with diagnostics.
- Not verifying strings/records/collections in this stage; types are `Int` (mathematical integers) and `Bool`.
- Not claiming soundness of Z3, the Python/TypeScript parsers/typecheckers, or the lowering to IR.
- Not emitting kernel-checked proof certificates yet (future work: certificates + small checker).
- No changes to existing Rust/Verus/TLA+ proofs or Phase 3 reference modules.

## Anti-Goals

- A tool that reports "proved" for unsupported constructs or unknown solver results.
- Hidden axioms or `assume` holes inside verified sources.
- Pretending SMT/`unsat` is an AnTT-style proof term when the solver is a trusted oracle.
- Overstating Python/TS semantics (e.g., treating JS `number` as mathematical integer).

## Constraints

- Python 3.15; stdlib only (unittest, ast, json, hashlib, subprocess) using the existing `.tools/py-venv` (no new Python packages).
- TypeScript compiler API from the pinned `typescript` version already used by the repo (`7.1.2`); prover TS package pins the same version and commits its lockfile; `node_modules` gitignored.
- Z3 4.16.0 binary at `.tools/verus-arm64-macos/z3`; path configurable via `Z3_BIN`/`--z3`.
- Verified subset types: Python `int`/`bool`; TypeScript `bigint`/`boolean`. Python `Int` is arbitrary precision; TS `number` is rejected (`unsupported_type`) because it is float64. TS verified arithmetic uses `bigint`.
- Division/modulo: floor semantics; divisor must be a positive integer constant (`unsupported_divisor` otherwise), because Z3's Euclidean `div`/`mod` matches Python floor division only for positive divisors.
- No new `// TRUSTED:` items in `reference/`; new tool lives under `prover/` with its own `THREAT_MODEL.md`.
- Deterministic tests only.

## Approaches Considered

1. **Agent-friendly VC prover on a pure Python/TS subset, Z3 backend (Chosen).** Uses installed Z3 + Python `ast` + TS compiler API; delivers real verification of pricing/auth-style pure logic now; kernel/proof certificates can be added later.
2. **Mini AnTT-style dependent-type kernel prototype.** Closer to the research frontier, but a homegrown kernel is a soundness risk and requires type theory/elaboration work with little practical Python/TS coverage now.
3. **Extract pure subset to Rust/Verus core.** Reuses Verus but needs a new trusted lowering and hits semantic mismatches (arbitrary-precision ints vs `u64`, JS float64); narrow fragment only.

## Reuse from Rattle / AnTT (with attribution)

No Rattle code is vendored, linked, installed, or executed. Reused design elements, from `anthropics/rattle` (Apache-2.0, research preview, unmaintained/unaudited) as summarized in this repo's research and fetched upstream docs:

- **Threat-model structure and terminology** adapted from `rattle/docs/THREAT_MODEL.md` into `prover/THREAT_MODEL.md`: "what a verified build guarantees", "what is trusted", "what is not claimed", explicit assumptions, and the warning that proofs do not cover resources/time/side channels and the program must still be run. Attribution + Apache-2.0 note included.
- **Agent-friendly proof-assistant design** from `antt/README.md`: no mutable goal state; opaque-by-default definitions with controlled unfolding; declaration-level parallel/cached checking taking unfolded callees into account; predictable deterministic elaboration.
- **Contract style**: `requires`/`ensures` obligations as in Rattle; TypeScript contract comments use `//@` (also the LemmaScript convention already referenced in the implementation plan).
- **Trusted-lowering honesty**: Rattle trusts its source-to-MIR frontend; this prover explicitly trusts both language frontends and labels them in the threat model and diagnostics.
- **"Run the system"**: proofs are paired with existing empirical layers (property tests, differential, DST, fuzzing, trace replay); the prover does not replace them.

## Design

### Package layout

```
prover/
  THREAT_MODEL.md            # adapted from Rattle THREAT_MODEL.md, with attribution
  README.md                  # purpose, subset, usage, guarantees/limits
  RESULTS.md                 # measured results for this prover
  proofcheck.py              # CLI entry point (`python prover/proofcheck.py ...`)
  proverlib/
    __init__.py
    contracts.py             # no-op Python decorators attaching contract metadata
    ir.py                    # IR constants/constructors, validation, canonical JSON, hashing
    py_frontend.py           # Python AST -> IR
    smt.py                   # IR -> SMT-LIB2
    z3_runner.py             # run Z3, parse unsat/sat/unknown + counterexample values
    cache.py                 # declaration-level content-hash cache
    checker.py               # module check: sort, dependency hashes, opaque/unfold, verify
    cli.py                   # arg parsing, deterministic JSON/human output, exit codes
    ts_bridge.py             # invoke Node TS frontend and load IR JSON
  ts/
    package.json             # typescript pinned 7.1.2, lockfile committed
    dump_ir.mjs              # TypeScript compiler API -> IR JSON
  examples/
    python/pricing.py        # verified-subset pricing (apply_coupon, shipping_fee, order_total)
    ts/pricing.ts            # same contracts in TypeScript bigint subset
    python/buggy_pricing.py  # fixture with seeded defects (tests only)
    ts/buggy_pricing.ts      # fixture with seeded defects (tests only)
  tests/                     # unittest suite (TDD)
  scripts/
    verify-prover.sh         # runs unit tests, examples, TS frontend parity
```

### Subset and semantics

- **Types:** `Int`, `Bool`. Python annotations `int`/`bool`; TS annotations `bigint`/`boolean`. Other types → diagnostic `unsupported_type`.
- **Expressions:** integer/bool literals, variables, parameters, `result` (postconditions only); unary `-`/`not`; binary `+ - * // % < <= > >= == != and or` (Python syntax; TS frontend maps `+ - *` on bigint, comparisons, `&&/||/!`); `floorDiv(a, b)` / `floorMod(a, b)` builtins in both languages (TS requires them for division); `if` expression via conditional returns (Python conditional expression `a if c else b`; TS ternary); calls to other declared functions in the same module; local immutable bindings (`x = expr` / `const x = expr`); final `return expr`. Python also allows `if/else` branches whose bodies are just `return expr` (compiled to `ite`).
- **Contracts:** Python decorators `@requires("expr")`, `@ensures("expr")` (repeatable, joined by `and`); TS leading comments `//@ requires: expr` and `//@ ensures: expr`. Postconditions use `result`.
- **Local bindings:** represented as nested `let` nodes; TS also supports `let`? Only immutable `const`/Python assignment to a fresh local; reassignment rejected (`unsupported_mutation`).
- **Rejected constructs (stable diagnostic codes):** `unsupported_statement` (loops, try/except, with, global/nonlocal, augassign, nested defs), `unsupported_expression` (attributes, subscripts, lambdas, comprehensions, await, new, template strings, regex, string/float literals), `unsupported_type`, `unsupported_import`, `unsupported_recursion` (call cycles), `unsupported_divisor` (divisor not a positive int literal), `missing_contract` (no `ensures`), `malformed_contract`, `invalid_ir`.
- **External inputs:** parameters are symbolic Ints/Bools; no globals/imports.

### Shared IR (JSON)

```json
{
  "schema": "prooflab.prover.ir.v1",
  "module": "pricing.py",
  "functions": [
    {
      "name": "apply_coupon",
      "file": "prover/examples/python/pricing.py",
      "line": 12,
      "params": [{"name": "subtotal", "type": "Int"}, {"name": "percent", "type": "Int"}],
      "return_type": "Int",
      "requires": [<expr>],
      "ensures": [<expr>],
      "body": <expr>
    }
  ]
}
```

Expression nodes: `{"kind":"int","value":N}`, `{"kind":"bool","value":true}`, `{"kind":"var","name":"x"}`, `{"kind":"call","name":"f","args":[...]}`, `{"kind":"un","op":"-"|"not","arg":e}`, `{"kind":"bin","op":"+"|"-"|"*"|"//"|"%"|"<"|"<="|">"|">="|"=="|"!="|"and"|"or","left":e,"right":e}`, `{"kind":"ite","cond":e,"then":e,"else":e}`, `{"kind":"let","name":"x","value":e,"body":e}`. Canonical JSON sorts keys for hashing.

### Verification pipeline

1. Frontend parses source → IR (or diagnostics for unsupported constructs).
2. Validate IR: types, no duplicate params, no recursion/cycles in same-module call graph, only same-module calls, division divisors positive literal constants.
3. For each function in deterministic (name-sorted) order:
   - Build dependency hashes: own declaration hash + for every reachable callee its contract hash (name/signature/requires/ensures), plus, if callee is in the unfold set, its body hash and recursively its unfolded dependencies.
   - Cache key = sha256(`prover-version` + own declaration hash + dependency hash map + sorted unfold set). If cache hit for a `proved` result, reuse it (`cache: "hit"`).
   - Emit SMT-LIB2:
     - declare function symbols `f(params) -> Int/Bool` for all reachable callees.
     - for each reachable callee: assert contract axiom `(forall (params) (=> (and requires...) (let ((result (f params))) (and ensures...))))`.
     - for each unfolded callee: additionally assert definition axiom `(forall (params) (=> (and requires...) (= (f params) body)))`.
     - declare fresh constants for target params; assert target requires; assert `(not post[result := body])`; `(check-sat)`; on `sat` `(get-value (p1 p2 ...))`.
   - Map result: `unsat` → `proved`; `sat` → `counterexample` with param values; `unknown`/timeout/parse error → `unknown` or `error` (never `proved`).
4. Cache only `proved` results (counterexamples are fast and stored optionally? Keep only proved; simpler and safe).
5. Output deterministic JSON (functions sorted by file/name; stable key order; no timestamps) or human summary; exit 0 iff all functions `proved` (cache hits included) and no diagnostics.

### CLI

`python3 prover/proofcheck.py <file> [file ...] [--unfold f1,f2] [--cache-dir DIR] [--no-cache] [--json] [--z3 PATH]`

- Default human lines: `<file>:<line> <fn>: <status>` plus counterexample values and diagnostic codes.
- `--json`: `{"schema":"prooflab.prover.report.v1","results":[...],"summary":{"proved":n,"counterexample":n,"unknown":n,"unsupported":n,"error":n}}`; each result `{file,line,name,status,hash,unfolded,cache,diagnostics,counterexample}`.
- `--unfold` applies to calls made by checked functions; unfolding a function not in the module is a `diagnostic` error `unknown_unfold`.
- Exit codes: 0 all proved; 1 any counterexample/unknown/unsupported/error; 2 CLI/usage error.

### Agent-friendly details

- No mutable goal state: no tactic scripts, no interactive session; each declaration is an independent JSON-in/JSON-out obligation.
- Opaque-by-default: callers only get callee contract axioms unless explicitly unfolded.
- Declaration-level cache: content-hash keyed; tests prove that changing an unrelated function keeps cached proofs, changing a callee contract invalidates its callers, and changing a callee body does not invalidate an opaque caller but does invalidate an unfolded caller.
- Deterministic diagnostics: stable diagnostic codes + file/line; Z3 counterexample values printed per parameter.

### Threat model

`prover/THREAT_MODEL.md` adapted from Rattle:

- **Guaranteed (assuming trusted base):** for a function in the verified subset with a proved result, for all parameter values satisfying `requires`, the mathematical-integer/boolean body satisfies `ensures` (partial correctness for terminating pure expressions; no exceptions/side effects exist in the subset). No silent passes for unsupported/unknown inputs.
- **Trusted:** Z3 (unverified SMT solver; `unsat` is trusted), Python `ast`/CPython and TypeScript `tsc` parsers/typecheckers, both frontends' lowering to IR, IR validation, the spec/contracts themselves, cache hashing (SHA-256), the Python runtime/OS, and the pinned toolchain.
- **Not claimed:** time, memory, stack overflow, side channels, liveness, floating-point/string/collection semantics, behavior of rejected constructs, proof certificates (Z3 answer is an oracle, not a checked proof term), or any property of code outside the subset.
- **Run the system:** proofs are paired with tests, DST, fuzzing, and trace replay; a proved function still needs runtime tests on the trusted boundary and end-to-end flows.

### Evaluation / verification

- Unit tests for IR, both frontends (supported + rejected constructs), SMT encoding, Z3 runner (proved/counterexample/unknown/error), cache behavior, opaque vs unfold, CLI JSON/exit codes, determinism.
- Examples: `prover/examples/python/pricing.py` and `prover/examples/ts/pricing.ts` prove all functions; cross-language canonical contract equivalence (same IR body/contracts modulo metadata).
- Seeded defects: buggy pricing fixtures produce counterexamples (exclusive cutoff, factor 101, round-up) with inputs; a weakened contract (`ensures true`) would prove (demonstrates spec quality is the human's job) — recorded as a test/evidence, not a failure.
- Script: `bash prover/scripts/verify-prover.sh` runs all prover tests, examples, TS frontend; wire into `reference/scripts/ci-local.sh` as an additional step.
- Document measured results in `prover/RESULTS.md`, update root README + watchlist mention; no fabricated claims.

## Left to the Builder

- Exact AST-walking details for Python/TS subset extraction and line/column reporting.
- Z3 model parsing format details; timeout value (e.g., 10s per check) and `unknown` reporting.
- Cache directory default (`.tools/prover-cache`) and cache file layout.
- Exact human-readable message wording; JSON schema field names fixed above.
- Whether `--unfold` accepts transitive closure or only named direct callees (named direct callees, then their own calls remain opaque unless also listed).
