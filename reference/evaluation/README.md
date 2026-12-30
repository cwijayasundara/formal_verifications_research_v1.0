# Seeded-Defect Evaluation Methodology

This directory contains a **seeded** defect benchmark, not historical production incidents. It exists to measure which verification layer catches each defect class.

- `defects.json`: 12 single-edit defects (6 pricing, 6 auth) applied to a scratch copy of `reference/`. Each defect names its decision-card origin (or public boundary-condition pattern) and its intended detection layer.
- **v1 empirical stage:** `cargo test --test property --test differential --test auth_tests --test trusted_boundary`. Example-based `unit_baseline` tests are excluded from the benchmark stage because Task 9 prunes four tests strictly superseded by the formal proof; the durable empirical layer is the property/differential/auth/boundary suite.
- **v1 with examples (added 2026-12-29):** v1 result OR `cargo test --test pruned_examples`, the unit examples as they stood before pruning (`pruned_examples.rs`, copied into the scratch crate only). It catches 9 of 12 against 8 for v1, because one pruned test checks exactly $50.00. Recorded as `v1_with_examples`; it does not change v1 or v2.
- **v2 formal stage:** v1 result OR pricing defects caught by `cargo verus verify` OR auth defects caught by `cargo test --test trace_replay` (TLA+-generated traces).
- **Clean baseline:** the unmodified crate must pass every stage (no false positives).

Run: `python3 reference/scripts/eval-layers.py --stage all`

### Options added on 2026-12-30

- **`viable`:** each defect is built first (`cargo build`). One that does not compile is reported as unviable and left out of every count.
- **`boundaries`:** `cargo test --test boundaries`, the cases generated from the plan's input limits. It is `false` for a crate without that test.
- **`empirical`:** v1 or `boundaries`. **`v1` keeps its meaning,** so it can be compared with earlier runs.
- **`--defects PATH`** scores another defect file. The work happens in a temporary directory outside the repository, which is removed afterwards.
- **`--crate DIR`** scores another checkout's `reference` folder.
- **`--counts-only`** prints counts and nothing about any single defect. A defect that cannot be applied is counted as an error.

None of these three writes `layer-results.json`. With `--defects` or `--counts-only`, exit code 0 means the scoring finished without errors and without timeouts. It does not mean every defect was caught.

The unchanged crate is now tested first. If one of its suites fails, the run stops, because a broken suite would seem to catch everything. A command is stopped after 300 seconds. The summary gives the number of these timeouts. With any timeout the run ends with "score not reliable" and exit code 1, because a slow machine can look like a catch, or like a defect that does not compile. This holds in every mode. Without `--defects` and `--counts-only`, a known defect that does not compile also gives exit code 1. In both cases `layer-results.json` is not written. A defect that causes an endless loop also ends this way.

A held-out defect set lives outside this repository. Do not open it, and always use `--counts-only` with it. No score has been measured with these options yet (see `../RESULTS.md`).

## Evaluator-agent arm (not part of CI)

`python3 reference/scripts/eval-reviewer.py` gives each defect, plus the two clean modules, to a fresh Claude reviewer with no tools. It sees the plain-language intent, the decision cards and the code, but not the tests, the Verus contracts or `REVIEW.md`. It calls a paid model and is not deterministic. Raw reviews are in `reviewer-raw.json`.

Run on 2026-12-26 with Opus 5.6 and Sonnet 5.6, three runs each (84 reviews, 0 errors). A defect counts as caught only if an `important` finding describes that defect.

- **11 of 12 defects caught, in all six runs.** P3 (rounding) was approved in all six.
- **Clean auth:** approved in all six. **Clean pricing:** blocked in all six, over rounding.
- **P3 and the clean-pricing objection have one cause.** The intent says "the discount is rounded down"; the contract floors the discounted total, which rounds the discount up. P3's edit happens to implement the first reading exactly. The intent artifact is ambiguous, so neither result is purely a reviewer error.

Limits: small modules, single-edit defects, explicit decision cards, doc comments that restate the rules, and two models from one family.

## Coverage matrix (2026-12-29)

