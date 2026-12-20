# Seeded-Defect Evaluation Methodology

This directory contains a **seeded** defect benchmark, not historical production incidents. It exists to measure which verification layer catches each defect class.

- `defects.json`: 12 single-edit defects (6 pricing, 6 auth) applied to a scratch copy of `reference/`. Each defect names its decision-card origin (or public boundary-condition pattern) and its intended detection layer.
- **v1 empirical stage:** `cargo test --test property --test differential --test auth_tests --test trusted_boundary`. Example-based `unit_baseline` tests are excluded from the benchmark stage because Task 9 prunes four tests strictly superseded by the formal proof; the durable empirical layer is the property/differential/auth/boundary suite.
- **v2 formal stage:** v1 result OR pricing defects caught by `cargo verus verify` OR auth defects caught by `cargo test --test trace_replay` (TLA+-generated traces).
- **Clean baseline:** the unmodified crate must pass every stage (no false positives).

Run: `python3 reference/scripts/eval-layers.py --stage all`

Output is written to `layer-results.json`. The harness fails if the clean baseline fails or if any defect is missed by v2; expected-to-pass v1 detection is recorded, not hidden.
