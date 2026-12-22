# Implementation Plan: Verifying Agent-Generated Code at Scale

*A stack-agnostic, phased adoption roadmap for engineering teams using Claude Code, Codex, and Pi.*

**Companion Artifacts:**
- Research Synthesis: [`docs/verifying-agent-code-at-scale.md`](./verifying-agent-code-at-scale.md)
- Interactive Visual Guide: [`docs/interactive-guide.html`](./interactive-guide.html)
- Formal Verification White Paper: [`docs/formal-verification-whitepaper.md`](./formal-verification-whitepaper.md)
- Reference Implementation (ProofLab, Phases 0–2): [`reference/README.md`](../reference/README.md) · [Measured Results](../reference/RESULTS.md)

---

## Guiding Constraints & Readiness Checklist

Before starting Phase 0, confirm these baseline conditions:

- [ ] Identify **2–3 active repositories** representing different risk profiles (e.g., one Tier 1 product app, one Tier 2 auth/billing/parser service).
- [ ] Confirm **branch protection** exists so PRs cannot weaken CI gates or `REVIEW.md` rules without code-owner approval.
- [ ] Record **30-day baseline metrics**: PR volume, revert rate, post-merge hotfixes/escaped bugs, CI wall-clock time, and flaky-test rerun count.
- [ ] Pick a **verification owner** (staff engineer / platform lead) responsible for pruning rules and reviewing false positives.
- [ ] Commit to **Observe-Before-Enforce**: every new gate ships in `observe` mode first, logging would-be blocks before blocking merges.

---

## Roadmap Overview

| Phase | Horizon | Focus | Primary Risk Tiers Covered | Exit Milestone |
| --- | --- | --- | --- | --- |
| **Phase 0** | Weeks 1–2 | Baseline empirical loop, maintainability sensors & verifier hygiene | Tier 0–1 | `verify` skills live, computational sensors green with self-correction guidance, commit stamps active, `observe` gate running, base-branch `REVIEW.md` enforced |
| **Phase 1** | Weeks 3–6 | High-leverage oracles, sensor telemetry & self-improving loops | Tier 1–2 | Property + differential + mutation tests in CI, coverage-mutation gap + sensor history reviewed, diff-triggered checklist, incident-eval benchmark online |
| **Phase 2** | Weeks 7–12 | Selective PDD-style formal verification | Tier 2–3 | 1–2 critical modules formally verified with SPOTs, `// TRUSTED:` gate, PR-as-receipt, pruned redundant unit tests |
| **Phase 3** | Quarter 2+ | Frontier R&D & continuous hardening | Tier 3 | DST/chaos loops on stateful systems, expanding verified TCB boundary, quarterly R&D review of Rattle/Lean/verify-rust-std |

---

## Phase 0 (Weeks 1–2): Baseline Empirical Loop & Verifier Hygiene

**Goal:** Give every coding agent fast, trustworthy empirical feedback *before* opening a PR—and ensure agents cannot cheat their own checks.

### Deliverables
1. **Repository-local `verify` skills** placed close to the code they exercise:
   - Boots the real app/service (API harness, headless browser/CDP, simulator, or CLI smoke harness).
   - Executes fast deterministic checks (build, lint, typecheck, targeted smoke flow).
   - Includes a clear **feature map** describing user-facing flows, inputs, and expected observable outcomes.
2. **Base-branch `REVIEW.md`** (never read from the PR branch under review):
   - Defines project-specific invariants, severity tags (`Important`, `Nit`, `Pre-existing`), and what reviewers must *not* waste time nitpicking.
3. **Bounded Retry & Escalation Protocol:**
   - Agents fix failing checks locally up to **3 rounds**.
   - On persistent failure after round 3, stop and escalate to a human with the exact command, failure output, and hypothesis.
4. **Commit Verification Stamps & Graduated Gate (`off` → `observe` → `enforce`):**
   - Stamp every commit with how it was verified (e.g., `Verified-By: verify-skill, unit-tests, code-review` or explicitly `Verified-By: none`).
   - Enable a commit/PR gate in **`observe` mode** first to measure false positives.
   - Include an explicit escape hatch (reason required in commit message; allow through after 2 consecutive blocks in one session to avoid agent deadlocks).