`python3 reference/scripts/coverage-matrix.py --md` merges `evaluation/layer-results.json`, `scenarios/order_payment/results.json` and `evaluation/reviewer-raw-corrected-intent.json` into one defect x layer table. `—` means that layer was not evaluated for that defect. Evaluator catches are graded at verdict level (every recorded review has `request_changes` with an important finding); the raw reviews do not say which seeded defect a finding describes, so no number beyond that is claimed. Tests: `python3 reference/scripts/coverage-matrix.test.py`. Since 2026-12-30 the script also prints a `boundaries` column, which stays `—` until the evaluation is run again; the table below is from 2026-12-29.

| Defect | Module | local | property | formal | simulation | evaluator | Unique layer |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P1-cutoff-exclusive | pricing | — | missed | caught | — | caught | — |
| P2-coupon-factor-101 | pricing | — | caught | caught | — | caught | — |
| P3-round-half-up | pricing | — | caught | caught | — | caught | — |
| P4-cap-boundary-skips-discount | pricing | — | missed | caught | — | caught | — |
| P5-order-total-ignores-fee | pricing | — | caught | caught | — | caught | — |
| P6-coupon-100-not-free | pricing | — | caught | caught | — | caught | — |
| A1-revoke-issued-rejected | auth | — | missed | caught | — | caught | — |
| A2-revoked-token-usable | auth | — | caught | missed | — | caught | — |
| A3-expired-token-usable | auth | — | caught | missed | — | caught | — |
| A4-usable-at-expiry-boundary | auth | — | caught | missed | — | caught | — |
| A5-refresh-from-issued-activates | auth | — | caught | missed | — | caught | — |
| A6-refresh-escalates-role | auth | — | missed | caught | — | caught | — |
| X1-early-refund-ignored | scenario | missed | — | — | caught | — | simulation |
| X2-cancel-then-publish | scenario | missed | — | — | caught | — | simulation |
| X3-capture-then-publish | scenario | missed | — | — | caught | — | simulation |
| X4-late-charge-revives-order | scenario | caught | — | — | caught | — | — |
| X5-duplicate-charge-bills-twice | scenario | caught | — | — | caught | — | — |
| X6-charge-after-refund | scenario | caught | — | — | caught | — | — |

- Defects: **18**; caught by exactly one layer: **3** (X1-early-refund-ignored, X2-cancel-then-publish, X3-capture-then-publish); caught by no layer: **0** (none).


### Evaluator re-run on the corrected intent (2026-12-29)

Command: `python3 reference/scripts/eval-reviewer.py --out reference/evaluation/reviewer-raw-corrected-intent.json`, models `claude-opus-5-6` and `claude-sonnet-5-6`, three runs each, 14 cases (12 defects, 2 clean controls): **84 reviews, 0 errors, $1.35**. Not deterministic and not part of CI. The only change since the 2026-12-26 run is the corrected pricing intent wording (`reference/verification/intent/pricing-intent.md`).

- **Defects caught in all six runs: 12 of 12** (was 11 of 12). **P3 (rounding)** changed: caught in 6/6 (was approved in 6/6), with findings naming `apply_coupon`'s ceiling division against DC-PRICING-2.
- **Clean pricing: approved in 6/6** (was blocked in 6/6 over rounding). The false block is gone.
- **Clean auth: approved in 5/6** (was 6/6). The one `request_changes` (sonnet, run 1) raises a real design point, not a seeded defect: `activate()` and `revoke()` take no `now`, so an issued token past expiry can become `Active` unless a caller called `expire_if_due` first. It is a finding for the auth plan, not a mis-grade of the seeded benchmark.
- **Limit unchanged:** small modules, single-edit defects, explicit decision cards, doc comments that restate the rules, two models from one family, verdict-level grading (the raw reviews do not identify which seeded defect a finding describes).

## Layer results

Output is written to `layer-results.json`. Older files without `viable` and `boundaries_detected` can still be read. The harness fails if the clean baseline fails, if a command times out, if a known defect does not compile, or if any defect is missed by v2; expected-to-pass v1 detection is recorded, not hidden.
