# Verdict Rules (implemented by `scripts/proof_pack.py`)

`proof_pack.py` reads current files in `verification/<name>/` and computes one verdict per module and an overall verdict. A model's message is never evidence.

## Inputs

- Every captured run (`proof`, `model_check`, `trace_replay`, `oracles`) carries `tool` and `counts` (`passed`, `failed`, `skipped`), which `capture_evidence.py` reads from the tool's own output. See "Which tools count" below.
- `evidence/requirements.json`: non-empty list of `{id, module, statement, critical, status, evidence, notes}`. `status` must be `proven`, `tested`, `trusted`, or `not_applicable`.
- `evidence/proof.json` (kind `proof`): captured verifier run with `exit_code`, optional `errors`, `source_hashes`.
- `evidence/proof.python.json`, `evidence/proof.typescript.json`: written by `prove.py`; also carry per-function `status` and the proof's `assumptions`.
- `evidence/examples.json`: worked examples run on the code and proved from the contract (`prove.py`).
- `evidence/oracles.json`: the captured test run behind every `tested` requirement.
- `verification/approvers.json`: `{"people": [{"name", "github"}]}`, kept by people. With `--base` it is read from that ref, so a change cannot add its own approver.
- `evidence/model_check.json` (kind `model_check`): captured TLC/model checker run with `exit_code`, optional `violations`, `source_hashes`.
- `evidence/trace_replay.json` (kind `trace_replay`): captured replay run with `exit_code`, optional `divergences`, `source_hashes`.
- `evidence/trust.json`: output of `trust_gate.py` with `ok`, `escapes`, `trusted_boundaries`, `verified_sources`, `findings`.
- `evidence/spec_mutation.json`: output of `spec_mutate.py` with `mutants` (each with the `tool` that checked it) and `summary`.
- `PLAN.json`: the plan (`plan.py validate`), its approvals and independent reviews. A module without a plan is **NOT PROVEN** (plugin 1.1.0).
- Optional `approved_equivalents.json`: list of `{id, approved_by, reviewer_model_family, reason}`. Only a person may add entries here.

## NOT PROVEN (any one fails)

1. Requirements evidence is missing or empty, or a requirement has an invalid/missing status.
2. No formal evidence file exists (`proof.json`, `model_check.json`, or `trace_replay.json`), or there is only a trace replay. Replay ties the code to a model, so it counts only beside a passing `model_check`.
3. A formal evidence file has `exit_code != 0`; `proof` has `errors > 0`; `model_check` has `violations > 0`; `trace_replay` has `divergences > 0`.
4. A requirement is marked `proven` but no formal evidence file passed.
5. Any recorded source hash is stale: the tracked file is missing or its current SHA-256 differs from the recorded hash in formal or trust evidence.
6. Trust gate evidence is missing, or `ok` is false, or there are proof escapes, or a trusted boundary lacks an existing empirical test, or a verified source in trust evidence changed after the gate ran.
7. Spec-mutation evidence is missing, or a surviving mutant is not approved in `approved_equivalents.json` with a non-empty `approved_by`, `reviewer_model_family`, and `reason`.

8. The plan gate fails (`plan.py gate`, which applies the same evidence rules as this file to the formal evidence it reads): `PLAN.json` is missing or has findings; the plan is not effectively `approved` (no approval, edited after approval, or converted to draft); an evidence requirement is not in the plan; a plan requirement other than `not_applicable` has no evidence; a `prove` requirement's `entrypoint.file` is not in the passing formal evidence; a tracked file is listed by no requirement (unplanned change).
9. Since `source_commit` (or `--base`), a code file in scope changed that no requirement lists, whether or not any evidence tracks it. Scope is the plan's `scope` globs, or by default the folders of the listed files. Planned files may change: that is the implementation.
10. A requirement's evidence has a different statement or `critical` flag than the plan, or reports `not_applicable` where the plan does not.
11. Someone settled or approved who is not in `approvers.json`. With `--require-identity`, the approver's own GitHub account has not approved the pull request, or approved it before the plan last changed. The person who opened the pull request cannot attest it.
12. A `prove` entrypoint in Python or TypeScript has no function reported `proved` or `confirmed`.
13. A worked example fails on the code; a settled example is not provable from the contract; or a rejected option's example is not refuted.
14. A requirement is `tested` without a passing, current `oracles.json`; or spec mutation killed nothing.
15. Captured evidence names no tool the plugin can read, names one that cannot give that kind of evidence, or reports a failure or nothing passed: no tests ran, every test was skipped, no function was verified, no states were checked. A mutant checked by such a command also fails.
16. Evidence was captured by an older version, which did not record the tool. Run it again.

