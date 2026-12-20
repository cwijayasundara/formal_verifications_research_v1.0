# Formal Verification White Paper + Reference Harness ("ProofLab") — Design Doc

**Date:** 2026-12-20
**Status:** Awaiting approval
**Working title:** *From Vibe Verification to Mathematical Proof: Building Formally Verified Systems in the Agent Era*

## Intent & Why

The repo already holds a research package about verifying agent-generated code at scale (`docs/verifying-agent-code-at-scale.md`, `docs/implementation-plan.md`, `docs/interactive-guide.html`). The user needs a **comprehensive LinkedIn white paper on formal verification**, in the same evidence-backed, first-person style as the published article *From Accidental Swarms to Governed Teams: Building Secure Multi-Agent Systems* (Dec 2026), which pairs a literature/industry narrative with the author's own builds and measured results.

Rather than only repackaging the research synthesis, we will **implement the adoption roadmap in this repo as a small runnable reference harness ("ProofLab")**, measure it honestly, and write the white paper around the build + measurements. The paper's "what I built and measured" section is therefore original evidence, not only synthesis.

## Goals

1. Build a runnable Rust reference project (`reference/`, named **ProofLab**) that realizes the Phase 0–2 artifacts of `docs/implementation-plan.md` on two realistic Tier-2/3 demo modules:
   - `pricing`: coupon discount + free-shipping cutoff + order total (in-place Verus contracts).
   - `auth`: token issue / refresh / revoke / expire state machine (TLA+ model + Rust implementation + trace replay).
2. Implement the roadmap's supporting harness artifacts:
   - Phase 0: local `verify` skill + `scripts/verify.sh`, root `REVIEW.md` pinned as base-branch rules, `Verified-By:` commit-stamp gate (`off`/`observe`/`enforce` + escape hatch), 3-round escalation protocol documented in the skill.
   - Phase 1: property-based tests (`proptest`), differential tests (`legacy` oracle + allowlist), mutation testing (`cargo-mutants`), diff-triggered reliability checklist engine + seeded checklist, seeded-defect evaluation harness, rule promotion/pruning evidence.
   - Phase 2: plain-language intent artifact + decision cards + spec landscape, Verus in-place proofs + SPOTs, TLA+ model checked with TLC, spec-clause mutation harness (Verus + TLA+), `// TRUSTED:` TCB annotations + `trust-gate.mjs`, PR verification receipt + validator, CI workflow skeleton adapted to the real toolchain.
   - Phase 3: not built (honest scope boundary); the paper covers it as frontier R&D (Rattle/AnTT, DST, `verify-rust-std`) using the already-verified sources.
3. Run the harness and capture reproducible results in `reference/RESULTS.md` (and supporting logs): verifier results, test counts, mutation scores, TLC state counts, spec-mutation kills, trust-gate positive/negative tests, stamp-gate tests, seeded-defect detection by layer (v1 empirical vs v2 formal), timings, and pruned tests.
4. Write `docs/formal-verification-whitepaper.md` (~5,000–6,500 words) in the reference article's structure and voice, with original measured results, honest limitations, 10 principles, and a source index. Add static SVG figures under `docs/figures/` embedded in the paper.
5. Wire the existing package to the new artifacts: link white paper + reference implementation from `docs/implementation-plan.md` (and the research synthesis), without falsely ticking org-level exit gates.

## Non-Goals

- Building a production verification product, CI service, or full org rollout.
- Actually proving all of Rattle/AnTT/Lean/CompCert or installing every tool in the industry matrix.
- Running independent LLM reviewer/adversary subagents (no subagent tool; not available). The paper must say this plainly rather than implying multi-agent review happened.
- Replacing the existing research package or interactive guide.
- Publishing to LinkedIn or pushing to a remote (local git only).

## Anti-Goals

- Fabricating benchmarks, historical incident data, or team metrics. All measurements must be produced by scripts in this repo and reproducible from documented commands.
- Claiming a formal proof proves more than its contracts/assumptions: every trusted boundary, unproved property, and model-to-code gap must be named.
- Treating formal verification as a replacement for empirical tests: boundary/trusted code stays empirically tested; the paper argues layered verification.
- Producing a "vibe verification" demo (vacuous specs like `ensures true`, one-sided auth spec, or unproved `assume`/`admit` left in).
- Turning the white paper into a tool catalog dump; it must tell a single argued story with evidence.

