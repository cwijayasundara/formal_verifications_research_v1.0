# Empirical Verification Sensors Coverage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the empirical-verification and agent-code-evaluation coverage gaps from the Claude Code verification and Fowler/Böckeler sensors sources, with docs updates plus a tested ProofLab sensor demonstration.

**Architecture:** Add a stdlib-only Python sensor CLI (`reference/scripts/sensors.py`) driven by `reference/evaluation/sensors-config.json`; it runs lint thresholds and dependency rules over `reference/python/prooflab/`, reports coverage-vs-mutation gaps from a labeled synthetic fixture, summarizes cargo-mutants outcomes, and records/analyzes sensor state history. Wire it into CI and record measured output in `reference/RESULTS.md`; then update research synthesis, roadmap, whitepaper, interactive guide, and READMEs.

**Tech Stack:** Python 3.15 stdlib (`ast`, `json`, `argparse`, `unittest`), Node 26 existing CI scripts, bash, Markdown/HTML.

**Spec:** `docs/superpowers/specs/2026-12-22-empirical-verification-sensors-design.md`

## Global Constraints

- Stdlib-only Python; no new dependencies.
- Deterministic tests only: no skips, sleeps, network, or blind retries.
- Existing gates stay green: `bash reference/scripts/verify.sh`, `bash reference/scripts/ci-local.sh`.
- No changes to `reference/src/` proofs, trust artifacts, or `prover/`.
- Measurements cited in docs must match actual output recorded in `reference/RESULTS.md`; the coverage-gap fixture must be labeled synthetic everywhere it appears.
- Honest scope: lint/deps cover `reference/python/prooflab/*.py` only; no LLM inferential modularity review is executed; no durable multi-run real sensor history is claimed.

## Review Focus

- A suppression comment missing `-- <reason>` must still fail (reasoned suppressions only), and suppressed findings must remain visible in JSON/text output.
- `run` must exit 0 on the clean baseline and exit 1 on any unsuppressed finding or invalid suppression.
- `mutation-report` must handle missing/malformed outcomes, zero-mutant files (Verus macro blind spot), and unviable/timeout categories without misclassifying missed mutants.
- History snapshot comparisons must treat `pass -> fail` as `worse`, `fail -> pass` as `better`, otherwise `same`, and not read a history file whose first line names a different run schema.
- Interactive-guide edits must preserve valid single-file offline HTML and not break embedded JS strings.

---

### Task 1: Sensor CLI core (lint, dependencies, run, history/trends) + config + tests

**Files:**
- Create: `reference/scripts/sensors.py`
- Create: `reference/scripts/sensors.test.py`
- Create: `reference/evaluation/sensors-config.json`

**Interfaces:**
- `reference/evaluation/sensors-config.json` keys: `thresholds` (`max-file-lines`: 200, `max-function-lines`: 120, `max-args`: 6, `max-cyclomatic`: 35), `guidance` (one string per rule + `dependency-rules` + `suppress-reason`), `dependency_rules` (list with `name`, `from`, `forbid`, `guidance`), `coverage_gap` (`min_statement_coverage`: 0.8, `min_survivors`: 1), `mutation_files` (`["src/pricing.rs", "src/auth.rs"]`).
- `sensors.py` functions:
  - `load_config(path=None) -> dict`
  - `check_lint(root, config) -> {"status": "pass"|"fail", "findings": [Finding], "suppressed": [Finding], "thresholds": dict}` where Finding = `{rule, file, line, symbol, value, threshold, guidance}` and suppressed adds `reason`.
  - `check_dependencies(root, config) -> {"status": "pass"|"fail", "findings": [{"rule", "file", "line", "imported", "guidance"}]}`
  - `append_history(path, states) -> {"run": int, "previous": dict|None, "delta": "none"|"same"|"worse"|"better"}`
  - `run_sensors(root, config, history_path=None) -> {"sensors": {"lint": ..., "dependencies": ...}, "snapshot": {"previous": ..., "delta": ...}, "run": int|None, "suppressions": int}`
  - `trends(history_path) -> {"runs": int, "sensors": {name: {"runs", "failures", "failRate", "flags": [str]}}}`
  - Findings use rules `max-file-lines`, `max-function-lines`, `max-args`, `max-cyclomatic`, `suppress-reason`.
