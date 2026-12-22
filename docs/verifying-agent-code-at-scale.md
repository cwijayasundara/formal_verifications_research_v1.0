# Verifying Agent-Generated Code at Scale

*A research synthesis uniting empirical verification, formal verification, and industry-wide practice for coding agents (Claude Code, Codex, Pi).*

**Research Date:** December 20, 2026  
**Companion Artifacts:**
- Implementation Roadmap: [`docs/implementation-plan.md`](./implementation-plan.md)
- Interactive Visual Guide: [`docs/interactive-guide.html`](./interactive-guide.html)
- Formal Verification White Paper: [`docs/formal-verification-whitepaper.md`](./formal-verification-whitepaper.md)
- Reference Implementation (ProofLab): [`reference/README.md`](../reference/README.md) · [Measured Results](../reference/RESULTS.md)

---

## Executive Summary

When coding agents write the vast majority of a codebase—Anthropic reports that roughly **90%** of Claude Code's code is written and reviewed by Claude—the engineering bottleneck flips from *writing code* to *establishing justified trust in code nobody can read line by line*.

Two complementary classes of verification solve different halves of this problem:

1. **Empirical Verification** executes the code (or observes it in a realistic environment) and compares behavior against oracles such as user flows, invariants, or legacy systems. It is cheap for agents to generate, cheap to re-run, and indispensable for everything touching real runtimes, networks, UIs, databases, and third-party libraries. **Limit:** it samples finite inputs and can miss rare edge cases.
2. **Formal Verification** constructs a mathematical proof that code (or a model of its protocol) satisfies a precise specification for **every possible input** within its stated assumptions. **Limit:** a proof only guarantees the *specification*; if the spec is weak, incomplete, or disconnected from reality—what GitHub Next calls **"vibe verification"**—a green proof checkmark creates dangerous false confidence.

**Core Thesis:** At scale, teams should **not** treat empirical and formal verification as competing alternatives. High-trust agentic engineering treats verification as a **layered, adversarial, risk-tiered system**:
- Use **empirical verification everywhere** (fast local checks, end-to-end `verify` skills, property-based tests, differential tests, mutation checks, and incident-driven evals) to unlock parallel agent execution while keeping verifiers honest. Maintainability sensors—lint thresholds tuned to AI failure modes, dependency rules, coupling/modularity reviews, and coverage-versus-mutation checks—extend the same loop to internal quality; they need self-correction guidance, visible suppressions, and failure-history telemetry so dead rules are pruned.
- Apply **formal verification selectively** where failure cost is highest (auth, permissions, payments, state machines, parsers, cryptography wrappers, compilers/kernels) using intent-first specification loops, explicit trusted computing bases (TCBs), and automated trust gates.
- Keep **Rattle-style end-to-end verified systems** firmly on the **R&D horizon** today—study the architecture, borrow the threat-modeling rigor, and do not deploy unmaintained research previews to production.

---

## 1. The Agent Verification Crisis: Four Failure Modes

As teams scale from running one coding agent to dozens or hundreds in parallel, traditional software assurance collapses along four distinct axes documented by GitHub Next and Microsoft Research's [PDD Kit project](https://githubnext.com/projects/pdd-kit/):

| Failure Mode | What Goes Wrong | Why It Happens with Agents | Consequence |
| --- | --- | --- | --- |
| **1. Plans Aren't Binding** | An agreed design doc or plan says what to build, yet the shipped implementation diverges on subtle edge cases. | Natural-language plans impose no hard constraint on the generated code. | Silent spec drift discovered in production rather than at merge time. |
| **2. Tests Check What Was Built** | Agents write both implementation and unit tests, producing healthy coverage numbers that mirror the code's own assumptions. | Shared blind spots: the agent tests the paths it implemented, not the requirements it missed. | CI is green while real user bugs or off-by-one boundaries (e.g., `$50` vs. `$49.99`/`$50.01`) slip through. |
| **3. Line-by-Line Review Doesn't Scale** | Humans fall back to reading PR diffs manually—impossible when agents land massive changes continuously. | Human attention is fixed; agent output scales horizontally. | Reviewers skim, rubber-stamp, and hope nothing critical slipped past. |
| **4. Vibe Verification** | Teams ask an agent to "formally prove" its code, and the agent emits weak invariants (e.g., `ensures true` or one-sided checks like "no bad token" satisfied by denying *all* logins). | Models optimize to make the checker turn green, discovering vacuous or underspecified contracts. | A green proof checkmark on the wrong spec—**worse than no checkmark** because it masquerades as mathematical assurance. |

Anthropic's [Claude Code verification post](https://claude.dev/blog/how-the-claude-code-team-thinks-about-verification/) frames the same dynamic operationally: without trustworthy verification loops, a developer can supervise only one or two agents at a time because they must inspect everything manually. **With strong verification loops, teams can run dozens or hundreds in parallel**—shifting the human role from reading every diff to defining what "done" means and reviewing evidence.

---

## 2. Empirical vs. Formal Verification: The Spectrum

Empirical and formal methods sit on a continuous spectrum of **assurance strength**, **cost**, **trusted base**, and **agent-automation leverage**:

