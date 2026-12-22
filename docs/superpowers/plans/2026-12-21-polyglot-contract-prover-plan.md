# Polyglot Contract Prover (Python + TypeScript) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `prover/` — an agent-friendly contract/VC verifier for a pure Python + TypeScript subset using a shared JSON IR and the installed Z3 binary, with opaque-by-default calls, controlled unfolding, declaration-level caching, deterministic JSON diagnostics, and a Rattle-adapted threat model.

**Architecture:** Python `ast` and TypeScript compiler API frontends extract pure functions with `requires`/`ensures` contracts into one canonical JSON IR. An SMT encoder ground-instantiates callee contracts (opaque) or bodies (`--unfold`), checks each function with Z3, and reports `proved`/`counterexample`/`unknown` plus diagnostics. Content-hash declaration caching keys on own declaration + callee contracts + unfolded bodies.

**Tech Stack:** Python 3.15 stdlib only in `.tools/py-venv`; Z3 4.16.0 at `.tools/verus-arm64-macos/z3`; TypeScript 7.1.2 compiler API via `prover/ts/package.json`; `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-21-polyglot-contract-prover-design.md`

## Global Constraints

- Types in subset: `Int`/`Bool` (`int`/`bool` in Python; `bigint`/`boolean` in TS; JS `number` rejected).
- Division/modulo floor semantics; divisor MUST be a positive integer literal, else diagnostic `unsupported_divisor`.
- Unsupported constructs rejected with stable diagnostic codes; never reported as proved.
- Outcomes: `proved` (Z3 `unsat`), `counterexample` (Z3 `sat` + param values), `unknown`, `error`; unsupported frontend constructs are diagnostics.
- No new Python dependencies; no new Rust dependencies; TS uses pinned `typescript@7.1.2` and commits `prover/ts/package-lock.json`; `prover/ts/node_modules/` gitignored.
- Cache dir default `<repo>/.tools/prover-cache` (gitignored via `.tools/`); cache only `proved` results; deterministic content (no timestamps).
- No modifications to `reference/src/pricing.rs`, `reference/verification/tla/`, or existing tests.
- Deterministic output and tests; no sleeps, no unseeded randomness.
- Threat model adapted from Rattle `THREAT_MODEL.md` with attribution (no Rattle code vendored/executed).
- Do not add `// TRUSTED:` comments under `reference/`; prover has its own `prover/THREAT_MODEL.md`.

## Review Focus

- Let-inlining and variable scoping: Python/TS local bindings must not capture/shadow params; duplicate local/param names rejected (`invalid_ir`) before SMT encoding.
- Opaque caller proofs must depend only on callee contracts: changing a callee body must NOT invalidate opaque caller cache or proof; `--unfold` must expose the body and change results/cache.
- Z3 result handling: `unknown`/timeout/nonzero exit/empty output must map to `unknown`/`error`, never `proved`; missing Z3 binary must be a clear error.
- Counterexample values must be parseable for negative ints and booleans (e.g. `(- 5)` / `true`), reported deterministically.
- Frontends must reject JS `number`, Python floats/strings, loops, mutation, imports, recursion with correct diagnostic codes and 1-based line numbers.
- CLI must exit nonzero on any diagnostic/counterexample/unknown/error and produce byte-identical JSON across repeated runs (with cache disabled or on first run).
- Positive-divisor restriction: `x // 0`, `x % 0`, variable/negative divisors rejected with `unsupported_divisor`; C-style truncation must never be modeled.

---

### Task 1: Core IR, Python frontend, SMT encoder, Z3 runner, single-function checker

**Files:**
- Create: `prover/proverlib/__init__.py`
- Create: `prover/proverlib/ir.py`
- Create: `prover/proverlib/py_frontend.py`
- Create: `prover/proverlib/smt.py`
- Create: `prover/proverlib/z3_runner.py`
- Create: `prover/proverlib/checker.py`
- Create: `prover/proverlib/contracts.py`
- Create: `prover/tests/__init__.py`
- Create: `prover/tests/test_py_frontend.py`
- Create: `prover/tests/test_smt_check.py`
- Create: `prover/examples/python/pricing.py`