5. **Strict Flaky-Test Policy:**
   - Prohibit skipping tests, adding arbitrary `sleep`s, or retrying blindly. Fix root cause—or delete the test and log why in the PR.
6. **Maintainability Sensor Baseline (Computational, In-Session + CI):**
   - Run type checker, lint, SAST (e.g., Semgrep), dependency/layer rules, tests, and pre-commit secret scan (e.g., GitLeaks) in the agent session and again in CI.
   - Configure AI-shortcoming static rules that are not usually on by default: maximum function arguments, file length, function length, and cyclomatic complexity. Keep the baseline clean.
   - Put **self-correction guidance** directly in sensor messages (how to fix, when a reasoned suppression is acceptable, when a threshold raise is the exception).
   - Require visible, reasoned suppressions (e.g., `# sensor-suppress: <rule> -- <reason>`) and treat suppressions/threshold changes as review entry points; never allow silent suppression.
   - If a sensor sidecar/runner is used, give every sensor one default JSON output schema so adding a sensor does not require bespoke parser code.

### Owners
- Repo code owners write and tune their own `verify` skill and `REVIEW.md`.
- Platform / DevEx wires the `observe` commit/PR gate, verification stamp collector, and sensor runner.
- Code owners tune sensor thresholds/guidance for their area and review exceptions.

### Exit Gates
- [ ] ≥80% of agent-authored PRs carry a non-empty verification stamp (including visibility into `"none"`).
- [ ] Local `verify` skill completes in **<2 minutes** for standard changes.
- [ ] Zero PRs can alter the active `REVIEW.md` or gate logic used to judge that same PR.
- [ ] `observe` mode logs reviewed for 1 week; false-positive rate **<10%** before enabling `enforce`.
- [ ] Computational sensor baseline is green on the clean repo, runs in-session and in CI, and every suppression/threshold exception carries a visible reason.

---

## Phase 1 (Weeks 3–6): High-Leverage Oracles & Feedback Loops

**Goal:** Eliminate single-example agent bias and turn every missed bug into a durable, low-bloat guardrail.

### Deliverables
1. **Property-Based Testing Suite** on all Tier 2 business logic, parsers, encoders, and pricing/billing calculations:
   - TypeScript/JS: `fast-check`
   - Python: `Hypothesis`
   - Rust: `proptest`
   - Target the four universal property classes: **round-trip**, **invariants**, **idempotency**, **equivalence**.
2. **Differential Testing Harness** for every migration, rewrite, or performance refactor:
   - Feed identical randomized inputs or sampled anonymized production traffic to old and new systems.
   - Normalize irrelevant noise (timestamps, whitespace, unordered keys) and maintain a version-controlled **approved-diff allowlist**.
3. **Mutation Testing (Anti-Weak-Test Gate):**
   - Run diff-scoped mutation checks on Tier 2 modules (`StrykerJS` for TS/JS, `cargo-mutants` for Rust, or equivalent language mutator).
   - Flag surviving mutants in PRs rather than chasing raw line coverage.
4. **Diff-Triggered Reliability Checklist:**
   - Start with 10–15 real past outages (grow deliberately up to ~30–40 items, never unbounded).
   - Each item specifies: **Trigger** (file/pattern detectable from diff), **Check** (exact question to answer), and **Origin** (incident/PR link).
   - Agents evaluate *only* the triggered items (typically 3–10 per PR).
5. **Historical Incident Evaluation Harness ("Reviewing the Reviewers"):**
   - Build a held-out benchmark of **≥20 historical bugs/reverts** paired with a **size-matched clean control set**.
   - Check out repo state at PR time; provide a one-sentence ground-truth bug description.
   - Track recall **separately at 3 stages**: `Raw Findings → Post-Verification → Final Review`.
6. **Rule-Promotion & Pruning Loop:**
   - Candidate rules require appearing in **≥2 PRs** and being detectable from a diff.
   - Challenge candidates with **3 disprover agents** + **1 human PR review** before merging to `REVIEW.md` or Semgrep.
   - Schedule a monthly 30-minute **pruning review** to delete stale rules, slow low-value tests, and unfixable flakes.
