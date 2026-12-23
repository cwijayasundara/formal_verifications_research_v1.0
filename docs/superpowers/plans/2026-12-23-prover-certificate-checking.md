# Certificate Checking Implementation Plan

> Executed in-session, test-first. No commits unless the user asks.

**Goal:** add an opt-in `--certify` mode in which `proved` also needs an Ethos-accepted proof of every obligation.
**Architecture:** `proverlib/certificate.py` runs cvc5 on the existing SMT query, screens the proof, and runs Ethos against the same query. `checker.py` calls it after Z3 answers `unsat`.
**Tech stack:** Python stdlib, cvc5 1.5.0, Ethos 0.3.0, CPC rule files from the cvc5 1.5.0 tag.
**Spec:** `docs/superpowers/specs/2026-12-23-prover-certificate-checking-design.md`

## Global constraints

- Missing, malformed, incomplete or rejected certificates are never `proved`.
- `--certify` neither reads nor writes the cache. Default mode results do not change.
- No skipped tests. `npm test`, `npm run e2e` and `npm run eval` are not run.

## Review focus

- Parameters named like SMT or CPC symbols (`div`, `abs`): never wrongly proved.
- A cache holding a `proved` entry must not satisfy `--certify`.
- Altered rule files must be detected before checking.
- Ethos output that contains but does not equal `correct` is a rejection.
- cvc5 disagreeing with Z3 (`sat`) must not be `proved`.

## Task 1: certificate module

Files: `prover/proverlib/certificate.py`, `prover/tests/test_certificate.py`, `prover/scripts/fetch-cert-tools.sh`

Produces:
- `CertificateError(code: str, status: str, message: str)`
- `CertTools(cvc5: str, ethos: str, rules: str)`, `load_tools(tools_dir: str | None) -> CertTools`
- `screen_proof(text: str) -> str`, `produce_proof(query, tools, timeout_s) -> str`
- `check_proof(query, proof, tools, timeout_s) -> None`, `certify_query(query, tools, timeout_s) -> str`
- `rules_digest(rules_dir: Path) -> str`

- [ ] Write tampering, screening and tool-failure tests; see them fail; implement; see them pass.

## Task 2: checker and CLI

Files: `prover/proverlib/checker.py`, `prover/proverlib/cli.py`, `prover/tests/test_certify_mode.py`

Produces: `check_functions(..., certify=False, cert_tools_dir=None)`, flags `--certify` and `--cert-tools DIR`, result fields `certificate_checked` and `certificate`.

- [ ] Write pricing, seeded-bug, cache, coverage and missing-tool tests; see them fail; implement; see them pass.

## Task 3: measurements, script and docs

Files: `prover/scripts/verify-prover.sh`, `prover/scripts/measure-certificates.py`, `prover/THREAT_MODEL.md`, `prover/README.md`, `prover/RESULTS.md`

- [ ] Measure, update the docs with measured values, run `bash prover/scripts/verify-prover.sh`.