## Constraints

- Local toolchain available / verified during recon: macOS arm64, Rust 1.99.1 + rustup 1.100.1 (installed for Verus), Node 26, Python 3.15, OpenJDK 21 (for TLC), Homebrew (`cargo-mutants` installable), network access for pinned tool downloads. Verus `release/0.2026.12.13.c2ee748` and `tla2tools.jar` v1.8.0 were confirmed working on this machine.
- Toolchain binaries must not be committed; scripts should resolve/download into a git-ignored `.tools/` directory with pinned versions and a README note. Exact commands documented.
- Repo currently has no git repository. We will initialize git locally, commit baseline docs on `main`, and do all implementation on branch `formal-verification-whitepaper` (never commit this work to `main`).
- All external facts/statistics in the white paper must be traceable to the existing verified source synthesis (`docs/verifying-agent-code-at-scale.md`) or Primary URLs already cited there; new claims must be from our own measured runs.
- Demo code must be small enough to read (roughly <800 LoC of Rust + TLA+ + harness scripts) while genuinely exercising every roadmap artifact.

## Approaches Considered

1. **Write-only white paper** (rejected by user in favor of option 2): fastest, but no original build/measurement evidence; would read like a summary of existing docs.
2. **Build a runnable reference harness ("ProofLab") + measure + write white paper (chosen):** heavier, but mirrors the reference article's authority and validates that the roadmap's artifacts are practical. Scope is a demo, not an org rollout; measurements are real and reproducible.
3. **Full org-style Phase 0–3 rollout** (rejected): impossible here (no production app, team, or PR history); would force fabricated metrics. Phase 3 and independent-review mechanics are documented as gaps instead.
4. **Language choice within option 2:** Rust + Verus + TLA+/TLC chosen because Rust is installed and Verus has a working arm64-macOS release, while TLA+/TLC runs on installed OpenJDK. Alternative (TypeScript/LemmaScript/Quint) lacks a mature verified backend/toolchain here; Python/Go have no PDD Kit in-place backend.

## Design

### 1. Repo layout (new files)

```
reference/                         # ProofLab crate + harness
  README.md                        # maps each artifact to implementation-plan.md phases
  RESULTS.md                       # measured results, commands, timings, environment
  Cargo.toml / Cargo.lock
  src/
    lib.rs
    pricing.rs                     # Tier-2 verified core (Verus contracts in-place)
    pricing_legacy.rs              # naive oracle for differential testing
    auth.rs                        # token state machine (TLA+ trace-replay target)
    boundary.rs                    # // TRUSTED: input parsing/validation wrappers
  tests/
    unit_baseline.rs               # small example-based tests (some pruned later)
    property.rs                    # proptest: round-trip/invariant/idempotency/equivalence
    differential.rs                # legacy-vs-new + approved-diff allowlist
    trace_replay.rs                # replays TLA+-derived action traces through auth.rs
    trusted_boundary.rs            # empirical tests for every // TRUSTED: wrapper
  verification/
    intent/
      pricing-intent.md            # intent artifact + decision cards + spec landscape
      auth-intent.md               # token lifecycle intent + decisions + spec landscape
    tla/
      AuthToken.tla / .cfg         # TLC-checked model + invariants
      SpotTests.tla                # small concrete spec-only checks (or Verus SPOTs)
    spots/                         # Verus SPOT proof functions (if separate from src)
  evaluation/
    defects/*.patch                # seeded defect corpus (code + spec mutants) for layer recall
    checklist.json                 # diff-triggered reliability checklist data
    README.md                      # benchmark methodology + clean baseline
  scripts/
    verify.sh                      # fast local checks (<2 min target)
    check-verify-stamp.sh          # Verified-By gate: off/observe/enforce + escape hatch
    check-verify-stamp.test.sh     # tests for the gate
    trust-gate.mjs                 # TCB/escape/trusted-comment CI gate
    trust-gate.test.mjs            # positive + seeded-violation tests
    mutate-spec.py                 # clause-flip spec mutation runner (Verus + TLA+)
    diff-checklist.mjs             # evaluates triggered checklist items from changed paths
    diff-checklist.test.mjs
    check-receipt.mjs              # validates PR receipt statuses/fields
    eval-layers.py                 # runs seeded defects through v1/v2 stage subsets
    fetch-tools.sh                 # pinned toolchain download into .tools/
    ci-local.sh                    # mirrors the CI workflow locally
  PR_RECEIPT.md                    # receipt for the demo change (Proven/Tested/Trusted/N/A)
REVIEW.md                          # root base-branch review rules (Phase 0)
AGENTS.md (append-only section)    # Pi/Codex repo instructions pointing to verify skill? (optional; keep minimal)
.pi/skills/verify/SKILL.md         # repo-local Pi verify skill (Phase 0)
.github/workflows/verification.yml # CI skeleton (empirical + formal/trust-gate + mutation)
docs/formal-verification-whitepaper.md
docs/figures/fig-*.svg             # 4–6 static SVG figures for the paper
docs/superpowers/plans/2026-12-20-formal-verification-whitepaper-plan.md  # implementation plan
.tools/                            # git-ignored pinned binaries (verus, tla2tools.jar)
.gitignore
```