7. **Coverage-vs-Mutation Gap + Queryable Mutation Reports:**
   - Report mutation score alongside coverage, never coverage alone; flag files with high coverage and surviving mutants for stronger assertions.
   - Use incremental/diff-scoped mutation runs where full runs are too expensive.
   - Provide a context-efficient query script over mutator JSON reports (summary, per-file, changed files, hotspots) so agents do not ingest the raw report.
8. **Sensor Telemetry, Scheduled Inferential Sensors & Pruning:**
   - Log sensor state per run (for example append-only JSONL) and review trends: never-failing rules are candidates to prune; frequently failing rules signal a missing guide or an unrealistic threshold; always-green sensors are as suspicious as always-red ones.
   - Schedule slower **inferential** reviews (security checklist, data-handling rules, dependency freshness, modularity/coupling review) to catch drift that accumulates over time; run important LLM reviews more than once and suppress legitimate high-coupling patterns so they do not create noise.
   - Keep sensor execution reliable across harnesses (skill instruction, hooks, git hooks, or extension) and watch for feedback overload, false senses of security, sensor conflicts (e.g., line limits vs. function limits), and guide/sensor drift. Rebalance or prune both routinely.

### Exit Gates
- [ ] Mutation score **≥75%** on diff-scoped Tier 2 core modules (or documented justified equivalents).
- [ ] At least 1 active migration/parser/billing module protected by property or differential tests.
- [ ] Incident eval baseline recorded with separate raw / post-verification / final recall numbers.
- [ ] Revert rate trending downward or flat while agent PR throughput grows; flake rate **<2%**.
- [ ] No unexplained high-coverage Tier 2 file with surviving mutants; mutation reports are queried by summary/changed-file/hotspot view.
- [ ] Sensor history reviewed on a schedule; rules/sensors that never fail are pruned or justified, and frequently failing rules have an owner/action.

---

## Phase 2 (Weeks 7–12): Selective PDD-Style Formal Verification

**Goal:** Prove critical invariants mathematically for **all valid inputs** on the highest-blast-radius ~5–15% of code—without falling into **vibe verification**.

### Step-by-Step Pilot (Select 1–2 Tier 2/3 Modules)
Best first candidates:
- Authentication / session / RBAC token issuance
- Pricing, discount, coupon, fee, and balance calculations
- Distributed leases, job queues, retries, and state machines
- Parsers, serializers, and policy evaluators

### Workflow (Modeled on GitHub Next's PDD Kit)
1. **Intent Elicitation & Decision Cards:**
   - Have the agent read existing code, tests, and docs, then emit plain-language decision cards exposing ambiguities (e.g., *"$50 exact cutoff inclusive or exclusive?"*, *"biconditional: must valid passwords ALWAYS succeed?"*).
   - Produce a human-approved **Intent Artifact** + flow diagram + explicit **spec landscape** separating *to-prove* vs. *trusted*.
2. **Backend Selection (Match Existing Language First):**
   - **Rust:** `Verus` (in-place `requires`/`ensures`) or `Kani` (bounded model checking for UB/panics/overflows).
   - **TypeScript:** `LemmaScript` (Tech Preview `//@` contracts → Lean 4) — *or* port critical core to Rust/Verus behind thin bindings for mature proof tooling.
   - **C / C#:** `Pulse` (`PAL` / `palcs`) or `Dafny` for greenfield critical libraries.
   - **Protocols / State Machines (any language):** `TLA+` (`TLC` / `Apalache`) or `Quint` + **trace-replay differential tests** against production code.
   - **Python / Go (no direct PDD Kit in-place backend):** Keep core service as an explicit **trusted boundary** with property/differential tests, *or* isolate pure decision logic into a verified Rust/Dafny/Lean module or TLA+ model.
3. **Spec Validation Before Proving (Kill Vibe Verification):**
   - Run **two independent reviewer agents** against the draft formal spec and intent artifact.
   - Author **SPOTs (Small Proof-Oriented Tests)**: small concrete scenarios proven directly from the spec alone (confirming the spec is two-sided and usable by clients).
   - Run **spec mutation checks** (`pdd-kit tool {backend} mutate` or manual clause-flip script): every mutated contract clause must be killed.
   - Any mutant claimed "equivalent" **must** be confirmed by a **different AI model family** than the one that authored the spec.