**Interfaces:**
- `ir.py`: `IR_SCHEMA="prooflab.prover.ir.v1"`, `REPORT_SCHEMA="prooflab.prover.report.v1"`, `PROVER_VERSION="0.1.0"`; expr constructors `int_e/bool_e/var_e/call_e/un_e/bin_e/ite_e/let_e`; `Diagnostic(code, message, file, line, function=None)` with `.to_dict()` → `{code,message,file,line}` (+ `function` when set); `canonical_json(obj)->str` (`json.dumps(sort_keys=True,separators=(",",":"))`); `sha256_hex(text)->str`; `function_decl_hash(fn)->str`; `contract_hash(fn)->str`; `body_hash(fn)->str`; `validate_function(fn, names)->list[Diagnostic]`; `validate_module(functions)->list[Diagnostic]` (duplicate names, cycles in body+spec call graph, unknown callees, unbound vars, duplicate param/local names, div/mod positive-int-literal divisor, requires no `result`, ensures uses params+`result`, body no `result`).
- `py_frontend.py`: `parse_source(source: str, display_path: str) -> tuple[list[dict], list[Diagnostic]]`; `parse_file(path: str, display_path: str | None = None)`. Supports `@requires("...")`/`@ensures("...")`, `int`/`bool` annotations, expressions: int/bool literals, names, `+ - * // %`, unary `-`/`not`, bool `and/or`, single/chain comparisons, `IfExp` (`a if c else b`), calls (user functions; builtins `floorDiv(a,b)`/`floorMod(a,b)` map to `//`/`%`); statements: fresh local `x = expr` (let chain), final `return expr`, final `if c: return a else: return b`. Reject others with codes per spec (`unsupported_statement`, `unsupported_expression`, `unsupported_type`, `unsupported_import`, `missing_contract`, `malformed_contract`, `unsupported_decorator`).
- `smt.py`: `SmtQuery(script: str, params: list[str], unfolded: list[str])`; `build_query(fn, functions_by_name, unfold_names) -> SmtQuery`; `inline_lets(expr) -> expr` (simple substitution; names unique); `encode_expr(expr) -> str` (Int/Bool SMT-LIB). Ground-instantiation encoding: let-free body/ensures; collect all call terms recursively; for each call term `(f a1..an)` declare `(declare-fun fn_f (types...) ret)`; assert instantiated contract `(=> req_subst post_subst[result := callterm])`; if `f` in unfold set also assert `(=> req_subst (= callterm body_subst))` and enqueue calls inside `body_subst` (recursive, dedup by canonical call term). Target: `(declare-const <param> <Sort>)`; assert requires; assert `(not post_subst[result := body_flat])`; `(check-sat)`. Use `(set-option :produce-models true)`; no quantifiers.
- `z3_runner.py`: `SolverResult(status, values: dict[str,str], message: str)`; `find_z3() -> str` (env `Z3_BIN` else `<repo>/.tools/verus-arm64-macos/z3`); `run_z3(script: str, params: list[str], z3_path: str, timeout_s: int = 10) -> SolverResult` — first run `[z3, "-in", f"-T:{timeout_s}"]`; `sat` → rerun same script plus `(get-value (p1 ...))` and parse `((p1 5) (p2 (- 3)))`; `unsat` → proved; `unknown`/timeout/error → unknown/error with message; missing binary raises `SolverNotFound`.
- `checker.py`: `CheckResult(name, file, line, status, hash, unfolded, cache, diagnostics, counterexample)` (dict via `.to_dict()`); `check_functions(functions, diagnostics=None, unfold=(), cache_dir=None, z3_path=None, timeout_s=10, use_cache=False) -> list[dict]` (Task 1: no cache logic yet — accept flags but always compute; Task 2 extends); statuses: `proved`/`counterexample`/`unknown`/`error`.
- `contracts.py`: no-op `requires(*exprs)` / `ensures(*exprs)` decorators that attach `__prover_requires__`/`__prover_ensures__` metadata and return the function.

