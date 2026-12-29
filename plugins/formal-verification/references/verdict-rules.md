# Verdict Rules (implemented by `scripts/proof_pack.py`)

`proof_pack.py` reads current files in `verification/<name>/` and computes one verdict per module and an overall verdict. A model's message is never evidence.

## Inputs

- `evidence/requirements.json`: non-empty list of `{id, module, statement, critical, status, evidence, notes}`. `status` must be `proven`, `tested`, `trusted`, or `not_applicable`.
- `evidence/proof.json` (kind `proof`): captured verifier run with `exit_code`, optional `errors`, `source_hashes`.
- `evidence/model_check.json` (kind `model_check`): captured TLC/model checker run with `exit_code`, optional `violations`, `source_hashes`.
- `evidence/trace_replay.json` (kind `trace_replay`): captured replay run with `exit_code`, optional `divergences`, `source_hashes`.
- `evidence/trust.json`: output of `trust_gate.py` with `ok`, `escapes`, `trusted_boundaries`, `verified_sources`, `findings`.
- `evidence/spec_mutation.json`: output of `spec_mutate.py` with `mutants` and `summary`.
- `PLAN.json`: the plan (`plan.py validate`), its approvals and independent reviews. A module without a plan is **NOT PROVEN** (plugin 1.1.0).
- Optional `approved_equivalents.json`: list of `{id, approved_by, reviewer_model_family, reason}`. Only a person may add entries here.

## NOT PROVEN (any one fails)

1. Requirements evidence is missing or empty, or a requirement has an invalid/missing status.
2. No formal evidence file exists (`proof.json`, `model_check.json`, or `trace_replay.json`).
3. A formal evidence file has `exit_code != 0`; `proof` has `errors > 0`; `model_check` has `violations > 0`; `trace_replay` has `divergences > 0`.
4. A requirement is marked `proven` but no formal evidence file passed.
5. Any recorded source hash is stale: the tracked file is missing or its current SHA-256 differs from the recorded hash in formal or trust evidence.
6. Trust gate evidence is missing, or `ok` is false, or there are proof escapes, or a trusted boundary lacks an existing empirical test, or a verified source in trust evidence changed after the gate ran.
7. Spec-mutation evidence is missing, or a surviving mutant is not approved in `approved_equivalents.json` with a non-empty `approved_by`, `reviewer_model_family`, and `reason`.

8. The plan gate fails (`plan.py gate`): `PLAN.json` is missing or has findings; the plan is not effectively `approved` (no approval, edited after approval, or converted to draft); an evidence requirement is not in the plan; a plan requirement other than `not_applicable` has no evidence; a `prove` requirement's `entrypoint.file` is not in the passing formal evidence; a tracked file is listed by no requirement (unplanned change); `source_commit` is set and differs from HEAD.

## PARTLY PROVEN (no NOT PROVEN failures, but any)

1. A `critical` requirement is `tested` or `trusted` rather than `proven`.
2. A surviving spec mutant was accepted by a human as equivalent with an independent reviewer model family.
3. An open or reopened decision is attached to a requirement (listed in the receipt as assumed, not approved).
4. Fewer than two model families approved the plan in `readiness.reviews`.

## PROVEN (none of the above)

All gates are clean; every critical requirement is `proven`; non-critical requirements may be `proven`, `tested`, `trusted`, or `not_applicable`; no proof escapes, no unapproved survivors, no stale hashes. Trusted boundaries remain listed in the receipt for human review even in a PROVEN verdict.

## Freshness and honesty

- `capture_evidence.py` records source hashes when the command ran. Editing a verified source after capturing evidence makes the evidence stale and therefore **NOT PROVEN**.
- Zero tests executed, skipped-only suites, or hand-typed counts do not satisfy evidence. Re-run from clean with `formalize-verify`.
- The overall verdict is the worst module verdict (`NOT PROVEN` < `PARTLY PROVEN` < `PROVEN`).