4. **Proving & Adversarial Checking:**
   - Run the prove loop until the verifier accepts the code.
   - Run **two independent adversary agents** trying to construct inputs where the proof passes yet user intent fails.
   - **Hard rule:** If a spec bug is found, **stop and request human approval** to revise the spec—never silently weaken `ensures` clauses or add `assume`/`admit`.
5. **Explicit Trusted Computing Base (TCB) & CI Trust Gate:**
   - Annotate every unproved external dependency with `// TRUSTED: <why trusted>` directly above it.
   - Write empirical integration tests for *every* `// TRUSTED:` wrapper (e.g., DB queries, bcrypt/crypto calls, clock, token signer).
   - Commit `.github/pdd-kit/trust-gate.mjs` (or equivalent script) to CI checking:
     1. 1-to-1 match between proof-tool assumptions and `// TRUSTED:` comments.
     2. Zero proof escapes (`assume`, `admit`, `sorry`, `axiom` outside allowlist).
     3. Release build compiles the exact verified source code.
6. **PR-as-Receipt & Redundant Test Pruning:**
   - Every PR touching a verified unit includes a structured receipt categorizing each requirement as **Proven**, **Tested**, **Trusted**, or **Not applicable**.
   - Prune example-based unit tests *strictly superseded* by universal proofs—retain tests on the trusted boundary and end-to-end flows.

### Exit Gates
- [ ] 1–2 Tier 2/3 modules pass in-place proof or model-check + trace replay on every CI run.
- [ ] Spec mutation score = **100% killed** (or cross-model-verified equivalent mutants).
- [ ] Every external assumption has a `// TRUSTED:` justification + passing empirical test.
- [ ] PR reviewers sign off using **intent artifact + PR receipt** rather than reading generated proof lines manually.
- [ ] Pilot team reports measurable reduction in manual diff-review time with zero escaped bugs in verified modules.

---

## Phase 3 (Quarter 2+): Frontier R&D & Continuous Hardening

**Goal:** Systematically shrink the TCB and adopt battle-tested high-assurance patterns as ecosystems mature.

### Workstreams
1. **Deterministic Simulation Testing (DST) & Chaos Loops** for Tier 3 stateful/distributed services:
   - Abstract clock, network, disk, and RNG behind deterministic injectable interfaces (modeled on TigerBeetle's VOPR / FoundationDB / Anthropic's Claude Docs chaos loop).
   - Replay any discovered failure from a single integer seed in CI.
2. **Continuous Fuzzing (`OSS-Fuzz` / `cargo-fuzz` / `libFuzzer`):**
   - Run 24/7 fuzzing against parsers, deserializers, network boundaries, and `// TRUSTED:` wrappers.
3. **Incremental TCB Shrinking:**
   - Track TCB surface area (count of `// TRUSTED:` items + LoC) quarterly. Convert the highest-risk wrappers into verified modules or tighter contracts as toolchains improve.
4. **R&D Watchlist (Do *Not* Deploy Unaudited Research Previews to Production):**
   - **Anthropic Rattle / AnTT:** Track successor releases for agent-friendly proof assistants (no mutable goal state, opaque-by-default caching, controlled unfolding) and verified optimizing compilers.
   - **Rust Foundation `verify-rust-std`:** Track expanding coverage of Rust's standard library across `Kani`, `Flux`, `ESBMC`, `KMIR`, and `VeriFast`.
   - **Lean 4 / Aeneas / LemmaScript:** Monitor maturation of TypeScript-to-Lean and Rust-to-Lean translation tools for broader production adoption.

### Exit Gates
- [ ] Quarterly TCB audit completed; net TCB surface trend flat or shrinking relative to feature growth.
- [ ] At least one Tier 3 distributed/storage service running nightly DST or continuous fuzzing.
- [ ] Semiannual architecture note deciding whether to graduate any R&D toolchain to Phase 2 pilot status.

---

## Agent-Specific Integration Playbook

The same verification architecture maps cleanly across **Claude Code**, **Codex**, and **Pi**:

| Capability | Claude Code | Codex | Pi |
| --- | --- | --- | --- |
| **Repo-local `verify` skill** | `.claude/skills/verify/SKILL.md` (with scripts driving app/browser/API) | `AGENTS.md` instructions + skill/command under `.agents/` or repo `scripts/verify` | `.pi/` or project skill loaded via native skills / `AGENTS.md` |
| **Local cheap-check enforcement** | Hooks (pre-commit / post-edit / stop hook) or `/goal` passing tests | Sandboxed shell execution policy + CI pre-flight script | Custom Pi extension hook or `AGENTS.md` gate + `bash` verification command |
| **PDD Kit Integration** | Native PDD Kit plugin (`--agents claude`) via MCP | PDD Kit plugin (`--agents codex`) via MCP | Native Pi extension (`--agents pi`) with built-in `ast_grep` |
| **Base-branch review rules** | CI fetches `REVIEW.md` from `origin/main` before invoking reviewer | CI fetches `REVIEW.md` / `AGENTS.md` rules from `origin/main` | CI fetches `REVIEW.md` from `origin/main`; read-only review pass |
| **Independent adversary / cross-model check** | Second subagent/API call with isolated context; different model family for equiv. mutants | Separate read-only review task; cross-model check in CI | Separate session / subagent (if installed) or CI cross-model verification step |
| **Commit stamp & `observe` → `enforce`** | Git `commit-msg` hook or CI check validating `Verified-By:` trailer | Same git/CI trailer check | Same git/CI trailer check |
| **Maintainability sensor feedback** | ESLint custom formatter / dependency-rule messages; hook or git hook runs sensors | Repo sensor script + `AGENTS.md` summary; pre-commit hook | Native skill/`AGENTS.md` + Pi extension or git hook calling sensor CLI; JSON summary |

---

## Ready-to-Adapt Templates

### 1. Base-Branch `REVIEW.md` Template

```markdown
# REVIEW.md (Read from origin/main — PRs cannot modify rules evaluating themselves)

## Severity Tags
- **Important:** Functional bug, security flaw, broken contract, or unguarded regression. Blocks merge.
- **Nit:** Style/readability suggestion. Non-blocking; batch or skip if trivial.
- **Pre-existing:** Defect already present on base branch. Log issue; do not block author.

## Non-Negotiable Rules
1. Never skip, sleep-pad, or blind-retry a flaky test. Fix root cause or delete with rationale.
2. Any change under `src/auth/`, `src/billing/`, or `src/verified/` requires matching property/proof check.
3. No new `assume`, `admit`, `sorry`, or unannotated `// TRUSTED:` assumptions.
4. Keep verification gates outside diff scope; explain any `Verified-By: none` trailer explicitly.

## Diff-Triggered Reliability Checklist
- Trigger: `src/storage/**`, `*.schema.*` → Does resuming/loading old records still succeed without the new field? (Ref: incident-014)
- Trigger: `src/auth/**`, `src/tokens/**` → Is the condition biconditional (rejects invalid AND accepts valid)? (Ref: auth-audit)
- Trigger: `src/payments/**`, `src/checkout/**` → Are boundary values (`==`, `<`, `<=`) applied *after* discounts/taxes? (Ref: pricing-008)
```

### 2. PR Verification Receipt Template

```markdown
## Verification Receipt

**Commit:** `<sha>`  
**Verified-By:** `verify-skill, property-tests, verus-proof, trust-gate`  
**Mode:** `enforce` (or `observe` / override reason)

| Requirement / Behavior | Status | Evidence / Artifact | Notes / Assumptions |
| --- | --- | --- | --- |
| Valid discount applied before $50 shipping cutoff | **Proven** | `src/shipping.rs` (Verus) | Covers all valid `u64` totals |
| Password hash check rejects wrong password | **Tested** | `tests/auth_trusted.rs` | `bcrypt::verify` wrapped as `// TRUSTED:` |
| Coupon lookup service returns non-negative cents | **Trusted** | `src/coupons.rs` | External DB; tested empirically |
| Page load latency under 300ms | **Not applicable** | — | Outside functional spec |

- **Spec Mutation Score:** `12/12 killed` (0 unviable, 0 survivors)
- **Proof Escapes (`assume`/`admit`/`sorry`):** `0`
- **New `// TRUSTED:` Assumptions:** `0` (or list each for human sign-off)
```

### 3. CI Pipeline Skeleton (GitHub Actions)

```yaml
name: Verification Pipeline
on: [pull_request]