- [ ] **Step 1: Write failing tests**

`prover/tests/test_py_frontend.py`: source fixtures proving extraction: pricing example parses to 3 functions with names/params/return types/contracts/body; `@requires` without string arg → `malformed_contract`; missing `ensures` → `missing_contract`; param without annotation or `float`/`str` → `unsupported_type`; `for` loop / `while` / `try` / `import os` / attribute access / subscript / string literal / float literal / lambda / list comprehension / `x += 1` / duplicate decorator → expected diagnostic codes; lines are 1-based.

`prover/tests/test_smt_check.py`: `inline_lets`; `encode_expr` for arithmetic/bool/ite/call; `x // 0`, `x // y`, `x // -2` → `unsupported_divisor` via `validate_module`; check Python pricing functions:
- `apply_coupon` → `proved`
- `shipping_fee` → `proved`
- `order_total` → `proved` (with callees opaque)
- buggy source with exclusive cutoff (`total > 5000`) or factor `101 - percent` or `(… + 99) // 100` → `counterexample` with param values present (e.g., `total` or `percent` keys)
- `ensures("result >= 0")` on `apply_coupon` → `proved`
- unsatisfiable/false ensure (`ensures("result < 0")` on identity) → `counterexample` with value `5` for input 5.

- [ ] **Step 2: Run `PYTHONPATH=prover .tools/py-venv/bin/python -m unittest discover -s prover/tests -v` and verify failures (modules missing)**

- [ ] **Step 3: Implement `ir.py`, `py_frontend.py`, `smt.py`, `z3_runner.py`, `checker.py`, `contracts.py`, and `examples/python/pricing.py`**

`prover/examples/python/pricing.py` exact:

```python
from proverlib.contracts import ensures, requires


@requires("subtotal >= 0 and percent >= 0 and percent <= 100")
@ensures("result == (subtotal * (100 - percent)) // 100")
def apply_coupon(subtotal: int, percent: int) -> int:
    return (subtotal * (100 - percent)) // 100


@requires("total >= 0")
@ensures("result == (0 if total >= 5000 else 500)")
def shipping_fee(total: int) -> int:
    return 0 if total >= 5000 else 500


@requires("subtotal >= 0 and percent >= 0 and percent <= 100")
@ensures("result == apply_coupon(subtotal, percent) + shipping_fee(apply_coupon(subtotal, percent))")
def order_total(subtotal: int, percent: int) -> int:
    discounted = apply_coupon(subtotal, percent)
    fee = shipping_fee(discounted)
    return discounted + fee
```

- [ ] **Step 4: Run `PYTHONPATH=prover .tools/py-venv/bin/python -m unittest discover -s prover/tests -v`; expect all tests pass**

- [ ] **Step 5: Commit**

```bash
git add prover/proverlib prover/tests prover/examples/python/pricing.py
git commit -m "feat: add prover IR, Python frontend, SMT encoding, and Z3 checker"
```

---

### Task 2: Opaque-by-default calls, `--unfold`, declaration-level cache

**Files:**
- Create: `prover/proverlib/cache.py`
- Modify: `prover/proverlib/checker.py`
- Create: `prover/tests/test_cache_opacity.py`

**Interfaces:**
- `cache.py`: `class Cache` with `Cache(cache_dir: str)`, `get(key: str) -> dict | None`, `put(key: str, record: dict) -> None`; files `cache_dir/<key>.json` written atomically (temp + `os.replace`), JSON sorted keys, no timestamps.
- `checker.py`: `cache_key(fn, functions_by_name, unfold_names) -> str` (payload: `{version, function: canonical decl, deps: {callee: {contract: contract_hash, [body: body_hash, deps: ...] when callee in unfold}}, unfold: sorted relevant unfold names}`; only unfolded callees contribute body/deps; `unfold` only includes reachable names); `check_functions(..., use_cache=True)` returns result with `cache: "hit"|"miss"`, caches only `proved` results keyed by `cache_key`; hit returns same status/hash/unfolded/counterexample (counterexample never cached so cache hit only for proved).