### 2. Demo logic (ProofLab)

- **Pricing (`pricing.rs`)** — Verus-verified in place, same source used by the build via `cargo verus` (or exact-source check in trust gate if build integration requires a wrapper):
  - `apply_coupon(subtotal_cents: u64, percent: u64) -> u64`: floor rounding; requires `percent <= 100`; ensures result ≤ subtotal and exact floor formula (u128 intermediate).
  - `shipping_fee(total_after_discount: u64) -> u64`: `0` iff total ≥ 5000, else 500 (biconditional ensures).
  - `order_total(subtotal_cents: u64, percent: u64) -> u64`: validates bounded input (`<= MAX_SUBTOTAL_CENTS`), ensures exact coupon-then-shipping composition and no overflow.
  - Decision cards pin ambiguities before proving: inclusive `$50` cutoff, coupon applied before cutoff, floor rounding, bounded input cap, one-sided vs biconditional shipping/auth specs.
  - `pricing_legacy.rs`: intentionally naive/reference implementation with a known intended change (e.g., applies shipping cutoff to pre-discount subtotal) so differential testing has a realistic allowlist entry; all other outputs must match.
- **Auth (`auth.rs` + `AuthToken.tla`)** — design-level model checking + trace-replay conformance:
  - TLA+ state machine: token states `issued/active/revoked/expired`, actions `issue`, `activate`, `refresh`, `revoke`, `expire`; invariants: revoked/expired never usable, refresh never resurrects terminal states, role/identity immutable, no refresh after revoke, bounded token lifetime.
  - TLC exhaustively checks the finite model (bounded tokens/TTL) and dumps reachable state graph; a script/test extracts action traces from the TLA+ state graph and replays them against `auth.rs`, asserting identical accept/reject and state transitions.
  - Rust implementation stays small and readable; tests cover the trusted boundary (clock/expiry input).
- **Trusted boundary (`boundary.rs`)**: thin wrappers (e.g., coupon percentage parsing, clock/now value) annotated `// TRUSTED: <why>` above each; each has an empirical test named in the trust-gate mapping. Verified core takes validated inputs so the TCB stays small and explicit.

### 3. Roadmap artifact mapping (must all be real and runnable)

- **Phase 0**
  - `.pi/skills/verify/SKILL.md`: boot/run instructions, fast deterministic checks, feature map (checkout pricing boundary cases; auth token lifecycle), 3-round fix/escalate protocol, flaky-test policy.
  - `REVIEW.md`: severity tags (`Important`, `Nit`, `Pre-existing`), non-negotiable rules (no skip/sleep/retry; changes cannot alter base rules; no new escapes/`// TRUSTED:` without approval), 10–12 item diff-triggered checklist with trigger/check/origin (origin = public pattern/source or seeded defect ID, not invented production incidents).
  - `check-verify-stamp.sh`: reads commits/PR body for `Verified-By:` trailer; modes `off` (pass), `observe` (log would-block, exit 0), `enforce` (block missing stamp or `none` without `Verification-Skip-Reason:`); session counter escape hatch after 2 consecutive blocks in same session (via state file); tested with fixtures.
  - `verify.sh`: `cargo fmt --check`, `cargo clippy -D warnings`, `cargo test`, quick smoke; target <2 min and measured.
