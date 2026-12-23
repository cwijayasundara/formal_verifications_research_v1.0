# Polyglot Contract Prover — Measured Results

Environment: macOS arm64, Python 3.15.2 (`.tools/py-venv`), Node 26.13.0, TypeScript 5.9.3 (`prover/ts`), Z3 4.16.0 at `.tools/verus-arm64-macos/z3`. Measured on 2026-12-21; the test suite and call-site checks were re-measured on 2026-12-22 (prover version 0.2.0), and certificate checking was added and the test suite re-measured on 2026-12-23.

## Test suite and verification script

Command: `bash prover/scripts/verify-prover.sh`

- **96 prover tests pass** (`unittest`, deterministic; 43 on 2026-12-21, 62 on 2026-12-22, and 34 added with certificate checking): Python frontend, TypeScript frontend, SMT encoding/Z3 checking, cache/opacity, CLI, evaluation fixtures, certificates.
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

## Certificate checking (`--certify`, 2026-12-23)

Commands: `bash prover/scripts/fetch-cert-tools.sh`, then `python3 prover/scripts/measure-certificates.py --runs 20`. Both need Z3 at the default path or in `Z3_BIN`.

All five pricing obligations are certified in each language (**10 of 10**), so all three functions are `proved` with `certificate_checked: true` in Python and in TypeScript. No proof contains a trusted step.

| Function | Obligation | Proof steps | Proof bytes (Python / TypeScript) |
| --- | --- | --- | --- |
| `apply_coupon` | postcondition | 5 | 408 / 408 |
| `shipping_fee` | postcondition | 5 | 350 / 350 |
| `order_total` | call to `apply_coupon` | 19 | 1,433 / 1,431 |
| `order_total` | call to `shipping_fee` | 442 | 30,714 / 30,712 |
| `order_total` | postcondition | 5 | 622 / 620 |

The call to `shipping_fee` is the hard one. It needs `subtotal * (100 - percent) >= 0`, a product of two variables, and its proof uses cvc5's multiplication rules (`arith_mult_sign`, `arith_mult_pos`, `arith_mult_neg`).

Wall time for a full command-line run, median of 20 runs (range in brackets), on an Apple M4 Max with 64 GB and macOS 26.7.3:

| Example | `--no-cache` | `--certify` |
| --- | --- | --- |
| Python `pricing.py` | 0.100 s (0.096–0.103) | 0.307 s (0.298–0.317) |
| TypeScript `pricing.ts` | 0.223 s (0.217–0.229) | 0.427 s (0.414–0.441) |

**Tampering** (`prover/tests/test_certificate.py`). None of 14 altered or substituted inputs for the hard obligation is accepted. Thirteen are rejected: a changed rule, constant or premise; a deleted middle or final step; a truncated or empty file; an added false assumption; a valid proof of another query; the genuine proof against a weakened query; and an injected `include`, `reset` or declaration. The fourteenth uses a trusted step and is reported as `incomplete`. A further 15 malformed proof texts are refused by the screening step.

**Seeded defects.** With `--certify`, the three seeded defects per language give the same counterexamples as before, and none is marked as certificate-checked.

**Other features.** Small functions using `div`, `mod`, negative literals, booleans, if-then-else, `x * x`, local bindings and unfolded calls are also certified (`prover/tests/test_certify_mode.py`).

**Could not be certified.** A function with a parameter named `div` is `proved` by default but `unknown` with `--certify`, because cvc5 refuses to redeclare a built-in function name.

**Downloads** (macOS arm64). `fetch-cert-tools.sh` also pins Linux x86_64 and arm64 builds, which have not been run here.

| Item | Source | Bytes | SHA-256 |
| --- | --- | --- | --- |
| cvc5 1.5.0 | [release asset](https://github.com/cvc5/cvc5/releases/download/cvc5-1.5.0/cvc5-macOS-arm64-static.zip) | 37,891,847 | `6958a0816f2dffda05ba1fa576e4614fceeaf58651132c5e5100860f304694de` |
| Ethos 0.3.0 | [release asset](https://github.com/cvc5/ethos/releases/download/ethos-0.3.0/ethos-macOS-arm64.zip) | 301,421 | `676c89c4fefb9ae9d70ca21794c9e2e9f3eaa17548092c6c53f4262280f6cc18` |
| Proof rules (`proofs/eo/cpc`) | [cvc5 1.5.0 source archive](https://github.com/cvc5/cvc5/archive/refs/tags/cvc5-1.5.0.tar.gz) | 9,179,893 (archive) | `5273e9a9b388570a1dadb57c79e8c756f24fc1b15cc79242c2ae1321f7080a02` (rule files' content, see `rules_digest`) |

## Spec-quality evidence

`test_weakened_contract_proves_buggy_body_as_spec_gap_evidence`: a function with `ensures result >= 0` and body `return x + 1` proves — a deliberately weak contract admits a body that would fail a stronger spec. Specs are human-owned (see `THREAT_MODEL.md`).

## CLI determinism and usage

- `--no-cache --json` on `examples/python/pricing.py` run twice produces byte-identical JSON; results sorted by file/line/name; report schema `prooflab.prover.report.v1`.
- Exit codes: 0 all proved; 1 counterexample/unknown/error/diagnostics; 2 usage errors (missing file, unsupported extension).
- Unsupported constructs (`for`, `while`, `try`, `import`, attribute access, strings/floats, lambdas/comprehensions, JS `number`, `let`, etc.) produce diagnostics and exit 1; `x // 0`, `x % -2`, `x // x` produce `unsupported_divisor`.

## Honest limits

- Without `--certify`, `proved` means Z3 returned `unsat` for the encoding, and Z3 4.16.0 is trusted. With `--certify`, Ethos, its rule files and the certificate driver are trusted instead.
- Frontends, IR validation, SMT encoding, cache storage, Python/Node runtimes, and the specs themselves are trusted.
- Subset only: pure functions over mathematical integers and booleans; module-local calls; positive literal divisors; no loops/recursion/strings/floats/collections/imports/effects. TypeScript verified code uses `bigint`; JS `number` is rejected.
- The TypeScript example uses the prover builtin `floorDiv`, so it needs a runtime shim to execute directly; the Python example is importable/runnable with no-op contract decorators.
- A weakened contract can prove a wrong program (demonstrated above); intent artifacts + spec mutation + human review remain required.