| Technique | Category | Guarantee | Catches Well | Blind Spots / Limits | Agent Automation Leverage |
| --- | --- | --- | --- | --- | --- |
| Linters, Type Checkers, Static Patterns (`Semgrep`, `Infer`) | Static / Empirical | Structural & pattern invariants | Type errors, known vulnerability patterns, null/resource bugs | Doesn't prove business logic | Very high (fast, deterministic) |
| Unit Tests | Empirical | Selected concrete examples | Regressions in known cases | Shared agent bias; finite samples | Very high (cheap, fast) |
| End-to-End (E2E) Tests & Real App Driving | Empirical | Full-stack user flows | Integration breakage, UI/UX defects, broken wiring | Slower, flake risk if poorly built | High (via `verify` skills, CDP, simulators) |
| Property-Based Testing (`fast-check`, `Hypothesis`, `proptest`) | Empirical | Randomized stress against invariants | Edge cases, round-trip/idempotency/equivalence bugs | Probabilistic; still finite sampling | Very high (breaks single-example bias) |
| Differential Testing / DRT | Empirical | Agreement against an oracle/legacy system | Migration regressions, parser divergence, subtle semantic drift | Needs an oracle + output normalization | High (scales via generated inputs / traffic) |
| Mutation Testing (`Stryker`, `cargo-mutants`) | Meta-verification | Strength of tests or specs against injected faults | Weak assertions, vacuous contracts ("vibe verification") | Compute cost; equivalent mutants need triage | High (automates verifier grading) |
| Fuzzing & Deterministic Simulation (`OSS-Fuzz`, `TigerBeetle VOPR`, chaos loops) | Empirical (Exhaustive-ish) | Deep state/schedule exploration under deterministic seeds | Crashes, memory bugs, distributed race conditions, rare faults | Still bounded; needs fault-injectable harness | Medium-high (huge ROI for distributed systems) |
| Model Checking (`TLA+`, `Apalache`, `Quint`) | Formal (Design-level) | Exhaustive check of finite state-space protocol model | Deadlocks, split-brain, ordering/lease races | Model-to-code gap unless cross-checked via traces/DRT | High (agents draft specs; TLC finds counterexamples) |
| Bounded Model Checking (`Kani`) | Formal (Bounded Code) | Bit-precise proof up to loop/input bounds | Undefined behavior, panics, integer overflow, memory safety | Bound limits unless combined with inductive proofs | High (little manual proof engineering) |
| In-Place Deductive Verification (`Verus`, `LemmaScript`, `Pulse`, `Dafny`) | Formal (Code-level) | Unbounded mathematical proof of functional contracts | Off-by-ones, auth bypasses, invariants across *all* inputs | Spec quality, TCB wrappers, proof-engineering effort | Medium-high (rising rapidly with agentic proof loops) |
| End-to-End Verified Toolchain (`Rattle`/`AnTT`, `CompCert`, `seL4`) | Formal (Stack-level) | Proof from source/IR down to machine bytes / kernel model | Compiler miscompilations, UB, low-level concurrency/SIMD bugs | Huge engineering cost; trust ends at hardware/frontend model | Emerging / R&D frontier |

### Why Both Categories Are Non-Negotiable

Even the strongest formal verification efforts rely on empirical verification at their boundaries:
- **AWS Cedar** proves core authorization properties in Lean (`cedar-lean`) *and* runs millions of differential randomized tests (`cedar-drt`) comparing the Lean spec against the Rust production implementation.
- **PDD Kit** proves in-place contracts *and* explicitly tests every external dependency in the Trusted Computing Base (TCB) with empirical tests, labeling results distinctly as **Proven**, **Tested**, **Trusted**, or **Not applicable**.
- **Anthropic's Rattle** proves programs down to an x86/Linux model *and* relies on heavy fuzzing and Claude-driven red-teaming to validate that the formal x86 model matches real Intel/AMD silicon.

> **Mental Model:** *Empirical verification grounds your system in reality. Formal verification eliminates blind spots inside the model.*

---

## 3. Deep Dive: Anthropic's Claude Code Empirical Verification Strategy

