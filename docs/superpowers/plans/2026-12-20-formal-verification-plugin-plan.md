# Formal Verification Claude Code Plugin — Implementation Plan

**Goal:** Package the repo's formal-verification methodology and ProofLab harness as a self-contained Claude Code plugin at `plugins/formal-verification/`, modeled on Anthropic's `code-modernization` plugin README/UX, with a local marketplace manifest so it can be installed/tested locally.

**Spec / reference:** `https://github.com/anthropics/claude-plugins-official/blob/main/plugins/code-modernization/README.md`, plugin-dev structure conventions, and this repo's `docs/formal-verification-whitepaper.md`.

## Tasks

1. **Scaffold + metadata** on branch `formal-verification-plugin`: plugin dirs, `.claude-plugin/plugin.json`, root `.claude-plugin/marketplace.json`, LICENSE, CHANGELOG, README skeleton, SVG report mockups.
2. **Deterministic scripts + unit tests** (TDD):
   - `scan_repo.py` — inventory risk-tier candidates/backends → `assessment.json` + `ASSESSMENT.md`.
   - `check_preflight.py` — toolchain/workspace readiness → `preflight.json` + `PREFLIGHT.md`.
   - `capture_evidence.py` — run a command, record exit/output/source hashes → evidence JSON.
   - `spec_mutate.py` — apply exact clause mutations in a scratch copy, run verifier command, classify killed/survived/unviable/timeout.
   - `trust_gate.py` — escapes, `// TRUSTED:` justification/test mapping, verified-source hashes; `--update-hashes`.
   - `proof_pack.py` — compute PROVEN / PARTLY PROVEN / NOT PROVEN per module from evidence, freshness, escapes, survivors, critical requirements; render `VERIFICATION.md` + offline `REPORT.html`.
   - `receipt.py` — generate/validate PR receipt statuses.
   - `status.py` — stage inventory, stale detection, exact next command.
3. **Commands (9)**: `formalize` front door, `formalize-preflight`, `formalize-assess`, `formalize-intent`, `formalize-oracles`, `formalize-spec`, `formalize-prove`, `formalize-verify`, `formalize-status`.
4. **Agents (6)**: `intent-elicitor`, `empirical-oracle-engineer`, `spec-reviewer`, `proof-adversary`, `model-checker`, `proof-auditor`.
5. **Skill + references**: `skills/formal-verification/SKILL.md`; `references/methodology.md`, `toolchains.md`, `verdict-rules.md`, `templates.md`.
6. **README** matching `code-modernization` structure (Install, Start here, The path, How it proves the result, Choose how to prove, What it has been tried on with real ProofLab measurements, What to expect, Words you will see, Setup, Safety, Telemetry none, Team, Good to know, License).
7. **Verification**: run all Python tests, validate plugin manifest/frontmatter/links/SVG XML, run an end-to-end fixture through scripts + proof_pack + receipt, verify README numbers match `reference/RESULTS.md`, and run repo `verify.sh` / `ci-local.sh` (repo remains green).

## Review Focus
- Verdict script must refuse stale evidence (source hash changed), failed proofs, escapes, unapproved survivors, missing critical evidence.
- No command may claim a verdict from model opinion; only `proof_pack.py` computes it.
- Plugin must be self-contained under `plugins/formal-verification/` with `${CLAUDE_PLUGIN_ROOT}` paths; no external CDN/deps.
- README install instructions work for local marketplace and `--plugin-dir`; no fabricated production metrics.