- CLI: `python3 reference/scripts/sensors.py run [--root reference] [--config PATH] [--json] [--history PATH]`; exit 1 on any unsuppressed finding (including `suppress-reason`), else 0.

- [ ] **Step 1: Write failing tests** in `reference/scripts/sensors.test.py` (unittest, load module by path like `mutate-spec.test.py`):
  - `test_baseline_lint_and_dependencies_pass`: call `run_sensors` with default root relative to script; assert `status == "pass"` for both and `suppressions == 0`.
  - `test_lint_thresholds_report_guidance`: temp root with `python/prooflab/bad.py` containing a 3-arg function with an `if` and custom config thresholds matching each limit; assert each rule in findings and `guidance` non-empty; assert `bad.py` with `# sensor-suppress: max-args -- documented exception` suppresses and appears in `suppressed`; assert `# sensor-suppress: max-args` without reason yields `suppress-reason` finding.
  - `test_dependency_rule_catches_forbidden_import`: temp root with `auth.py` importing `from prooflab.dst import run_seed`; assert finding rule `core-no-simulation` and guidance; clean file passes.
  - `test_history_and_trends`: temp JSONL; append `{"lint":"pass","dependencies":"pass"}`, then `{"lint":"fail","dependencies":"pass"}`; assert run 2 delta `worse`; `trends` flags dependencies `never failed: candidate to prune` and lint `frequently failing: improve guide or rule`.
  - `test_cli_run_json_exit_code`: `execFileSync`/`subprocess` `run --json` on default root exit 0 with `sensors.lint.status == "pass"`.
- [ ] **Step 2: Run tests to verify they fail** — Run: `python3 reference/scripts/sensors.test.py`; Expected: import/load error or failures because `sensors.py`/config are missing.
- [ ] **Step 3: Implement** `reference/evaluation/sensors-config.json` and `reference/scripts/sensors.py` (ast-based metrics: cyclomatic = 1 + count of `If`, `For`, `AsyncFor`, `While`, `ExceptHandler`, `IfExp` + `len(BoolOp.values)-1`; args exclude leading `self`/`cls`; suppression comment regex `#\s*sensor-suppress:\s*([\w-]+)\s*(?:--\s*(.*))?$`; history JSONL entries `{"run": n, "states": {...}}`; trends flags exact strings from spec).
- [ ] **Step 4: Run tests to verify pass** — Run: `python3 reference/scripts/sensors.test.py`; Expected: all tests OK.
- [ ] **Step 5: Commit** — `git add reference/scripts/sensors.py reference/scripts/sensors.test.py reference/evaluation/sensors-config.json && git commit -m "feat: add deterministic ProofLab sensor CLI for lint, dependencies, history"`

---

### Task 2: Coverage-mutation gap + mutation report + fixture + tests

**Files:**
- Create: `reference/evaluation/sensor-fixtures/coverage-mutation-gap.json`
- Modify: `reference/scripts/sensors.py`
- Modify: `reference/scripts/sensors.test.py`