## Which tools count

| Evidence | Tools |
| --- | --- |
| `proof` | Verus (`cargo verus`, `verus`), `prove.py` |
| `model_check` | TLC (`java -jar tla2tools.jar`, `java -cp ... tlc2.TLC`, `tlc`) |
| `trace_replay`, `oracles` | `pytest`, `python3 -m unittest`, `node --test`, `cargo test`, `playwright test` |
| spec mutation | any of these |

Run the tool directly. A shell or script around it (`sh -c`, `bash run.sh`, `npm test`), `true`, `echo`, `cat` or `grep` never counts, whatever it prints. Output of other verifiers (Kani, Dafny, Quint, Apalache) cannot be read yet, so it does not count.

The installed tool must run, not one the project supplies. These do not count:

- a program inside the project, unless it is in `.venv`, `node_modules/.bin` or `.tools`;
- `env` settings that can swap the tool, such as `PATH` or `PYTHONPATH`;
- a file such as `pytest.py` or `unittest/` in the project folder, which hides the real module from `python3 -m`;
- a `cargo` alias for the subcommand.

What the tool checked matters too:

- **TLC** needs an `INVARIANT` or `PROPERTY` in its `.cfg`. An invariant that is always true still passes, so review it.
- **Verus** must run without filters such as `--verify-function` or `--verify-only-module`. It counts a function without a contract as verified, so its count is not the number of proved contracts. Spec mutation and review show whether the contracts say anything.
- **Every test file** named in the command needs at least one test that ran. This works for `pytest`, `unittest`, `node --test` and Playwright. A captured `cargo test` is not checked for this.
- **Spec mutation:** the command must pass on the unchanged code. A mutant that cannot be loaded is unviable, not killed. Mutants run in a copy of the project. An editable install (`pip install -e`) and workspace links in `node_modules` are pointed at the copy; if Python still loads a file from the original project, the run is refused. Installed environments inside the project do not count as the project. In the copy, the project folder and `src` come before Python's own modules, so a file there named like a standard module (`src/random.py`) can break the run on the copy only; the message names the file to rename.

Limits: `pytest`, `unittest`, `node --test` and Playwright results come from a report file, not from printed text. `cargo test`, Verus and TLC have only printed text, so a test or build script that prints a false total can fool them. Code under test also runs with the same rights as the test runner and could change its report. These checks keep honest work honest. Review of the tests and the run in CI are the real gate.

## PARTLY PROVEN (no NOT PROVEN failures, but any)

1. A `critical` requirement is `tested` or `trusted` rather than `proven`.
2. A surviving spec mutant was accepted by a human as equivalent with an independent reviewer model family.
3. An open or reopened decision is attached to a requirement (listed in the receipt as assumed, not approved).
4. No GitHub review attests the approver. Reviews recorded with `record-review` are only typed text: they are shown as claimed and do not count as independent. Also when a reviewer's latest verdict on the current plan is `findings`.
5. An objection is unanswered (the objector can support it later, or a person settles again), or a comment is unresolved.
6. A requirement is weaker than planned, or was only `confirmed` by CrossHair.
7. The proof rests on an assumption that `trusted_inputs` does not name as `<id>:`, such as `js-number:`; or a person has not accepted a trusted input as it is worded now, or has rejected it.
8. `approvers.json` is missing, the plan has no `source_commit`, the approval predates `source_commit` binding, or a Python or TypeScript decision has no `binding`.
9. The approval was not typed: its last event is not `"via": "typed"` or its hash, name and `source_commit` do not match the newest entry for a plan in `~/.claude/formal-verification/approvals.jsonl` on this computer, and no GitHub review attests the approver.

`proof_pack.py --fail-under PROVEN|PARTLY` turns the verdict into an exit code for CI.

## PROVEN (none of the above)

All gates are clean; every critical requirement is `proven`; non-critical requirements may be `proven`, `tested`, `trusted`, or `not_applicable`; no proof escapes, no unapproved survivors, no stale hashes. Trusted boundaries remain listed in the receipt for human review even in a PROVEN verdict.

## Freshness and honesty

- `capture_evidence.py` records source hashes when the command ran. Editing a verified source after capturing evidence makes the evidence stale and therefore **NOT PROVEN**.
- An agent with a shell can still forge a local file. The local verdict keeps honest work honest; the run in CI is the real gate.
- Zero tests executed, skipped-only suites, or hand-typed counts do not satisfy evidence. Re-run from clean with `formalize-verify`.
- The overall verdict is the worst module verdict (`NOT PROVEN` < `PARTLY PROVEN` < `PROVEN`).