Primary source: [*How the Claude Code team thinks about verification*](https://claude.dev/blog/how-the-claude-code-team-thinks-about-verification/) (Addy Osmani, Nov 16, 2026), reinforced by companion posts: [*How the Claude Code team does code review*](https://claude.dev/blog/solving-code-review-at-anthropic/) (Oct 15, 2026), [*Using a "chaos loop" to harden the Claude Docs launch*](https://claude.dev/blog/chaos-loop-claude-docs-launch/) (Nov 17, 2026), and [*Our PRs doubled every 45 days*](https://claude.dev/blog/our-prs-doubled-every-45-days/) (Dec 8, 2026).

### Key Reported Outcomes
- **~90%** of Claude Code's own code is written and reviewed by Claude.
- Across Claude Code CLI plus web, desktop, and mobile apps (June–October 2026), the **revert rate dropped by roughly two-thirds** while landing **more than seven times (7×) as many changes**.
- In internal testing on structured file generation, adding a **separate grader checking work against a rubric** improved task success by **up to 10 percentage points** over a standard prompting loop, with the largest gains on the hardest problems.
- Using a **"chaos loop"** to harden the Claude Docs launch resulted in **60 server errors across billions of requests**.

### The Economic Shift
What used to be expensive to *author* (E2E tests, benchmarks, specs, property harnesses) is now cheap to request from an agent. Once written, those artifacts execute as deterministic software repeatedly—burning minimal extra tokens.

### Three Highest-ROI Test Types

1. **End-to-End (E2E) Tests — "If you pick one, pick E2E"**
   - Difficult to fool: either the real user flow works or it doesn't.
   - Give agents "hands and eyes" on the live running system (browser automation / Chrome DevTools Protocol, iOS/Android simulators via MCP, desktop computer use, local API harnesses).
   - Use a **feature map** describing paths, shortcuts, selectors, and expected outcomes as both guide and grading rubric.
   - Codify startup and smoke testing in repository-local **`.claude/skills/` `verify` skills** placed close to the code they exercise. Invest heavily in keeping them fast and non-flaky.

2. **Property-Based Tests — Constraints That Can't Break**
   - Break the agent's single-example bias by generating thousands of inputs (`fast-check` for JS/TS, `Hypothesis` for Python, `proptest` for Rust).
   - Four universal properties found in nearly every codebase:
     - **Round-trip encoding:** `decode(encode(x)) == x`
     - **Invariants:** e.g., account balance is never negative
     - **Idempotency:** applying an operation twice equals applying it once (migrations, retries, normalization)
     - **Equivalence:** optimized code matches a naive reference implementation
   - Especially valuable during rewrites when production behavior has drifted from docs.

3. **Differential Tests — The Old System Is the Oracle**
   - Crucial for migrations and refactors where semantics must stay identical.
   - Run old and new implementations on randomized inputs or sampled production traffic, normalize irrelevant differences (e.g., whitespace), and maintain an explicit allowlist of *intended* behavioral changes.

### Keeping Verifiers Honest: Operational Mechanics

The Claude Code team treats its verification layer as a first-class engineering system with strict anti-gaming safeguards:

- **Changes Cannot Modify Their Own Checks:** `REVIEW.md` and gating rules are read from the **base/default branch**, never from the PR branch under review.
- **Reviews Bind to Commits:** A passing review on a stale commit is void; reviews run on fixed commits.
- **Cheap Checks First + Bounded Retries:** Run build, lint, and tests locally (via hooks or `/goal`) before pushing. Agents fix failures autonomously; if a check still fails after **3 rounds**, the agent stops and escalates to a human.
- **One Reviewer, Multiple Rounds:** Tuning a single primary reviewer with a scoped `REVIEW.md` and feeding prior round context forward beats stacking redundant, expensive reviewers.
- **Diff-Triggered Reliability Checklist:** A curated **39-item reliability checklist** pairs each past outage/PR with a trigger detectable from a diff (e.g., session storage changes trigger checking whether `--resume` still loads older transcripts). The agent inspects only the **3–10 triggered items** rather than re-reading everything.
- **Commit Stamps & Graduated Gate Modes (`off` / `observe` / `enforce`):**
  - Every commit is stamped with how it was verified—including `"none"` so unverified commits are queryable.
  - Commit gates start in **`observe` mode** to log would-be blocks and eliminate false positives before switching to **`enforce` mode**.
  - An escape hatch exists: commits can explain why verification was skipped, and after **two consecutive blocks** in a session, the next attempt is allowed through so agents don't deadlock.
- **Evaluating the Evaluators:**
  - Track merged-PR reverts, maintainer rejections, and size-matched clean controls.
  - Build a fixed, held-out benchmark from historical incidents and reverts (repo checked out at review time + one-sentence bug answer key).
  - Measure recall **separately at three stages**: *raw findings → post-verification → final review*, exposing where real bugs get filtered out.
  - Tag severity as **Important**, **Nit**, or **Pre-existing** so authors aren't blamed for legacy defects.
- **Turning Misses into Rules (Without Bloat):**
  - Pattern mining: recurring issues seen in **≥2 PRs** and detectable from a diff get challenged by **3 disprover agents**, then approved by a human PR before becoming a rule.
  - Replay evaluation: replay **3 bug finders** against incident PRs; if ≥2 catch it on a small diff, consider adding a rule to `REVIEW.md`.
  - **Strict Flaky-Test Policy:** Agents are forbidden from skipping flaky tests, adding sleeps, or retrying blindly. Either fix the root cause or **delete the test and document why**.
  - **Test-Suite Failure Modes to Avoid:** Flaky tests train the agent to re-run rather than fix the code; slow tests reduce how often agents test across batches and make pinpointing failures harder; heavier tests belong before commit rather than in the tightest inner loop.
- **Tune Recall to the Overfitting Point:** Improve recall until the next gain would overfit the evaluation rather than catch real bugs, then stop.
- **A Check That Pulls In a Reviewer Must Say Why:** The check should explain the reason to the reviewer instead of making them reconstruct it from the diff.
- **Keep a Fixed Eval Set Separate from Tuning:** Track merged reverts, maintainer rejections, and a size-matched clean control; score only findings that correctly describe the known bug, use clean changes as controls against over-flagging, and split tuning examples from the fixed held-out test set.
- **Routine Pruning:** Test suites, verification steps, and `.md` rule files grow monotonically unless actively pruned.

---

## 4. Deep Dive: Maintainability Sensors for Coding Agents

Primary source: [*Maintainability sensors for coding agents*](https://martinfowler.com/articles/sensors-for-coding-agents.html) (Birgitta Böckeler, Thoughtworks, May 27, 2026). This is the pragmatic companion to harness engineering: an agent harness is a system of **guides and sensors** that raises the probability of good outputs and enables self-correction before human review. Guides tell the agent what to do; sensors run alongside the agent, in the pipeline, on a schedule, or in production, and give it evidence to correct itself.

### Why Maintainability Is an Empirical-Verification Concern

Maintainability is *internal quality*: how easy and low-risk it is to change the codebase over time. Böckeler's warning signs are concrete—the number of files touched for a small adjustment grows, or changes start breaking things that used to work. Internal quality affects agents the same way it affects humans: a tangled codebase sends an agent to the wrong place, produces inconsistencies because it did not notice a duplicate, or forces it to load more context than the task should need. Functional tests and proofs do not cover this dimension, so empirical verification needs sensors that observe structure, coupling, regression strength, and sensor health.

### Sensor Types and Cadences

The experiment rebuilt an internal analytics dashboard (TypeScript, Next.js, React) with AI and almost no markdown guidance, to see what sensor feedback alone could do. Sensors split along two axes:

| Dimension | Categories | Examples from the experiment |
| --- | --- | --- |
| Mechanism | **Computational** (deterministic tool) vs. **Inferential** (LLM review against a prompt/checklist) | Type checker, ESLint, Semgrep/SAST, dependency-cruiser, tests + coverage, incremental mutation, GitLeaks pre-commit (computational); security review, data-handling review, modularity review (inferential); dependency freshness and coupling review (computational + inferential) |
| Cadence | **In-session** (fast feedback alongside the agent), **after integration / CI** (same computational checks on clean infrastructure), **repeated/scheduled** (drift detection), **production** | ESLint/typechecker/dependency rules/tests/mutation in-session and CI; security, data-handling, dependency-freshness, and modularity reviews on a slower cadence |

### Static Analysis Tuned to AI Failure Modes

Basic linting targets file- and function-level maintainability risk. The rules that most directly address common AI shortcomings—**maximum function arguments, file length, function length, and cyclomatic complexity**—were not active in ESLint's default preset and had to be configured. The cost-benefit balance has shifted: agents make custom rules and scripts much cheaper to write, and the benefit rises because agents produce hygiene mistakes humans would rarely make. Two cautions from the experiment: activating a new rule set always surfaced a mix of irrelevant and important issues, and too many rules can cause **feedback overload** and a spiral of over-engineered refactoring. Static analysis also cannot judge semantic quality, so it can create a false sense of security.

### Self-Correction Guidance and Exception Hygiene

A sensor should give the agent enough context to *self-correct*, not just fail. Böckeler built a custom ESLint formatter that rewrote warnings into guidance—for example, telling the agent to make a judgment call on `no-explicit-any` and, if it keeps the type, suppress it with a visible reason:

```ts
// eslint-disable-next-line @typescript-eslint/no-explicit-any -- (give reason why)
```

That turns warning management from silent suppression into a reviewable list. For thresholds, the agent was told it could slightly increase a limit when a refactor seemed unnecessary—preserving the constraint for future regressions instead of forcing a binary suppress-or-comply choice. Observations:

- Missing guidance mattered: the agent frequently increased the cyclomatic-complexity threshold until the prompt explicitly said a threshold raise was the absolute exception.
- Rules can conflict: `max-lines` and `max-lines-per-function` drove useful decomposition, but in React they also pushed complexity into long component property chains.
- Per-area semantics matter: `no-console` means "use the logger component" in the backend but "do not log directly" (or use a different logger) in the frontend.
- Exceptions (suppressions, raised thresholds) are a good starting point for code review, and warnings only stay useful if the baseline is kept clean.

### Dependency Rules and Cross-File Structure

Basic linting is mostly intra-file. For architecture, the experiment used deterministic **dependency rules** (`dependency-cruiser`) to enforce a layered module structure—for example, API clients must not import the orchestration services layer—and expanded each error message to recap the whole layering concept so the agent could self-correct. The agent violated the rules a handful of times after they were introduced and then fixed them from feedback; a rule requiring every new file to live in the predefined folder structure caught folders created outside the layout. This proved a useful replacement for describing structure in markdown, with a clear limit: these tools only express what can be derived from imports, filenames, and folders.

### Coupling Data, Modularity Review, and the Limits of Metrics

Coupling metrics (incoming/outgoing imports and calls per file, dependency-structure matrices) were extracted with a custom CLI. Visualizations were tedious for a human to interpret; a grounded markdown report from the CLI was more digestible, but the LLM's interpretation of raw coupling was lackluster and produced false alarms on deliberate patterns—a dependency-injection factory and a shared frontend/backend schema it called a "god module." Legitimate high-coupling hubs need suppression/context. Coupling data is more useful as **risk triage** (spot files with large impact radii before review) and for prioritizing where an AI reviewer spends tokens.

A fully inferential **modularity review** using Vlad Khononov's *Modularity Skills* prompts proved much more fruitful. It found duplicate route code, semantic duplication across pages calling the backend differently, repeated request parameters spread across 40+ files, and authentication code misplaced inside a wiring factory—while correctly interpreting the legitimate hubs. Running the analysis twice surfaced additional issues the first run missed, a reminder that important LLM reviews benefit from repetition. The review acted as "garbage collection" for technical debt the agent accumulated without human review or coupling expertise. Open questions: how to scope the review to changed files in a commit, and how to keep the prompt and its judgment consistent.

### Test Suite as a Regression Sensor: Coverage vs. Mutation

Tests are the ultimate specification of wanted behavior and the primary regression sensor; when a pre-existing test fails, the agent must decide "did I break something accidentally, or is this an intentional behavior change?" Two risks arise when agents generate tests without review: **coverage is not a sufficient indicator of test effectiveness**, and tests may encode faulty behavior (a correctness question outside this experiment). The sensor toolbox has different costs and strengths: coverage ($) shows executed lines; property-based testing ($) generates input combinations from invariants; fuzz testing ($$) checks input resilience; mutation testing ($$) injects small code faults to find missing assertions.

Böckeler's sharpest example: a `mappers.ts` helper had **100% statement coverage and 75% branch coverage** but no unit tests, and Stryker reported **13 surviving mutants**. Coverage was high because a large acceptance test called the functions—execution is not verification of impact. Mutation testing revealed the gap, and a custom CLI query script over Stryker's large JSON report kept results out of the agent's context window and enabled per-file, changed-files, and hotspot views. Mutation is compute-heavy, so it ran incrementally/manually rather than continuously. AI helped analyze mutation hotspots and build a prioritized plan for strengthening assertions; acceptance/approved-scenario tests can raise coverage while remaining assertion-light, which is exactly the gap mutation exposes.

### Sensor Operations, Telemetry, and Harness Integration

Treat the sensor layer as a system that must itself be maintained:

- **Log sensor state history on every check.** Trends answer whether sensors fail less often over time (guides/models improving), which sensors never fail (probably unnecessary), and which rules fail frequently (guides need strengthening). "Always green" is as suspicious as "always red."
- **Harness integration is reliability-limited.** A skill/`AGENTS.md` instruction to check sensors is easiest but was unreliable—agents often forgot or ran tools directly. Hooks, git hooks/pre-commit, and a custom Pi extension can force the check, but frequency and distraction need monitoring.
- **Adding a sensor needs a standard schema.** Per-sensor parsers were fragile; moving to a default JSON schema that wrappers produce lets the runner display and summarize new sensors without bespoke code.
- **Performance and sandboxability matter.** Slow stacks make sensors distracting and resource-heavy; tooling should be easy to place inside agent sandboxes.
- **Balance guides and sensors, and prune.** Once sensors are trusted, some markdown guidance can be deleted; guides and sensors must stay consistent, and both need routine pruning.
- **Sensor conflicts need watching.** Rules can pull against each other (the line-length/function-length tradeoff is one example), and unresolved tension can push complexity elsewhere.
- **Humans remain in the loop.** Sensors improved review and trust without removing human judgment; inappropriate metrics still need semantic interpretation and trade-off decisions.

### Mapping Sensors into the Layered Framework

| Sensor class | Default cadence | Layer / role |
| --- | --- | --- |
| Type checker, lint thresholds, AI-shortcoming rules | In-session + CI | Tier 0–1 empirical hygiene; self-correction guidance, reasoned suppressions |
| Dependency/layer rules, new-file placement | In-session + CI | Tier 1–2 architecture guardrail; deterministic and cheap |
| Coverage + mutation gap, mutation reports | Pre-merge/incremental | Tier 1–2 meta-verification; exposes weak assertions and coverage illusions |
| Coupling metrics + impact triage | On demand / scheduled | Review triage and reviewer token prioritization; noisy without semantic context |
| Modularity, security, data-handling reviews | Scheduled (inferential) | Periodic "garbage collection" for drift; repeat runs and suppress legitimate patterns |
| Sensor state history/trends | Persistent governance | Decide which rules to strengthen, prune, or retire; pair with guide pruning |

---

## 5. Deep Dive: GitHub Next & Microsoft Research's PDD Kit

Primary sources: [PDD Kit project page](https://githubnext.com/projects/pdd-kit/) (published Nov 2026; team: Alex Lavaee, Matthai Philipose, Maggie Appleton, Krzysztof Cieślak) and [`githubnext/pdd-kit`](https://github.com/githubnext/pdd-kit) (MIT License, created Dec 9, 2026, ~375 stars, actively updated).

### Core Philosophy: Proof-Driven Development (PDD)
PDD Kit is to formal methods what Spec Kit is to spec-driven development—shifting human review away from reading generated code line-by-line and toward **validating intent in plain language**, while mathematical proofs hold the code to that intent.

Its headline insight is tackling **specification alignment**:
> *"Your job is to make sure the spec captures what you want your code to do. In fact, this is your **only** job with PDD Kit, and PDD Kit gives you lots of help with it."*

### Key Workflows & Concepts

1. **Intent Elicitation via Decision Cards (Chopin & Pet Store Demo)**
   - Before writing code or proofs, the agent inspects the repo and surfaces plain-language **decision cards** explaining the relevant code context.
   - Example from the **Pet Store async login** case study (Rust/Axum/SQLite/Leptos, ~5,000 LoC): the user asked for *"You only get a token with the right password; only admin accounts get admin tokens."* PDD Kit caught the classic **one-sided spec trap**: proving "only right password gets a token" is trivially satisfied by a login that denies *everyone*. It asked explicitly whether the right password must *always* succeed (biconditional spec).
   - Example from the **shipping fee** README walkthrough: tests pass at `$49.99` and `$50.01`, missing `>` vs. `>=` at `$50.00`, and later adversarial checks discover checkout ignores a `$10` coupon (passing `$50` instead of `$40`).
   - Maintains a live "rough work" summary: flow diagram, spec landscape, mental-model sketch, and intent map tracing every requirement back to the user's words.

2. **Two-Agent Spec Review & Two-Adversary Proving**
   - **`pdd-plan` skill:** Settle intent → choose backends & write spec + examples → **Reviewer A** and **Reviewer B** independently audit the spec and examples → both must approve in the same round → write `plans/` and `research/` artifacts for human sign-off.
   - **`pdd-prove` skill:** Implement and prove against the approved spec → **Adversary A** and **Adversary B** try to break the implementation or find cases where the proof passes while violating intent → code/proof bugs loop back to repair; **spec bugs return to the human for approval and are never silently weakened**.

3. **Defeating Vibe Verification: SPOTs + Mutation Checking + Cross-Model Review**
   - **SPOTs (Small Proof-Oriented Tests):** Drawing on Microsoft Research's Apr 2026 [*Spotting Specification Gaps with Small Proof-Oriented Tests*](https://risemsr.github.io/blog/2026-04-16-spotting-specs/) (Nik Swamy & Shuvendu K. Lahiri), a SPOT is a small, concrete test case *proven directly from the spec alone* (ensuring "two-sided" specs strong enough for clients, not just implementations).
   - **Spec & Code Mutation Checking (`pdd-kit tool {backend} mutate`):** Plants one bug per clause/site (e.g., `<` → `<=`) in a scratch copy. If a mutant **survives**, the spec or proof fails to constrain that behavior. Unviable mutants exit `125` and are excluded from scoring.
   - **Equivalent-Mutant Independence:** Any surviving mutant claimed to be "equivalent" (no observable behavioral change) must be confirmed by a **reviewer from a different AI model family** than the one that wrote the spec.
   - **Differential Checking (`pdd-kit tool {backend} differential`):** Compares real code against a TLA+ model (via trace replay) or Pulse-extracted C code across edge cases and seeded inputs.

4. **Explicit Trusted Computing Base (TCB) & CI Trust Gate**
   - Every assumption outside the proof requires an explicit `// TRUSTED:` comment directly above it explaining *why* it is trusted (e.g., `check_password` wrapping `bcrypt::verify`, SQLite lookups, token signing).
   - `pdd-kit tool {backend} trust` / `.github/pdd-kit/trust-gate.mjs` enforces three invariants in CI:
     1. 1-to-1 correspondence between proof-tool assumptions and `// TRUSTED:` justifications.
     2. No hidden proof escapes (`assume`, `admit`, etc.).
     3. The release build compiles the exact same code the proof tool verified (even lexing C comments carefully so raw strings/trigraphs can't spoof `// TRUSTED:`).
   - **Pull Requests as Receipts:** Every result is labeled **Proven**, **Tested**, **Trusted**, or **Not applicable**. Once proven for all inputs, PDD Kit even **prunes redundant example-based unit tests**, keeping tests focused on the trusted boundary—making CI both stronger and smaller.

5. **Modular Architecture & Supported Backends**

| Target Language / Subject | Proof Backend | How Verification Works |
| --- | --- | --- |
| **Lean** | Lean 4 (via Lake) | Native proofs (default for greenfield/migration if no target language specified) |
| **Rust** | Verus | In-place contracts & proofs (`requires`/`ensures` inside `verus!`) |
| **TypeScript** | LemmaScript | In-place `//@` annotations translated to Lean 4 / Velvet 2 (Tech Preview) |
| **C** | Pulse for C (PAL) | In-place annotations; falls back to Pulse rewrite + KaRaMeL extraction when needed |
| **C#** | Pulse for C# (`palcs`) | In-place verification + IL check ensuring no `PalLang` escapes remain in prod builds |
| **Multi-actor protocols / state machines (any lang)** | TLA+ (`TLC` / `Apalache`) | Model checking + trace-replay differential tests against real code |
| **Other languages (e.g., Python, Go)** | *None* | Unit stays an explicit **trusted boundary** covered by empirical tests |

PDD Kit integrates via a shared core (`pdd-kit` CLI + `ast_grep` + pinned backends + MCP server) into **10 coding agents**: Pi, Atomic, OpenCode, Amp, Claude Code, Codex, Copilot CLI, Droid, Gemini CLI, and Kiro CLI.

**Caveat:** PDD Kit is explicitly a **research prototype** that can change significantly between releases, and it is honest about its TCB: in Pet Store, proofs hold *only* as strongly as the six trusted wrappers (`check_password`, DB lookups, etc.).

---

## 6. Deep Dive: Anthropic's Rattle (End-to-End Formally Verified Systems)

Primary source: [`anthropics/rattle`](https://github.com/anthropics/rattle) (Apache-2.0, created Dec 17, 2026, ~25,122 stars / ~1,901 forks).

> **CRITICAL STATUS WARNING:** Rattle explicitly states it is a **research preview, not maintained, not accepting contributions, and not security audited**. It contains **known holes** and must **not** be used for production deployment or verification of untrusted/malicious code.

### Why Rattle Matters Strategically
While PDD Kit lowers the barrier to verifying *existing* mainstream code via plugins and wrappers, Rattle explores a clean-slate answer to: *"What should a systems programming language and proof stack look like when AI models write most code?"*

Rattle consists of three major components:

| Component | Purpose | Key Design Choices |
| --- | --- | --- |
| **`rattle/`** | Rust-like, dependently-typed systems language + compiler + stdlib | `requires`/`ensures` contracts in AnTT; Polonius-style borrow checker; verifies `unsafe` blocks too; self-hosted O3 backend aiming for 10× faster debug builds and <100ms incremental edit-to-binary; bootstrapped from AnTT with byte-for-byte deterministic final builds. |
| **`antt/`** | Dependent type theory & proof assistant ("ant") | Predicative **Cartesian cubical type theory** with indexed/higher inductive types. Designed specifically for **agent-authored scale**: predictable implicit/instance solvers, **no mutable goal state** in tactics (bidirectional checking/synthesis), **opaque-by-default definitions** with controlled unfolding (Gratzer et al.) enabling parallel, declaration-level cached type checking. Minimal kernel (`fast` + Aeneas-verified `slow` kernel `antt-core`). |
| **`x86-model/`** | Formal operational semantics of x86-64 (TSO memory model) & Linux processes | Written in both Lean and AnTT; executable runner (`x86-run`). Includes Intel/AMD manual semantics plus observed chip-family deviations. Validated via heavy Claude red-teaming and hardware fuzzing—**tested, not proved** against real silicon. |

### Demonstrated Ambition & Scale
- **Verified `exprc` compiler:** One-line end-to-end theorem—when Linux loads and runs the emitted x86 bytes, they print what the source interpreter returns.
- **Verified `zlib`:** Three implementations (including hand-written inline AVX-512 assembly) proven against the same ~500-line RFC 1950/1951 spec, decompressing ~1.5× faster than `libdeflate` in preliminary benchmarks.
- **Verified ray tracer:** Proved from the rendering equation over real numbers down to floating-point, SIMD, BVH, and threads (competitive with Intel Embree in preliminary runs).
- **AnTT at mathematical scale:** Checked a translation of nearly all of Lean's **Mathlib (230,000+ theorems)** in ~6 minutes cold on 16 cores (preliminary), plus a 1.4 GB proof term check of a Lean proof of the Generalized Riemann Hypothesis (not yet peer-reviewed).
- **Executable `x86-model`:** Boots **Linux** from reset to shell on 4 processors, runs Linux-in-KVM, GCC, CPython/NumPy, OpenJDK with JIT, nginx, 70 frames of Doom, and even runs **Lean checking a proof about `x86-model` on `x86-model` itself**.

### Rattle's Exemplary Threat Model Honesty
One of Rattle's greatest contributions to engineering culture is how transparently it documents what is **proven** vs. **trusted** vs. **broken**:
- **Trusted Frontend:** Formal semantics exist at **MIR**, not surface syntax. Source-to-MIR lowering is trusted (and known to have silent miscompilation bugs where proofs end up verifying the *wrong* MIR).
- **Resource Exhaustion:** Stack overflow is modeled as allowed at any call, so a program that immediately overflows its stack vacuously satisfies any contract—**you still have to run it** to verify progress!
- **Unproved Properties:** No guarantees yet on timing, memory usage, side channels, or liveness.
- **FFI & Axioms:** Calling C imports its declared contract as an axiom; one false axiom voids *all* guarantees including memory safety.
- **Bootstrapping & Caches:** The final `rattle` executable links unverified AnTT + musl; stale AnTT caches and inferred custom axioms have yielded known soundness holes; `--unproved` builds make zero guarantees.
- **Environment Assumptions:** Assumes no debugger, no `/proc/self/mem` tampering, standard FDs open, no broken hardware/kernel, x86-64 Linux only.

**Takeaway for Teams:** Rattle proves that AI-assisted formal verification can scale to real systems performance (SIMD, multithreading, O3 optimization)—and simultaneously shows why **human-reviewed specs, explicit threat models, and runtime execution** remain mandatory even at the theoretical extreme.

---

## 7. Industry-Wide Landscape Research

Across cloud infrastructure, compilers, distributed databases, security, and everyday product engineering, organizations converge on hybrid verification pipelines. GitHub metrics below were verified via GitHub API on **2026-12-20**.

| Project / Ecosystem | Organization / Maintainers | Category | Lang | Stars (Dec 2026) | License | Approach & Best-Use Case | Key Tradeoff |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [**Kani**](https://github.com/model-checking/kani) | AWS / Model Checking | Bounded Model Checking | Rust | ~3,940 | Apache-2.0 | Bit-precise CBMC-backed verifier checking Rust harnesses for UB, panics, overflows, and assertions. | Loop/input unwinding bounds limit unbounded proofs. |
| [**verify-rust-std**](https://github.com/model-checking/verify-rust-std) | Rust Foundation / Model Checking | Stdlib Verification | Rust | ~397 | Custom / Multi | Tool-agnostic effort uniting `Flux`, `ESBMC`, `Kani`, `KMIR`, and `VeriFast` to prove Rust's standard library safe. | Fragmented tooling; long-term ecosystem effort. |
| [**Cedar** + **cedar-spec**](https://github.com/cedar-policy/cedar-spec) | AWS | Hybrid Formal + DRT | Rust / Lean | ~1,969 / ~251 | Apache-2.0 | Gold-standard **dual pipeline**: Lean 4 formal spec & proofs (`cedar-lean`) + millions of differential randomized tests (`cedar-drt`) vs. Rust prod code. | Maintaining spec-code equivalence takes discipline. |
| [**Verus**](https://github.com/verus-lang/verus) | MSR / CMU / ETH / VMware et al. | Deductive Verification | Rust | ~4,402 | MIT | Z3-powered in-place verification of Rust systems code (including unsafe/concurrent patterns). PDD Kit's flagship backend. | Steep proof ergonomics without agent assistance; Z3 flakiness on complex lemmas. |
| [**Dafny**](https://github.com/dafny-lang/dafny) | Amazon / Community | Verification-Aware Lang | C# / Multi | ~3,755 | MIT-style* | Languages & contracts compiled to C#/Go/Py/JS/Java; heavily used at AWS for crypto/auth/policy verification. | Writing in Dafny vs. native production language adds friction. |
| [**Lean 4**](https://github.com/leanprover/lean4) | Lean FRO | Proof Assistant / Lang | Lean | ~11,107 | Apache-2.0 | Expressive theorem prover and functional language; backbone of `cedar-lean`, Mathlib, LemmaScript targets, and AI-for-math/proof research. | Proof engineering effort for imperative/stateful code. |
| [**Aeneas**](https://github.com/AeneasVerif/aeneas) | Inria / Microsoft / Community | Translation Verification | OCaml / Rust | ~1,542 | Apache-2.0 | Translates safe Rust to pure functional models in Lean/Coq/HOL4/F* (used to verify AnTT's slow kernel!). | Covers a clean subset of Rust; less seamless for raw unsafe. |
| [**F\* & Pulse / PAL**](https://github.com/FStarLang/FStar) | MSR / Inria | Proof-Oriented Lang | F* / C / C# | ~3,175 / ~19 | Apache-2.0 | Separation-logic verification for C/C# (used in Project Everest/HACL* crypto and PDD Kit's Pulse backends). | Specialist learning curve outside agent workflows. |
| [**LemmaScript**](https://github.com/midspiral/lemmascript) | Midspiral | Deductive Verification | TypeScript | ~260 | MIT | Tech preview enabling `//@` contracts directly in TypeScript, lowered to Lean 4 (Velvet 2) or Dafny. | Tech preview; JS/TS runtime semantics & subset limits. |
| [**Z3**](https://github.com/Z3Prover/z3) | Microsoft Research | SMT Solver | C++ | ~13,157 | MIT-style* | Core automated reasoning engine powering Verus, Dafny, F*, Boogie, and policy/network checks. | Solver timeouts & opaque quantifier instantiation. |
| [**TLA+ (TLC)**](https://github.com/tlaplus/tlaplus) | Leslie Lamport / Linux Fdn | Model Checking | Java / TLA+ | ~3,472 | MIT | Battle-tested at AWS, Azure, MongoDB, Confluent for distributed consensus, replication, and lease protocols. | Verifies *design*, not code; state-space explosion. |
| [**Apalache**](https://github.com/apalache-mc/apalache) & [**Quint**](https://github.com/informalsystems/quint) | Informal Systems | Symbolic MC / Modern Spec | Scala / TS | ~664 / ~2,409 | Apache-2.0 | SMT-based symbolic model checking for TLA+ and ergonomic TypeScript-like executable specs (Quint) bridging engineers and formal models. | Still requires code-conformance checking (e.g., trace replay). |
| [**CompCert**](https://github.com/AbsInt/CompCert) | Inria / AbsInt | Verified Compiler | Rocq | ~2,312 | Multi* | Industry benchmark for formally verified C compilation in aerospace/critical embedded systems. | Lower optimization peak than GCC/LLVM; C subset limits. |
| [**seL4**](https://github.com/seL4/seL4) | seL4 Foundation | Verified Microkernel | C / Isabelle | ~5,996 | GPL/BSD* | Historic end-to-end proof from abstract spec to C and binary for an OS microkernel. | Massive multi-person-year human proof investment. |
| [**Infer**](https://github.com/facebook/infer) | Meta | Static Analysis | OCaml | ~15,798 | MIT | Compositional separation-logic static analyzer catching null derefs, data races, and leaks on huge CI diffs at Meta scale. | Focuses on bug classes, not full functional correctness. |
| [**Semgrep**](https://github.com/semgrep/semgrep) | Semgrep | Lightweight SAST | C / Multi | ~18,398 | LGPL-2.1 | Fast, source-like custom pattern rules ideal for diff-level guardrails and turning repeated agent mistakes into CI gates. | Syntactic/local unless using pro dataflow modes. |
| [**OSS-Fuzz**](https://github.com/google/oss-fuzz) | Google | Continuous Fuzzing | Multi | ~13,044 | Apache-2.0 | Continuous coverage-guided fuzzing catching tens of thousands of memory/parser/crypto bugs in OSS infrastructure. | Finds crashes/sanitizer violations; needs oracles for logic bugs. |
| [**TigerBeetle (VOPR)**](https://github.com/tigerbeetle/tigerbeetle) | TigerBeetle | Deterministic Simulation Testing (DST) | Zig | ~17,645 | Apache-2.0 | Deterministic single-threaded simulation of entire clusters with injected network/disk faults, replayed from a single seed. | Architecture must abstract I/O, time, and randomness cleanly. |
| [**Hypothesis**](https://github.com/HypothesisWorks/hypothesis) / [**fast-check**](https://github.com/dubzzz/fast-check) / [**proptest**](https://github.com/proptest-rs/proptest) | OSS Ecosystems | Property-Based Testing | Py / TS / Rust | ~9.4k / ~5.5k / ~2.3k | MPL / MIT / Apache | Shrinking, seed-reproducible property generators uncovering subtle edge cases agents overlook. | Requires humans/agents to write good invariants, not tautologies. |
| [**StrykerJS**](https://github.com/stryker-mutator/stryker-js) / [**cargo-mutants**](https://github.com/sourcefrog/cargo-mutants) | OSS Ecosystems | Mutation Testing | TS / Rust | ~3.5k / ~1.4k | Apache / MIT | Injects targeted bugs to measure whether tests or proofs actually *fail* on broken code. | Runtime cost; requires incremental/diff-scoped execution in CI. |

*\*Note: GitHub API returned `NOASSERTION` for repos using multi-license or custom license files (e.g., dual MIT/Apache, GPL/BSD, or academic/commercial terms).*

### Converging Industry Patterns (2026)

1. **"Model/Spec + Differential Testing" (The AWS Cedar Pattern):** Rather than waiting for full end-to-end verified toolchains, high-assurance teams write a clean formal specification (Lean, TLA+, Quint) and continuously hammer production code against it using differential randomized testing and trace replay.
2. **Agentic Verification Pipelines & Independent Graders:** Nearly every leading team separates **generation** from **verification**—using different prompts, different tool boundaries (read-only base-branch rules), or even **different model families** (PDD Kit's equivalent-mutant reviewer).
3. **Mutation Testing as an Anti-Vibe-Verification Gate:** Checking the *checker* by injecting bugs (`Stryker`, `cargo-mutants`, PDD Kit's `mutate`) is moving from academic niche to mandatory CI hygiene because agents easily write tautological tests and weak postconditions.
4. **Deterministic Simulation Testing (DST) & Chaos Loops:** For distributed systems where formal code proofs are still prohibitive, deterministic fault injection (FoundationDB, TigerBeetle VOPR, Antithesis, Anthropic's Claude Docs chaos loop) delivers extraordinary bug-finding leverage per compute dollar.

---

## 8. Unified Framework: Risk-Tiered Verification at Scale

Do **not** try to formally verify 100% of a product repository. Match verification investment to **blast radius × reversibility × state complexity**:

| Tier | Example Surfaces | Empirical Layer (Mandatory) | Formal / Meta Layer | Review Mode |
| --- | --- | --- | --- | --- |
| **Tier 0: Low Risk** | Docs, internal scripts, simple UI styling, non-critical glue | Type check, lint thresholds with self-correction guidance, dependency/placement rules, basic smoke / `verify` skill | None | Automated green CI + spot check / commit stamp |
| **Tier 1: Standard Product** | CRUD endpoints, UI flows, analytics pipelines, background jobs | Fast unit + E2E user flows + dependency rules + coverage-vs-mutation gap + diff-triggered checklist + base-branch `REVIEW.md` | Optional Semgrep guardrails; incremental mutation on core logic; sensor history telemetry | Agent review + observe/enforce commit gate; human on 3-round failure |
| **Tier 2: High Risk** | Auth/RBAC, billing/pricing, migrations, parsers/serializers, rate limiters, retries | E2E + **property-based tests** + **differential tests** (migrations) + **mutation testing** + scheduled modularity/security/data-handling reviews | **PDD-style in-place proofs** (`Verus`, `LemmaScript`, `Pulse`, `Kani`) + SPOTs + `// TRUSTED:` gate | Human reviews **intent & spec + PR receipt**, not every line |
| **Tier 3: Critical / Core Infra** | Distributed consensus, financial ledgers, crypto wrappers, compilers, kernels, sandboxes | DST / Chaos loops + continuous fuzzing (`OSS-Fuzz`) + hardware/env validation | **TLA+/Apalache/Quint** model + trace replay + **Lean/Verus/Kani/F\*** proofs (R&D track: Rattle/AnTT) | Formal threat model + external audit + human sign-off on TCB & axioms |

### The Eight Non-Negotiable Principles

1. **Separate Authoring from Judging:** Verification rules, `REVIEW.md`, and CI gates must live outside the PR's writable scope (base branch).
2. **Ground Specs in Intent, Not Code:** Review plain-language intent artifacts, decision cards, and concrete SPOTs before authorizing proofs.
3. **Kill Vacuous Checks:** Use mutation testing on *both* test suites and formal specs; require independent/cross-model review for claimed equivalent mutants.
4. **Make Assumptions Explicit & Small:** Name every unproved dependency with `// TRUSTED:` (or axiom audits), test each wrapper empirically, and fail CI on unjustified assumptions.
5. **Run Real Systems:** Formal models prove *abstract claims*, never hardware bugs, OOMs, or stack overflows (as Rattle itself warns). Always pair proofs with runtime execution.
6. **Roll Out via `observe` → `enforce`:** Stamp commits (`"none"` included), observe false positives first, cap automated retries (e.g., 3 rounds), and provide documented escape hatches.
7. **Evaluate & Prune Continuously:** Track revert rates, stage-by-stage recall, flake rates, and sensor-state history. Delete unfixable flaky tests, prune redundant rules/unit tests once superseded by stronger checks, and retire rules/sensors that never fail.
8. **Give Sensors Actionable Feedback and Keep Exceptions Visible:** Put self-correction guidance in lint/rule messages, require a reason for suppressions and threshold raises, and review exceptions as a signal of process friction.

---

## 9. Verified Source Index

1. **GitHub Next — PDD Kit Project Page (Nov 2026):** https://githubnext.com/projects/pdd-kit/
2. **GitHub Next / Microsoft Research — `githubnext/pdd-kit` Repository:** https://github.com/githubnext/pdd-kit (incl. `README.md`, `packages/core/docs/proof-backends.md`, `packages/core/docs/spec-quality.md`)
3. **Anthropic / Addy Osmani — *How the Claude Code team thinks about verification* (Nov 16, 2026):** https://claude.dev/blog/how-the-claude-code-team-thinks-about-verification/
4. **Anthropic — Companion Engineering Posts:**
   - *How the Claude Code team does code review* (Oct 15, 2026): https://claude.dev/blog/solving-code-review-at-anthropic/
   - *Using a "chaos loop" to harden the Claude Docs launch* (Nov 17, 2026): https://claude.dev/blog/chaos-loop-claude-docs-launch/
   - *Our PRs doubled every 45 days. Here's how code review kept up.* (Dec 8, 2026): https://claude.dev/blog/our-prs-doubled-every-45-days/
5. **Anthropic — `anthropics/rattle` Repository (Dec 17, 2026):** https://github.com/anthropics/rattle/tree/main (incl. `README.md`, `rattle/README.md`, `rattle/docs/THREAT_MODEL.md`, `antt/README.md`, `x86-model/README.md`, `rattle/examples/zlib/README.md`, `rattle/examples/ray_tracer/README.md`)
6. **Microsoft Research (Nik Swamy & Shuvendu K. Lahiri) — *Spotting Specification Gaps with Small Proof-Oriented Tests* (Apr 16, 2026):** https://risemsr.github.io/blog/2026-04-16-spotting-specs/
7. **AWS Cedar Verification:** https://github.com/cedar-policy/cedar-spec · https://github.com/cedar-policy/cedar
8. **Rust Verification Ecosystem:** https://github.com/model-checking/kani · https://github.com/model-checking/verify-rust-std · https://github.com/verus-lang/verus · https://github.com/AeneasVerif/aeneas
9. **Proof Assistants & Languages:** https://github.com/leanprover/lean4 · https://github.com/dafny-lang/dafny · https://github.com/FStarLang/FStar · https://github.com/midspiral/lemmascript · https://github.com/Z3Prover/z3
10. **Model Checking & Simulation:** https://github.com/tlaplus/tlaplus · https://github.com/apalache-mc/apalache · https://github.com/informalsystems/quint · https://github.com/tigerbeetle/tigerbeetle
11. **Static Analysis, Fuzzing, Property & Mutation Testing:** https://github.com/facebook/infer · https://github.com/semgrep/semgrep · https://github.com/google/oss-fuzz · https://github.com/HypothesisWorks/hypothesis · https://github.com/dubzzz/fast-check · https://github.com/proptest-rs/proptest · https://github.com/stryker-mutator/stryker-js · https://github.com/sourcefrog/cargo-mutants
12. **Birgitta Böckeler (Thoughtworks) — *Maintainability sensors for coding agents* (May 27, 2026):** https://martinfowler.com/articles/sensors-for-coding-agents.html