**Interfaces:**
- `gap_report(fixture_path, config) -> {"synthetic": bool, "thresholds": {"minStatementCoverage", "minSurvivors"}, "files": [{"file", "statementCoverage", "branchCoverage", "mutantsTotal", "mutantsSurvived", "gap"}], "flagged": [file strings]}`
- `mutation_report(outcomes_path, config) -> {"total": {"tested", "caught", "missed", "timeout", "unviable"}, "files": {file: {"tested", "caught", "missed", "timeout", "unviable"}}, "missedHotspots": [{"file", "line", "function", "name"}], "zeroMutantFiles": [str]}`
- CLI: `gap [--fixture PATH] [--config PATH] [--json]` (exit 0; report-only), `mutation-report [--outcomes PATH] [--config PATH] [--json]` (exit 0 if readable, 1 on missing/unreadable).
- Fixture structure: `{"synthetic": true, "description": "...", "files": [{"file": "src/mappers.ts", "statement_coverage": 1.0, "branch_coverage": 0.75, "mutants_total": 13, "mutants_survived": 13}, {"file": "src/routes.ts", "statement_coverage": 1.0, "branch_coverage": 1.0, "mutants_total": 8, "mutants_survived": 0}, {"file": "src/legacy.ts", "statement_coverage": 0.4, "branch_coverage": 0.5, "mutants_total": 5, "mutants_survived": 3}]}`.

- [ ] **Step 1: Write failing tests** in `sensors.test.py`:
  - `test_gap_report_flags_high_coverage_with_survivors`: default fixture → flagged `["src/mappers.ts"]`; `synthetic is True`; guidance/message present for gap; routes not flagged; legacy not flagged.
  - `test_mutation_report_parses_cargo_mutants_outcomes`: temp outcomes JSON with Baseline, CaughtMutant, MissedMutant (with `file`, `function.function_name`, `span.start.line`, `name`), Unviable; assert files counts, `missedHotspots` entry, `zeroMutantFiles == ["src/pricing.rs"]` when `src/auth.rs` present.
- [ ] **Step 2: Run tests to verify fail** — Run: `python3 reference/scripts/sensors.test.py`; Expected: failures (`gap_report`/`mutation_report` missing).
- [ ] **Step 3: Implement** fixture + functions + CLI subcommands (cargo-mutants outcome entry shape: `scenario.Mutant.file`, `scenario.Mutant.name`, `scenario.Mutant.function.function_name`, `scenario.Mutant.span.start.line`, `summary`; skip `scenario == "Baseline"`; `CaughtMutant→caught`, `Unviable→unviable`, `Timeout→timeout`, else missed).
- [ ] **Step 4: Run tests to verify pass** — Run: `python3 reference/scripts/sensors.test.py`; Expected: all tests OK.
- [ ] **Step 5: Commit** — `git add ... && git commit -m "feat: add coverage-mutation gap and cargo-mutants report sensors"`

---

### Task 3: CI wiring + ProofLab docs/RESULTS/verify skill/REVIEW.md

**Files:**
- Modify: `reference/scripts/ci-local.sh`
- Modify: `.github/workflows/verification.yml`
- Modify: `README.md`
- Modify: `reference/README.md`
- Modify: `reference/RESULTS.md`
- Modify: `.pi/skills/verify/SKILL.md`
- Modify: `REVIEW.md` (add `SENS-1` diff-triggered item)

**Interfaces/commands:**
- `python3 reference/scripts/sensors.test.py`
- `python3 reference/scripts/sensors.py run --json` (clean baseline, exit 0)
- `python3 reference/scripts/sensors.py gap --json` (synthetic fixture; report-only)
- `python3 reference/scripts/sensors.py mutation-report` (after `mutate-code.sh`, actual outcomes)
- `python3 reference/scripts/sensors.py trends --history <path>` covered by tests.

