# Polyglot Contract Prover — Measured Results

Environment: macOS arm64, Python 3.15.2 (`.tools/py-venv`), Node 26.13.0, TypeScript 5.9.3 (`prover/ts`), Z3 4.16.0 at `.tools/verus-arm64-macos/z3`. Measured on 2026-12-21; the test suite and call-site checks were re-measured on 2026-12-22 (prover version 0.2.0).

## Test suite and verification script

Command: `bash prover/scripts/verify-prover.sh`

- **62 prover tests pass** (`unittest`, deterministic; 43 on 2026-12-21 before the call-site precondition and contract-comment checks): Python frontend, TypeScript frontend, SMT encoding/Z3 checking, cache/opacity, CLI, evaluation fixtures.
- Clean examples exit 0: Python `pricing.py` **3/3 proved**; TypeScript `pricing.ts` **3/3 proved**.
- Buggy examples exit 1: Python `buggy_pricing.py` **3 counterexamples**; TypeScript `buggy_pricing.ts` **3 counterexamples**.

## Cross-language parity

`prover/tests/test_ts_frontend.py::test_cross_language_ir_parity` parses `examples/python/pricing.py` and `examples/ts/pricing.ts` and compares canonical IR for the three function pairs (after mapping camelCase names to snake_case call names): `requires`, `ensures`, and `body` IR are identical.

## Seeded defects (counterexamples)

Command: `PYTHONPATH=prover .tools/py-venv/bin/python prover/proofcheck.py prover/examples/python/buggy_pricing.py --no-cache --json` (and the TS equivalent)

| Defect | Python function | Counterexample | TypeScript function | Counterexample |
| --- | --- | --- | --- | --- |
| Exclusive `$50` cutoff (`>` instead of `>=`) | `shipping_fee_exclusive` | `total=5000` | `shippingFeeExclusive` | `total=5000` |
| Coupon factor `101 - percent` | `apply_coupon_factor` | `subtotal=100, percent=0` | `applyCouponFactor` | `subtotal=100, percent=0` |
| Round half up (`+99 // 100`) | `apply_coupon_round_up` | `subtotal=2, percent=23` | `applyCouponRoundUp` | `subtotal=2, percent=23` |

Summary for each buggy file: `proved=0 counterexample=3 diagnostics=0`.

## Cache and opaque/unfold evidence

- Cache demo (`prover/examples/python/pricing.py --json --cache-dir <dir>` twice): run 1 `cache=miss` ×3, run 2 `cache=hit` ×3, both `proved=3`.
- `prover/tests/test_cache_opacity.py` covers: unrelated function changes keep cached callers; callee contract changes invalidate callers (opaque and unfolded); callee body changes do not change the opaque caller key but do change the unfolded caller key; counterexamples are not cached; corrupt cache entry is ignored.
- `prover/tests/test_evaluation.py::test_opaque_vs_unfold_changes_proof`: with callee contract `ensures result >= 0`, body `return 5`, caller contract `ensures result == 5`: opaque check gives caller `counterexample`; with `--unfold callee` the caller is `proved`.

## Call-site preconditions and contract comments (2026-12-22)

- `prover/tests/test_preconditions.py`: a caller that breaks a callee's `requires` gets `counterexample` plus `precondition_violation`, even when its own postcondition holds. Covers guards, short-circuit operators, unused and nested calls, unfolding, caching, and TypeScript.
- `prover/tests/test_ts_contract_comments.py`: 12 near-miss comment forms (for example `//@ ensure:` and `// @ensures:`) and misplaced contracts are reported as `malformed_contract`; a contract inside a block comment is not active.
- Before 0.2.0, a broken precondition gave no diagnostic and a misspelled TypeScript contract comment was silently ignored.

## Spec-quality evidence

`test_weakened_contract_proves_buggy_body_as_spec_gap_evidence`: a function with `ensures result >= 0` and body `return x + 1` proves — a deliberately weak contract admits a body that would fail a stronger spec. Specs are human-owned (see `THREAT_MODEL.md`).

## CLI determinism and usage

- `--no-cache --json` on `examples/python/pricing.py` run twice produces byte-identical JSON; results sorted by file/line/name; report schema `prooflab.prover.report.v1`.
- Exit codes: 0 all proved; 1 counterexample/unknown/error/diagnostics; 2 usage errors (missing file, unsupported extension).
- Unsupported constructs (`for`, `while`, `try`, `import`, attribute access, strings/floats, lambdas/comprehensions, JS `number`, `let`, etc.) produce diagnostics and exit 1; `x // 0`, `x % -2`, `x // x` produce `unsupported_divisor`.

## Honest limits

- No proof certificates: `proved` means Z3 returned `unsat` for the encoding; Z3 4.16.0 is trusted.
- Frontends, IR validation, SMT encoding, cache storage, Python/Node runtimes, and the specs themselves are trusted.
- Subset only: pure functions over mathematical integers and booleans; module-local calls; positive literal divisors; no loops/recursion/strings/floats/collections/imports/effects. TypeScript verified code uses `bigint`; JS `number` is rejected.
- The TypeScript example uses the prover builtin `floorDiv`, so it needs a runtime shim to execute directly; the Python example is importable/runnable with no-op contract decorators.
- A weakened contract can prove a wrong program (demonstrated above); intent artifacts + spec mutation + human review remain required.