- **Phase 1**
  - `property.rs` (proptest): round-trip for rule/config codec, pricing invariants, coupon-code normalization idempotency, optimized-vs-naive equivalence on in-domain inputs.
  - `differential.rs`: deterministic seeds, samples, normalized outputs, allowlist file/constant entry for the one intended legacy change; reports match/allowlisted/mismatch counts.
  - `cargo-mutants` diff-scoped run on pricing/auth (install via brew or pinned binary; if unavailable, document and use a committed equivalent mutation script — but brew formula is available).
  - `diff-checklist.mjs`: path/glob triggers; prints only triggered items for a given diff (typically 3–10); tested.
  - `evaluation/defects/` + `eval-layers.py`: **seeded-defect benchmark** (clearly labeled seeded, not historical production incidents), e.g. 12 seeded code/spec defects on pricing/auth with a clean baseline run. Reports detection rate at stages: raw unit tests → property/differential → mutation+proof/formal (v2) and spec-mutation/SPOT (intent gaps). Also documents clean-control false-positive outcomes (all clean stages pass).
  - Pruning evidence: example-based unit tests superseded by Verus proofs are removed; RESULTS.md records counts before/after and keeps trusted-boundary/e2e tests.
- **Phase 2**
  - Intent artifacts: decision cards + human-approved intent + spec landscape (prove vs trust) for pricing and auth.
  - Verus proofs in `pricing.rs`; SPOTs as concrete Verus proof functions (positive and negative boundary cases) proving the spec is two-sided.
  - TLA+ model + TLC run (output captured); trace replay test.
  - `mutate-spec.py`: applies clause-flip mutants to copies of pricing contracts and TLA+ spec (e.g., `>=`→`>`, `==`→`!=`/remove invariant, role mutation), runs Verus/TLC (and SPOTs) expecting each mutant killed; classifies killed-by-proof / killed-by-SPOT / survived / unviable. Any survivor reviewed; no fabricated "equivalent" claims without independent model-family review (we have none, so survivors are reported as gaps).
  - `trust-gate.mjs`: scans `src/`, `verification/`, checks (1) proof escapes (`assume`, `admit`, `sorry`, `axiom`, `external_body`, `unsafe` where disallowed) zero or allowlisted; (2) every `// TRUSTED:` comment has non-empty justification and a mapped empirical test function; (3) exact-source claim: verified pricing source is the same bytes compiled by the release build / or documented hash check; (4) seeded violation fixtures cause non-zero exit.
  - `PR_RECEIPT.md` + `check-receipt.mjs`: statuses Proven/Tested/Trusted/Not applicable, spec mutation score, escapes count, new trusted assumptions; validator test.
  - CI workflow runs empirical, mutation, trust gate, Verus, TLC; `ci-local.sh` exercises the same commands.
- **Phase 3**: paper section only; explicitly out of build scope.

### 4. White paper design

Path: `docs/formal-verification-whitepaper.md`. Voice: first-person, direct, evidence-first, no hype; numbers from `reference/RESULTS.md`; ~5,000–6,500 words. Structure modeled on the reference article:

- **Title + subtitle + byline/date** (author: Chaminda Wijayasundara; December 2026).
- **Executive summary**: the agent-era verification problem; the core thesis (tests sample, proofs quantify, but proofs only as good as specs + TCB); what I built (ProofLab) and headline measured results (exact numbers filled from RESULTS.md); the four or five conclusions as bolded standalone lines.
- **1. The failure mode: green checks on the wrong thing** — four failure modes, tests checking what was built, one-sided/vacuous specs, vibe verification; why empirical evidence is necessary but not sufficient.
- **2. What formal verification actually guarantees** — spectrum from tests to model checking to in-place contracts to end-to-end proofs; TCB; the two-sided spec requirement; what proofs do not cover (runtime, side channels, hardware, environment).
- **3. PDD Kit's answer: intent first, proof second** — decision cards, intent artifact, two independent reviewers/adversaries, SPOTs, spec mutation, equivalent-mutant cross-model rule, `// TRUSTED:` + trust gate, PR-as-receipt, pruning; status caveat (research prototype).
- **4. Rattle and the end-to-end frontier** — MIR/AnTT/x86-model, demos and scale claims from verified sources, explicit threat model/known holes, research-preview warning; why teams study it and don't ship it.
- **5. The industry landscape converges on hybrid verification** — Cedar dual pipeline, Verus/Kani/`verify-rust-std`, Lean/Dafny/F*, TLA+/Apalache/Quint, CompCert/seL4, fuzzing/DST/TigerBeetle, property/mutation testing; matrix summarized with exact dates/stars from the sourced research.
- **6. My build: ProofLab, from empirical baseline to formal gate** — what I built (v1 empirical Phase 0–1; v2 formal Phase 2), toolchain choices, the pricing and auth modules, the artifacts, and why each decision card mattered (shipping boundary, biconditional auth, trusted clock/parser).
- **7. What I measured** — tables/figures from actual runs: test/property/differential counts, mutation score, Verus verified functions and SPOTs, spec-mutant kill matrix (proof vs SPOT vs survivor), TLC distinct states + invariants + trace replay count, trust-gate seeded violations detected, stamp-gate observe/enforce behavior, seeded-defect recall by stage (v1 vs v2), timing and pruning results. Explicit "what still passed that shouldn't have" if any.
- **8. What is still open, honestly** — demo vs production; no independent LLM adversaries/reviewers; spec intent remains human; TCB and model-to-code trace coverage limits; Verus/TLC toolchain trust and pinning; research previews not production; CI gates need observe→enforce; unverified boundary tests remain; costs/time.
- **9. The emerging way to build trustworthy systems in the agent era** — five planes/layers analogous to reference (e.g., Intent plane, Empirical plane, Formal plane, Trust/TCB plane, Evidence/receipt + human governance plane) and **ten design principles**.
- **10. Conclusion** — mirror the reference's cadence: not one clever tool, a separation of powers; proofs are only as strong as their specs and trusted base; the goal is justified trust, not green checkmarks.
- **Sources and code** — links to repo artifacts and all external sources with dates/pinned facts; note on figures and measurements.

Figures (static SVG under `docs/figures/`): (1) verification spectrum/assurance vs cost; (2) the four failure modes and where formal verification intervenes; (3) PDD-style intent→SPOT→proof→trust-gate workflow; (4) ProofLab architecture/trust boundary; (5) measured results chart (seeded defect recall by stage or mutant kill matrix); (6) five-plane reference architecture. SVGs hand-authored/clean, offline, embedded by relative path.

### 5. Measurements and verification plan (performed during execution; recorded in RESULTS.md)

- `scripts/verify.sh` exit 0; wall-clock timed.
- `cargo+verus verify` (or equivalent pinned command) exit 0, count of verified functions/errors.
- `java -jar .tools/tla2tools.jar -config verification/tla/AuthToken.cfg verification/tla/AuthToken.tla` exit 0; record distinct states/diameter and invariants.
- Trace replay test passes; record number of traces/steps replayed.
- `cargo mutants` diff-scoped: record mutants total, killed, survived, timeout; report score.
- Spec mutation: record per-mutant outcome (Verus implementation-proof kill, SPOT kill, TLC counterexample, survived/unviable) — no survivor hidden.
- Trust gate: positive run exit 0; each seeded violation fixture fails with the expected message.
- Stamp gate: tests cover off/observe/enforce, missing stamp, none-with-reason, two-block escape; all pass.
- Checklist engine tests pass; record triggered items on the demo diff.
- Seeded defect evaluation: for each defect, record v1 and v2 detection; verify clean baseline passes all stages (no false positives).
- Pruning: before/after unit test counts; ensure suite still green.
- White paper audit: all numbers match RESULTS.md; all internal links resolve; word count in range; all source facts consistent with `verifying-agent-code-at-scale.md`; SVG files valid XML with no external refs.

## Left to the Builder

- Exact demo constants/boundaries (e.g., `$50` cutoff in cents, rounding, `MAX_SUBTOTAL_CENTS`, token TTL) — chosen to keep proofs simple and decision cards meaningful.
- Exact list of seeded defects and checklist seed items (must be realistic and traceable to public patterns/sources or demo decision cards; never labeled as real production incidents).
- Exact SVG visual design/layout and diagram grouping.
- Exact wording/title finalization and section lengths, while preserving the requested comprehensive depth and reference-article structure.
- Whether `cargo verus build` works cleanly for same-source build; if not, implement an exact-source hash/comparison check in the trust gate and document the limitation honestly.