- [ ] **Step 1: Wire CI** — in `ci-local.sh` add sensor tests + `run --json` + `gap --json` before `mutate-code.sh`, and `mutation-report` after `mutate-code.sh`. Mirror in `.github/workflows/verification.yml` empirical job (`sensors.test.py`, `run --json`, `gap --json`) and formal-and-trust job after mutation (`sensors.py mutation-report`).
- [ ] **Step 2: Run commands and capture actual output** — `python3 reference/scripts/sensors.test.py`; `python3 reference/scripts/sensors.py run --json`; `python3 reference/scripts/sensors.py gap --json`; `bash reference/scripts/mutate-code.sh` then `python3 reference/scripts/sensors.py mutation-report`. Record exact outputs/counts.
- [ ] **Step 3: Update docs** — `reference/RESULTS.md` add "Phase 0/1 — Maintainability sensors (demo)" section with actual outputs, scope limits (Python-only lint/deps, synthetic gap fixture, trend logic tested with fixture history, single baseline run). Update `reference/README.md` commands + deliverable map rows; `README.md` artifacts/what-is-here/test commands/measured results; `.pi/skills/verify/SKILL.md` add sensor commands and feature map note; `REVIEW.md` add `SENS-1` (trigger `reference/scripts/sensors.*`, `reference/evaluation/sensors-config.json`, `reference/evaluation/sensor-fixtures/**`; check deterministic, guidance present, synthetic fixture labeled, no fabricated history/coverage metrics). Update `docs/verifying-agent-code-at-scale.md` §Phase? no, synthesis task 4.
- [ ] **Step 4: Verify** — `python3 reference/scripts/sensors.test.py` and `python3 reference/scripts/sensors.py run --json` exit 0.
- [ ] **Step 5: Commit** — commit files.

---

### Task 4: Research synthesis coverage (both sources)

**Files:**
- Modify: `docs/verifying-agent-code-at-scale.md`

**Content:**
- In §3 (Claude Code) add missing nuances: tune recall until the next gain would overfit; a check that pulls in a reviewer must say why; held-out/tuning set isolated from fixed eval set; slow tests reduce agent batching, heavier checks pre-commit; flaky/slow failure modes.
- Insert new section **§4 "Deep Dive: Maintainability Sensors for Coding Agents"** (renumber old §4–§8 to §5–§9; check internal section references and update if any) covering: guides vs sensors and harness safety/sensors; computational vs inferential; four cadences (in-session, CI/pipeline, scheduled/repeated, production); maintainability/internal quality definition and why it hurts agents; sensor catalogue table (type checker, ESLint/AI-shortcoming rules, Semgrep/SAST, dependency-cruiser/layer rules, tests+coverage, incremental mutation, GitLeaks/pre-commit, scheduled security/data-handling reviews, dependency freshness, modularity/coupling review); AI-shortcoming lint thresholds (args, file/function length, cyclomatic, AI presets); self-correction guidance in messages (custom formatter, reasoned suppressions, threshold raise vs suppress, per-area rules, exceptions as review entry); warning management/false security/feedback overload; dependency rules and new-file-in-structure; coupling data (DSM visual vs CLI grounded report; legitimate patterns misread — factory DI, shared schema; impact-radius triage); LLM modularity review findings (duplicate routes, semantic duplication, mislocated auth, inconsistent argument handling) and run-multiple-times; test suite as regression sensor (coverage ≠ assertion strength; coverage vs property vs fuzz vs mutation; mutation coverage gap; Stryker JSON query script/context; approved scenarios); mutation incremental runs; sensor effectiveness telemetry/history (never-failing → prune; frequently failing → improve guide); harness integration reliability (guides vs hooks vs git hooks vs extension; sandboxability); sensor default JSON schema/parser; performance; guide/sensor balance and pruning; sensor conflicts/tradeoffs; residual human role.
- Update executive summary and tier table/seven principles to include sensors/maintainability and sensor telemetry/pruning.
- Add source to §Verified Source Index: Böckeler, Birgitta — *Maintainability sensors for coding agents* (May 27, 2026) https://martinfowler.com/articles/sensors-for-coding-agents.html.
- Ensure no fabricated metrics from the article are stated as our measurements; cite article observations as reported qualitatively (e.g., "in her experiment", "reported").

- [ ] **Step 1: Edit synthesis** with the above sections and renumbering.
- [ ] **Step 2: Verify links/section refs** — check all doc links resolve; `grep -n "docs/verifying-agent-code-at-scale.md#"` and internal `§` references; markdown headings unique.
- [ ] **Step 3: Commit** — `git add docs/verifying-agent-code-at-scale.md && git commit -m "docs: synthesize maintainability sensors and close empirical verification gaps"`