- [ ] **Step 1: Write failing tests in `prover/tests/test_cache_opacity.py`**

Fixture module (Python source string parsed via `py_frontend.parse_source`) with `callee`, `caller`, `unrelated`:
- First run with cache dir → all `proved`, `cache == "miss"`; second run identical → `cache == "hit"` for all.
- Change `unrelated` body → previous caller still cache hit; changed function miss/proved.
- Change callee body to a wrong implementation but keep its contracts + still prove? To observe invalidation differences: change callee body (e.g., same contract-satisfying body variation) → opaque `caller` remains cache hit; with `unfold` set containing callee, caller cache key changes (miss) and still proved (or if changed body violates caller proof? use another fixture: callee contract `ensures result == 5` body `return 5`; caller ensures `result == 5`; change callee body to `return 6` → callee itself fails verification (counterexample), opaque caller cache still hit? Wait caller's proof assumed callee contract; if callee no longer proved, module check reports callee counterexample; caller opaque proof still valid relative to contract; cache hit okay. Test cache key directly instead: `cache_key` changes for unfolded caller when callee body changes, unchanged for opaque caller; and changes for both when callee contract changes).
- Missing `--unfold` name: handled in CLI Task 3; `check_functions` with unfold name not in module should raise/return diagnostic? Keep: `check_functions` ignores unknown unfold names; CLI validates.
- Cache invalidation on target change.
- Cache stores only proved: counterexample function not cached (second run still computes / counterexample returned, cache "miss").

- [ ] **Step 2: Run tests; verify failure (`proverlib.cache` missing / cache flags ignored)**

- [ ] **Step 3: Implement `cache.py` and extend `checker.py`**

- [ ] **Step 4: Run prover tests; expect all pass**

- [ ] **Step 5: Commit**

```bash
git add prover/proverlib/cache.py prover/proverlib/checker.py prover/tests/test_cache_opacity.py
git commit -m "feat: add opaque unfolding and declaration-level cache to prover"
```

---

### Task 3: CLI, deterministic JSON report, diagnostics, exit codes

**Files:**
- Create: `prover/proverlib/cli.py`
- Create: `prover/proofcheck.py`
- Create: `prover/proverlib/ts_bridge.py` (stub raising clear diagnostic until Task 4)
- Create: `prover/tests/test_cli.py`

**Interfaces:**
- `cli.py`: `main(argv: list[str] | None = None) -> int`; args `<file>...`, `--unfold a,b`, `--cache-dir DIR`, `--no-cache`, `--json`, `--z3 PATH`, `--timeout SECONDS` (default 10); extensions: `.py` → `py_frontend.parse_file`, `.ts` → `ts_bridge.parse_file`; unknown extension → exit 2 usage error; `--no-cache` → `use_cache=False`.
- Report JSON (`sort_keys=True, indent=2`): `{"schema": REPORT_SCHEMA, "results": [...sorted by (file, line, name)], "diagnostics": [...sorted by (file, line, code, message)], "summary": {"proved": n, "counterexample": n, "unknown": n, "error": n, "diagnostics": n}}`.
- Result dict: `{name, file, line, status, hash, unfolded: sorted list, cache: "hit"|"miss", diagnostics: [], counterexample: dict|null}`.
- Diagnostics include frontend unsupported diagnostics and CLI-level `unknown_unfold` / `no_functions` / `frontend_error`; exit 0 iff `summary.proved == len(results)` and `summary.diagnostics == 0` and `len(results) > 0`; exit 1 on verification failure/diagnostics; exit 2 on usage errors.
- Human (non-JSON) output: one line per result `<file>:<line> <name>: <status>` plus `counterexample: k=v` and diagnostic lines; summary line.
- `ts_bridge.parse_file(path, display_path) -> tuple[list, list]` placeholder error diagnostic `frontend_error` (Task 4 replaces).

- [ ] **Step 1: Write failing tests in `prover/tests/test_cli.py`**

Using `subprocess.run([sys.executable, "prover/proofcheck.py", ...], cwd=repo_root, capture_output=True, text=True)`:
- `--json prover/examples/python/pricing.py --no-cache` → exit 0; JSON parses; schema, 3 results sorted, all `proved`, summary counts, deterministic byte-identical output across two runs.
- Buggy fixture file → exit 1; JSON has `counterexample` status; human output mentions counterexample.
- Unsupported construct fixture → exit 1; diagnostics with expected code; no result reported `proved`.
- `--unfold apply_coupon` still exit 0; unfolded field for `order_total` contains `apply_coupon` (and results cache field present).
- `--unfold nosuch` → exit 1 with diagnostic `unknown_unfold`.
- Unknown extension `.txt` → exit 2.
- Missing file → exit 2 (or 1?) choose exit 2 usage error.
- `--cache-dir tmp` twice: second JSON shows `cache:"hit"` for all results.
- Empty Python file (no functions) → exit 1 with `no_functions` diagnostic.

- [ ] **Step 2: Run tests; verify failures (CLI missing)**

- [ ] **Step 3: Implement `cli.py`, `ts_bridge.py` stub, and `prover/proofcheck.py` (`sys.path` insert so `python3 prover/proofcheck.py` works; calls `cli.main()`)**

- [ ] **Step 4: Run prover tests; expect all pass**

- [ ] **Step 5: Commit**

```bash
git add prover/proverlib/cli.py prover/proverlib/ts_bridge.py prover/proofcheck.py prover/tests/test_cli.py
git commit -m "feat: add prover CLI with deterministic JSON diagnostics"
```

---

### Task 4: TypeScript frontend + TS pricing example + cross-language parity

**Files:**
- Create: `prover/ts/package.json` (`"type":"module"`, `"private":true`, devDependencies `"typescript": "7.1.2"`)
- Create: `prover/ts/package-lock.json` (generated by `npm install`; commit)
- Create: `prover/ts/dump_ir.mjs`
- Modify: `prover/proverlib/ts_bridge.py` (invoke `node <prover>/ts/dump_ir.mjs <abs path> <display path>`, parse stdout JSON; on nonzero exit/invalid JSON → diagnostic `frontend_error`)
- Create: `prover/examples/ts/pricing.ts`
- Create: `prover/tests/test_ts_frontend.py`
- Modify: `.gitignore` (add `prover/ts/node_modules/`)

**Interfaces:**
- `dump_ir.mjs` CLI: `node dump_ir.mjs <file.ts> [displayPath]` → stdout `{"functions":[...],"diagnostics":[...]}`. Uses `typescript` compiler API: top-level `FunctionDeclaration` only (export allowed); `//@ requires: expr` / `//@ ensures: expr` leading line comments; params/return types `bigint`/`boolean` only (`number`/others → `unsupported_type`); body: `const x = expr;` bindings, final `return expr;`, `if/else` with both branches returning expressions (→ `ite`); expressions: bigint literals (`5000n`), boolean literals, identifiers, `floorDiv`/`floorMod` builtin calls → IR `//`/`%`, user function calls, `+ - *` on bigint, comparisons `< <= > >= == === != !==`, `&& || !`, unary `-`, `?:` conditional; reject strings/templates/`number` literals/floats/objects/arrays/property access/loops/try/let/assignments/arrow functions/imports with stable codes (`unsupported_statement`, `unsupported_expression`, `unsupported_type`, `unsupported_import`, `missing_contract`, `malformed_contract`). Lines 1-based. Use displayPath as `file` in IR; module = basename or display path.
- `examples/ts/pricing.ts` exact semantics mirroring Python pricing with camelCase names:
  `applyCoupon(subtotal: bigint, percent: bigint): bigint`, `shippingFee(total: bigint): bigint`, `orderTotal(subtotal: bigint, percent: bigint): bigint` using `floorDiv`, `requires`/`ensures` comments mirroring Python contracts (inequalities/equality; `0n`, `5000n`, `100n`, `500n`).
- `ts_bridge.parse_file(path, display_path=None)`.

- [ ] **Step 1: Scaffold `prover/ts/package.json`, run `cd prover/ts && npm install --no-audit --no-fund` to create lockfile; verify `node -e "import('typescript').then(m=>console.log(m.version))"` prints 7.1.2**

- [ ] **Step 2: Write failing tests in `prover/tests/test_ts_frontend.py`**

- `ts_bridge.parse_file("prover/examples/ts/pricing.ts")` yields 3 functions with expected params/returns/contracts/bodies.
- Cross-language parity: parse Python and TS pricing; for pairs `(apply_coupon, applyCoupon)`, `(shipping_fee, shippingFee)`, `(order_total, orderTotal)` compare canonical contract/body structure after renaming TS function names to snake_case in calls (`applyCoupon`→`apply_coupon`, `shippingFee`→`shipping_fee`, `orderTotal`→`order_total`), ignoring file/line/name; expect equal `requires`, `ensures`, `body` IR.
- TS frontend rejects `number` literal/type (`unsupported_type`/`unsupported_expression`), `let x = ...`, loop, string, template, `any` type, missing ensures, malformed contract, import.
- Check TS pricing through `check_functions` (or via CLI) → all `proved`; TS buggy fixture (exclusive cutoff `total > 5000n`) → `counterexample`.
- TS function calling another TS function (`orderTotal`) proves with opaque callees.

- [ ] **Step 3: Run tests; verify failure (dump_ir missing / stub bridge)**

- [ ] **Step 4: Implement `prover/ts/dump_ir.mjs`, `ts_bridge.py`, `examples/ts/pricing.ts`, `.gitignore` entry**

- [ ] **Step 5: Run prover tests + CLI on TS pricing; expect all pass**

- [ ] **Step 6: Commit**

```bash
git add .gitignore prover/ts prover/proverlib/ts_bridge.py prover/examples/ts/pricing.ts prover/tests/test_ts_frontend.py
git commit -m "feat: add TypeScript frontend and cross-language pricing parity"
```

---

### Task 5: Evaluation fixtures, verify script, CI wiring

**Files:**
- Create: `prover/examples/python/buggy_pricing.py` (seeded defects: exclusive cutoff `>=`→`>`, factor `101 - percent`, round-up `(… + 99) // 100`; each function with contracts copied from pricing example, bodies buggy)
- Create: `prover/examples/ts/buggy_pricing.ts` (same defects in TS)
- Create: `prover/tests/test_evaluation.py`
- Create: `prover/scripts/verify-prover.sh`
- Modify: `reference/scripts/ci-local.sh` (add step `bash prover/scripts/verify-prover.sh`)

**Interfaces:**
- `verify-prover.sh`: resolves repo root, runs `cd prover/ts && [ -d node_modules ] || npm ci --no-audit --no-fund`, then `PYTHONPATH=<repo>/prover <repo>/.tools/py-venv/bin/python -m unittest discover -s <repo>/prover/tests -p 'test_*.py' -v`, then CLI over both pricing examples expecting exit 0, then CLI over buggy examples expecting exit 1 and counterexample statuses; prints summary `verify-prover: ok`.

- [ ] **Step 1: Write failing tests in `prover/tests/test_evaluation.py`**

- For each seeded bug (Python and TS), CLI/checker returns `counterexample` (not `proved`), counterexample dict has expected param key(s), and clean pricing functions prove.
- Unsupported construct fixture via CLI returns exit 1 with diagnostic and no `proved` for that function.
- Weakened contract demonstration: function with `ensures("result >= 0")` and buggy body returning wrong positive value proves (spec gap evidence) — assert `proved` and document in RESULTS (spec quality is human responsibility).
- Opaque vs unfold proof difference: fixture where caller proves only if callee contract is *wrongly weakened*? Better: callee contract is `ensures result == 5`, body returns 5; caller ensures `result == 5`; with `--unfold` and callee body changed to 6 (in-memory) → unfolded caller gets counterexample while opaque caller still proves; test via `check_functions` with functions list.

- [ ] **Step 2: Run tests; verify failure (fixtures/script missing)**

- [ ] **Step 3: Create buggy fixtures + `verify-prover.sh` + wire into `reference/scripts/ci-local.sh`**

- [ ] **Step 4: Run `bash prover/scripts/verify-prover.sh`; expect all prover tests pass + clean CLI exit 0 + buggy CLI exit 1**

- [ ] **Step 5: Commit**

```bash
git add prover/examples/python/buggy_pricing.py prover/examples/ts/buggy_pricing.ts prover/tests/test_evaluation.py prover/scripts/verify-prover.sh reference/scripts/ci-local.sh
git commit -m "test: add prover seeded-defect evaluation and CI script"
```

---

### Task 6: Docs — README, Rattle-adapted threat model, measured results

**Files:**
- Create: `prover/README.md`
- Create: `prover/THREAT_MODEL.md`
- Create: `prover/RESULTS.md`
- Modify: `README.md` (root: what is here, measured results, quick verification)
- Modify: `docs/phase3-rd-watchlist.md` (note the prover prototype in cross-language applicability/status)

**Interfaces:**
- `THREAT_MODEL.md`: adapted from `anthropics/rattle` `rattle/docs/THREAT_MODEL.md` (cite URL, Apache-2.0, research preview not deployed): what a verified result guarantees; what is trusted (Z3 unverified solver, Python ast/CPython + TypeScript compiler parser/typechecker, frontends' IR lowering, IR validation, specs/definitions, SHA-256 cache hashing, OS/toolchain); what is not claimed (time/memory/stack/side channels/liveness, strings/floats/collections, rejected constructs, proof certificates — Z3 answer is an oracle); assumptions (subset only, module-local calls, positive literal divisors, finite-precision TS uses bigint); run-the-system requirement.
- `README.md`: purpose, architecture, subset, contracts syntax, CLI usage, agent-friendly properties, Rattle reuse/attribution, guarantees/limits, verification commands.
- `RESULTS.md`: measured outputs (test counts, proved functions, counterexample fixtures, cache hit/miss evidence, TS parity, CLI determinism) — only observed numbers.
- Root README: add prover to "What is here", measured results bullet, quick verification commands.

- [ ] **Step 1: Run measurements (`bash prover/scripts/verify-prover.sh`, CLI JSON runs, cache run) and capture actual outputs**

- [ ] **Step 2: Write `THREAT_MODEL.md`, `README.md`, `RESULTS.md`, update root README + watchlist**

- [ ] **Step 3: Run `bash prover/scripts/verify-prover.sh`, `node reference/scripts/check-receipt.mjs reference/PR_RECEIPT.md`, `bash reference/scripts/tcb-audit.mjs --check`; fix failures; expect pass**

- [ ] **Step 4: Commit**

```bash
git add prover/README.md prover/THREAT_MODEL.md prover/RESULTS.md README.md docs/phase3-rd-watchlist.md
git commit -m "docs: document polyglot contract prover and Rattle-adapted threat model"
```

---

## Final Verification

1. `bash prover/scripts/verify-prover.sh` → `verify-prover: ok` (all unit tests, examples proved, buggy fixtures counterexample)
2. `PYTHONPATH=prover .tools/py-venv/bin/python prover/proofcheck.py prover/examples/python/pricing.py --no-cache --json` → exit 0, 3 proved
3. Same for `prover/examples/ts/pricing.ts` → exit 0, 3 proved
4. `python3 prover/proofcheck.py prover/examples/python/buggy_pricing.py --no-cache --json` → exit 1, counterexample statuses
5. `bash reference/scripts/verify.sh`, `bash reference/scripts/verify-py.sh`, `bash reference/scripts/verify-ts.sh`, `bash reference/scripts/ci-local.sh` → green (no regressions; includes `verify-prover.sh`)
6. `bash reference/scripts/tcb-audit.mjs --check`, `node reference/scripts/trust-gate.mjs`, `node reference/scripts/check-receipt.mjs reference/PR_RECEIPT.md` → pass
7. `git status --short` clean; all docs claims match measured `prover/RESULTS.md`