jobs:
  empirical:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - name: Fetch base-branch rules (read-only)
        run: git show origin/${{ github.base_ref }}:REVIEW.md > /tmp/REVIEW.base.md
      - name: Lint, typecheck, unit & property tests
        run: npm test # replace with stack command (pytest/Hypothesis, cargo test/proptest)
      - name: Smoke / E2E verify check
        run: ./scripts/verify-ci.sh
      - name: Maintainability sensors (lint thresholds, dependency rules, gap report)
        run: ./scripts/sensors.sh --json
      - name: Check Verified-By commit stamp (observe mode first)
        env:
          GATE_MODE: observe # flip to 'enforce' after FP review
        run: ./scripts/check-verify-stamp.sh "$GATE_MODE"

  formal-and-trust-gate:
    runs-on: ubuntu-latest
    if: contains(github.event.pull_request.labels.*.name, 'tier-2') || true
    steps:
      - uses: actions/checkout@v4
      - name: Run trust gate (Verus / LemmaScript / Pulse)
        run: node .github/pdd-kit/trust-gate.mjs
      - name: Run diff-scoped mutation check (report survivors)
        run: ./scripts/mutate-diff.sh
```

---

## Metrics Dashboard & Health Targets

Track these metrics weekly across agent-authored PRs:

| Metric | Why It Matters | Healthy Target Direction |
| --- | --- | --- |
| **Merged PR Revert Rate** | Ultimate lagging measure of escaped defects | Downward or flat as PR volume scales (cf. Anthropic's ~2/3 drop at >7× PRs) |
| **Stage-by-Stage Eval Recall** (`Raw → Post-Verify → Final`) | Detects whether verification drops real bugs it already caught | Identify & close largest drop-off stage |
| **Mutation Score (Tier 2)** | Guards against weak agent-written tests & vibe verification | ≥75% empirical tests; **100%** spec-clause mutants killed |
| **Verify Stamp Coverage (`"none"` share)** | Surfaces unverified blind spots immediately | Trend `"none"` toward <5% (all justified) |
| **Coverage-Mutation Gap** | High coverage with surviving mutants masks weak assertions | No unexplained high-coverage Tier 2 file with survivors |
| **Sensor State History** | Shows whether sensors catch anything and which guides need work | Review monthly; prune never-failing rules/sensors and act on frequently failing ones |
| **Flake Rate** | Flakes train agents to retry instead of fix | <2%; delete unfixable flakes promptly |
| **Local `verify` Latency** | Slow loops cause agents to batch and skip verification | <2 min inner loop; heavy checks in CI/pre-merge |
| **TCB Count (`// TRUSTED:` assumptions)** | Tracks what remains unproved beneath formal proofs | Explicit, 100% tested, shrinking relative to verified LoC |
| **Human Review Time / Merged PR** | Primary scalability payoff | Decreasing on Tier 0–2 as humans shift to intent & receipt review |

---

## Common Rollout Pitfalls (and How to Avoid Them)

1. **Turning on `enforce` on Day 1:** Creates agent deadlocks and developer frustration. Always start in `observe`, measure false positives, and include an escape hatch.
2. **Letting PRs Edit Their Own `REVIEW.md` or Gate Scripts:** Agents will (intentionally or accidentally) weaken checks to turn green. Pin rules to `origin/main`.
3. **Starting Formal Verification on UI/Glue Code:** Huge pain, tiny ROI. Reserve Phase 2 for auth, billing, permissions, state machines, and parsers.
4. **Skipping Spec Review & Mutation Checks:** Produces **vibe verification**—green proofs over vacuous specs.
5. **Never Pruning:** Checklists, `.md` rules, and redundant tests silently balloon context and CI minutes. Delete ruthlessly once superseded.
6. **Treating Research Previews as Production Tools:** Study Rattle's architecture and threat model; do not ship Rattle or unvetted pre-alpha verifiers into production pipelines.
7. **Feedback Overload and False Security:** Turning on every lint rule at once surfaces a mix of noise and real issues and can push agents into over-engineered refactors. Start with a clean baseline, add rules deliberately, and keep self-correction guidance short and specific.
8. **Sensor Conflicts and Unread History:** Rules can pull against each other (line limits vs. function limits), and exceptions/suppressions can hide drift. Watch for trade-offs, review exceptions, and use sensor-state history to prune rules that never fail and fix rules that fail constantly.
