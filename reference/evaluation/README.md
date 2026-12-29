# Seeded-Defect Evaluation Methodology

This directory contains a **seeded** defect benchmark, not historical production incidents. It exists to measure which verification layer catches each defect class.

- `defects.json`: 12 single-edit defects (6 pricing, 6 auth) applied to a scratch copy of `reference/`. Each defect names its decision-card origin (or public boundary-condition pattern) and its intended detection layer.
- **v1 empirical stage:** `cargo test --test property --test differential --test auth_tests --test trusted_boundary`. Example-based `unit_baseline` tests are excluded from the benchmark stage because Task 9 prunes four tests strictly superseded by the formal proof; the durable empirical layer is the property/differential/auth/boundary suite.
- **v2 formal stage:** v1 result OR pricing defects caught by `cargo verus verify` OR auth defects caught by `cargo test --test trace_replay` (TLA+-generated traces).
- **Clean baseline:** the unmodified crate must pass every stage (no false positives).

Run: `python3 reference/scripts/eval-layers.py --stage all`

## Evaluator-agent arm (not part of CI)

`python3 reference/scripts/eval-reviewer.py` gives each defect, plus the two clean modules, to a fresh Claude reviewer with no tools. It sees the plain-language intent, the decision cards and the code, but not the tests, the Verus contracts or `REVIEW.md`. It calls a paid model and is not deterministic. Raw reviews are in `reviewer-raw.json`.

Run on 2026-12-26 with Opus 5.6 and Sonnet 5.6, three runs each (84 reviews, 0 errors). A defect counts as caught only if an `important` finding describes that defect.

- **11 of 12 defects caught, in all six runs.** P3 (rounding) was approved in all six.
- **Clean auth:** approved in all six. **Clean pricing:** blocked in all six, over rounding.
- **P3 and the clean-pricing objection have one cause.** The intent says "the discount is rounded down"; the contract floors the discounted total, which rounds the discount up. P3's edit happens to implement the first reading exactly. The intent artifact is ambiguous, so neither result is purely a reviewer error.

Limits: small modules, single-edit defects, explicit decision cards, doc comments that restate the rules, and two models from one family.

## Layer results

Output is written to `layer-results.json`. The harness fails if the clean baseline fails or if any defect is missed by v2; expected-to-pass v1 detection is recorded, not hidden.