---

### Task 5: Roadmap, whitepaper, interactive guide, sources consistency

**Files:**
- Modify: `docs/implementation-plan.md`
- Modify: `docs/formal-verification-whitepaper.md`
- Modify: `docs/interactive-guide.html`
- Modify: `docs/phase3-rd-watchlist.md` (optional cross-language/priority note)

**Content:**
- `implementation-plan.md`: Phase 0 add maintainability sensor baseline (in-session + CI computational sensors, self-correction guidance, clean baseline, reasoned suppressions); Phase 1 add coverage-vs-mutation gap report, queryable mutation report, sensor state history/trends, scheduled inferential sensors (security/data-handling/modularity review), sensor pruning; Metrics table add "Sensor history / never-failing sensors pruned" and "Coverage-mutation gap"; Pitfalls add feedback overload/false-security/sensor conflicts/guide-sensor drift; templates/CI skeleton mention sensor step (optional).
- `formal-verification-whitepaper.md`: §5 landscape add sensors/maintainability row and pattern (feedback sensors + guides, self-correction; sensor telemetry/pruning); §8 open/limits add sensor demo honest scope (Python-only lint/deps, synthetic gap fixture, no LLM inferential review, no durable sensor history); §9 principles add/merge sensor/self-correction/pruning principle (keep count ten by folding, or adjust wording consistently); sources add Böckeler article; repository artifacts mention sensors script/RESULTS.
- `interactive-guide.html`: add empirical sensor entries to spectrum/landscape where minimal string-safe (e.g., add spectrum node or text sentence on sensors/coverage-mutation gap), add a source link for Böckeler article, update open-limits/empirical text if needed; ensure valid HTML and JS strings escaped.
- `phase3-rd-watchlist.md`: cross-language table add sensor demo row if useful; note no durable sensor trend yet.

- [ ] **Step 1: Edit implementation plan.**
- [ ] **Step 2: Edit whitepaper.**
- [ ] **Step 3: Edit interactive guide + watchlist.** Use grep to verify no broken quote/backtick around inserted JS/HTML.
- [ ] **Step 4: Verify docs links and numbers** — run `grep -rn` for numbers against RESULTS; ensure cited measured sensor numbers match RESULTS exactly.
- [ ] **Step 5: Commit** — commit docs.

---

### Task 6: Full verification + final review

- [ ] **Step 1:** Run `python3 reference/scripts/sensors.test.py`; `python3 reference/scripts/sensors.py run --json`; `python3 reference/scripts/sensors.py gap --json`; `bash reference/scripts/verify.sh`; `bash reference/scripts/verify-py.sh`; `bash reference/scripts/verify-ts.sh`; `bash reference/scripts/ci-local.sh` (or minimum required by AGENTS.md: verify.sh + ci-local if time/tools permit).
- [ ] **Step 2:** Check `git diff --stat` and review diff; ensure no fabricated metrics, no claim mismatch with RESULTS.
- [ ] **Step 3:** Final whole-branch self-review (no subagent tool) per executing-plans; fix any Critical/Important; record deferred minors; ledger.

## Self-Review

- Spec coverage: every goal maps to a task (synthesis→Task 4, plan/whitepaper/guide/readme/results/skill/REVIEW→Task 3/5, sensor CLI/tests/config/fixtures→Task 1/2, CI→Task 3, verification→Task 6).
- Step scan: each test/code/verification step names exact file/signature/expected; no undecided steps.
- Type consistency: function/result key names match across tasks (`gap_report`, `mutation_report`, `append_history`, `trends`, flags).
- Review Focus items pinned by tests in Tasks 1–2; UI HTML safety checked in Task 5.
- Proportion: plan is compact; code blocks limited to interfaces/tests.
