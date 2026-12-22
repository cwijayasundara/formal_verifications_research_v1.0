# Empirical Verification Sensors Coverage — Design

**Date:** 2026-12-22
**Status:** Approved in conversation (approach 2: docs + ProofLab sensor demo)

## Intent and why

The research package must cover the full empirical-verification and agent-code-evaluation
surface described by two primary sources:

1. *How the Claude Code team thinks about verification* (claude.dev, Nov 16 2026) — already
   synthesized in `docs/verifying-agent-code-at-scale.md` §3, with a few missing nuances.
2. *Maintainability sensors for coding agents* (Birgitta Böckeler, martinfowler.com, May 2026) —
   not represented in the repo at all.

Approach 2 was chosen: update the research/roadmap/guide artifacts **and** add a small,
deterministic, runnable ProofLab sensor demonstration so the added coverage is measured rather
than asserted.

## Goals

- Synthesize the sensors article: guides vs sensors; computational vs inferential sensors;
  four cadences (in-session, CI, scheduled, production); maintainability verification
  (AI-shortcoming lint thresholds, dependency rules, coupling metrics, LLM modularity review);
  self-correction guidance in sensor output (reasoned suppressions, threshold changes,
  per-area rules, evidence-grounded reports); test suite as regression sensor (coverage vs
  mutation gap, incremental mutation, queryable mutation reports); sensor operations
  (state history/trend telemetry, pruning, guide/hook/git-hook/extension reliability,
  conflicts, feedback overload, false sense of security, performance, sandboxability).
- Add the missing Claude Code verification nuances: tune recall until the next gain would
  overfit; a check that pulls in a reviewer must say why; tuning set isolated from fixed
  eval set; slow/flaky/heavy test tradeoffs.
- Extend the implementation roadmap, whitepaper, interactive guide, READMEs, verify skill,
  and REVIEW.md checklist accordingly.
- Add a runnable ProofLab sensor slice with tests and measured results:
  - `reference/scripts/sensors.py` (stdlib-only) with subcommands `run`, `gap`,
    `mutation-report`, `trends`.
  - `reference/evaluation/sensors-config.json` (thresholds, guidance, dependency rules).
  - `reference/evaluation/sensor-fixtures/coverage-mutation-gap.json` (labeled synthetic
    fixture demonstrating high coverage with surviving mutants).
  - `reference/scripts/sensors.test.py` covering baseline pass, lint violations with guidance,
    reasoned suppression, invalid suppression, dependency violation, gap detection,
    cargo-mutants outcome parsing, history recording/snapshot delta/trend diagnostics.
  - CI wiring in `reference/scripts/ci-local.sh` and `.github/workflows/verification.yml`.
  - Measured output recorded in `reference/RESULTS.md`.

## Non-goals

- No ESLint/Semgrep/dependency-cruiser/Stryker installation or new runtime dependencies.
- No LLM/API-based inferential modularity review execution in ProofLab.
- No fabricated real-incident benchmark, sensor history trends, or production metrics.
- No formal-verification changes to `reference/src/` or proof/trust artifacts.

## Anti-goals

- Adding sensor findings to CI that fail on the clean baseline.
- Presenting the synthetic coverage-mutation fixture as a ProofLab measurement.
- Leaving docs claiming capabilities the demo does not implement.

## Constraints

- Stdlib-only Python sensor CLI; deterministic output; fixed inputs.
- Existing gates (`bash reference/scripts/verify.sh`, `ci-local.sh`) stay green.
- No skips, sleeps, or blind retries; tests are deterministic.
- Any measurement cited in docs must match `reference/RESULTS.md` or the sourced synthesis.
- The sensor demo must label scope limits honestly (Python `reference/python/prooflab` only for
  lint/deps; gap fixture synthetic; no inferential LLM review; trend history not yet durable
  beyond single runs).

## Approaches considered

1. **Docs-only coverage** — extend synthesis, plan, whitepaper, guide, sources. Fast, no
   runnable evidence; rejected because the repo's standard is measured artifacts.
2. **Docs + ProofLab sensor demo** — chosen. Adds the smallest deterministic sensor slice that
   exercises the missing aspects (thresholds/guidance, dependency rules, coverage-mutation gap,
   report querying, history/trends) with tests and CI wiring.
3. **Full external refresh** — re-verify all external metrics and expand plugin guidance.
   Not needed for the two referred sources; deferred.

## How it gets built (decided)

- **Sensor CLI (`reference/scripts/sensors.py`)**:
  - `run [--root reference] [--config ...] [--json] [--history PATH]`: lint thresholds +
    dependency rules over `python/prooflab/*.py`; emits `pass`/`fail`, findings, suppressed
    list, guidance; appends `{run, states}` to history when requested and reports snapshot
    delta (`same` / `worse` / `better`); exit 1 on any unsuppressed finding.
  - Lint thresholds: `max-file-lines`, `max-function-lines`, `max-args`, `max-cyclomatic`
    (cyclomatic = 1 + If/For/AsyncFor/While/ExceptHandler/IfExp + BoolOp extra values).
    Baseline thresholds: 200 / 120 / 6 / 35 (current max 183 / 110 / 4 / 30).
    Suppression syntax `# sensor-suppress: <rule> -- <reason>` on the definition line, body,
    or (for file-length) file; missing reason is a `suppress-reason` finding; suppressed
    findings are listed visibly in output.
  - Dependency rule `core-no-simulation`: core modules (`auth.py`, `boundary.py`, `pricing.py`,
    `pricing_legacy.py`, `rng.py`) must not import `prooflab.dst`, `prooflab.fuzz`,
    `prooflab.dst_replay`, `prooflab.fuzz_boundary`; violation message includes layer guidance.
  - `gap [--fixture ...] [--config ...] [--json]`: reads coverage/mutation summary fixture;
    flags files with statement coverage >= 0.8 and survivors >= 1; guidance explains coverage
    executes lines but does not verify impact.
  - `mutation-report [--outcomes PATH] [--json]`: reads cargo-mutants `outcomes.json`
    (default `reference/evaluation/mutants.out/outcomes.json`), reports per-file and total
    tested/caught/missed/timeout/unviable, and missed-mutant hotspots (function/line/name);
    handles zero-mutant files (e.g. Verus macro blind spot) explicitly.
  - `trends --history PATH [--json]`: summarizes JSONL history; per-sensor runs, failures,
    fail rate; flags never-failed sensors (`never failed: candidate to prune`) and
    frequently failing sensors (`frequently failing: improve guide or rule`).
- **Config** carries thresholds, guidance strings, dependency rules, gap thresholds.
- **CI**: run `python3 reference/scripts/sensors.test.py`, `sensors.py run --json`, and
  `sensors.py mutation-report` after `mutate-code.sh` in local CI; mirror in workflow.
- **Docs**: renumber synthesis sections to insert the sensors deep dive; update §3 nuances,
  principles, tier table, source index; extend implementation plan Phase 0/1, metrics, pitfalls;
  update whitepaper landscape/principles/limits/sources; add interactive-guide source and
  empirical-layer sensor entries; update README, reference README, RESULTS, verify skill,
  REVIEW.md diff-triggered checklist.

## What is left to the builder

- Inspect interactive-guide insertion points and keep edits minimal/consistent.
- Implement CLI/tests/TDD, wire CI, run verification, record actual RESULTS output.
- Keep all existing claims consistent with `reference/RESULTS.md`.
