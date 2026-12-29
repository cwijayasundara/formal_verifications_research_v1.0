# From Vibe Verification to Mathematical Proof: Formal Verification in the Agent Era

*A white paper on what formal verification actually guarantees, how intent-first proof workflows close the specification gap, what happened when I built a reference harness (ProofLab), and the architecture that is emerging.*

**Chaminda Wijayasundara · December 2026 · updated 2026-12-22**

---

## Executive summary

Coding agents now write a large and growing share of production code. Anthropic reports that roughly **90%** of Claude Code's code is written and reviewed by Claude, and that across its CLI and apps the revert rate fell by about **two-thirds** while landing **more than 7× as many changes** between June and October 2026. The bottleneck has flipped from authoring to **establishing justified trust**.

The failure mode is not bad code. It is evidence that is green on the wrong thing. GitHub Next's PDD Kit names four interlocking failures: **plans aren't binding**, **tests check what was built** rather than what was meant, **line-by-line review doesn't scale**, and **"vibe verification"** produces vacuous or one-sided proofs for code that still fails the user. A proof that "only the right password gets a token" is satisfied by a login that denies everyone. A shipping-fee check at $49.99 and $50.01 misses the $50.00 boundary. The checkmark is not the guarantee. The specification is.

I studied the primary sources — PDD Kit, Anthropic's Claude Code verification material, Rattle, and Thoughtworks' maintainability-sensor research — then implemented the adoption roadmap in my repository as a runnable harness, **ProofLab**: a pricing/coupon/shipping core verified in place with Verus contracts, an auth token state machine model-checked in TLA+ and replayed against Rust, Python, and TypeScript, seeded DST/fuzzing and a multi-language TCB audit (Phase 3), and an agent-friendly contract prover for a pure Python/TypeScript subset (`prover/`, SMT-LIB2 → Z3). Every number below is reproducible from `reference/RESULTS.md` and `prover/RESULTS.md`.

**Empirical tests sample inputs; formal proofs quantify over all valid inputs — and both are only as strong as their specification and trusted base.**

In a seeded benchmark of 12 realistic defects, the empirical layer caught **8 of 12**, or **9 of 12** with the example tests we had pruned as redundant restored. Adding the formal layer — Verus proofs for pricing, TLA+-generated trace replay for auth — caught **12 of 12**, including four the empirical suite missed: an exclusive $50 cutoff, a top-of-range coupon boundary bug, a rejected revoke on an issued token, and a silent role escalation on refresh. The clean baseline passed every stage.

**Vibe verification is the real enemy. Intent artifacts, decision cards, SPOTs, and spec-clause mutation are not ceremony; they are the difference between a proof and a green lie.**

ProofLab shipped 7 SPOTs, 3 in-place Verus contracts, a TLA+ model checking 49 distinct states to depth 9 with zero invariant violations, 95 replayed traces over 332 steps with zero divergences, and **9 of 9 spec-clause mutants killed** (6 Verus contract flips, 3 TLA+ model mutants). On code mutation, `cargo-mutants` killed 18 of 18 viable auth mutants (one unviable) and generated zero mutants for the `verus!`-annotated pricing file — an honest tooling blind spot, not a win.

**Keep the trusted computing base small, explicit, and empirically tested.** ProofLab names exactly two `// TRUSTED:` parsing wrappers in Rust (mirrored by two each in Python and TypeScript) and one caller-supplied clock; each wrapper has a passing test; the trust gate reports `1 verified source, 2 trusted boundaries, 0 escapes`; five seeded violation fixtures (escapes in verified or verification sources, missing justification, missing test mapping, stale hash) fail the gate. The multi-language TCB audit reports **6 trusted items / 81 trusted LoC / 1,815 source LoC** (ratio 0.044628). A receipt records every requirement as **Proven**, **Tested**, **Trusted**, or **Not applicable**, and four example tests superseded by proofs were pruned (28 → 24 tests; 32 Rust tests after Phase 3, plus 21 each for Python and TypeScript).

**Phase 3 hardening (2026-12-21).** Seeded deterministic simulation testing (DST) over the auth state machine, deterministic boundary fuzzing, a multi-language TCB audit, and a configured nightly workflow extend the harness to Rust, Python, and TypeScript. Seed 42/100 steps yields identical `trace_hash=e4c23079b3050775` / `final_digest=3972e90693deaa90` in all three languages; a 200-seed × 100-step sweep records 705 injected write failures, 2,510 reloads, and 0 invariant violations; boundary fuzzing reports 0 failures (Rust 10,000 iterations, Python/TypeScript 2,000 each); Python and TypeScript each pass 21 tests including 800 Hypothesis/fast-check generated cases/runs and 95 TLA+ traces / 332 steps replayed.

**Polyglot contract prover (`prover/`, 2026-12-21).** Because Python has no in-place proof backend here and TypeScript's LemmaScript is a tech preview, I built a Stage 1 agent-friendly contract/VC prover for pure Python and TypeScript subsets: Python `ast` and TypeScript compiler API frontends emit one shared JSON IR; SMT-LIB2 conditions go to the pinned Z3 binary; callers are opaque by default with controlled `--unfold`; a declaration-level content-hash cache keys on the function, callee contracts, and unfolded bodies; results are deterministic JSON (`proved` / `counterexample` / `unknown` / `error`) and unsupported constructs are rejected with stable diagnostics, never reported proved. Reused from Rattle: the threat-model structure/terminology (Apache-2.0, attributed in `prover/THREAT_MODEL.md`) and design principles — no mutable goal state, opaque-by-default definitions, declaration-level caching, and trusted-frontend honesty. No Rattle code is vendored, installed, or executed. Measured: **43 tests**, Python and TypeScript pricing examples **3/3 proved** each with identical canonical IR, and all 3 seeded defects per language caught with concrete counterexamples (`total=5000`, `subtotal=100, percent=0`, `subtotal=2, percent=23`).

**Maintainability sensors (2026-12-22).** The empirical layer also needs internal-quality feedback. I added a runnable sensor demo (`reference/scripts/sensors.py`) modeled on Böckeler's maintainability-sensor research: lint thresholds for AI failure modes (file/function length, args, cyclomatic complexity) with self-correction guidance and reasoned visible suppressions, dependency/layer rules, a labeled synthetic coverage-vs-mutation gap fixture, context-efficient cargo-mutants report querying, and sensor state history/trend diagnostics. Measured: **9 tests**; clean Python lint/dependency baseline passes with **0 findings, 0 suppressions**; the synthetic fixture flags **1/3** files (`src/mappers.ts`, 1.0 statement / 0.75 branch coverage, 13/13 survivors); the actual cargo-mutants report reads **19 tested / 18 caught / 0 missed / 1 unviable** with `src/pricing.rs` at 0 mutants. Scope is narrow and explicit: Python lint/deps only, synthetic gap fixture, no LLM inferential review, and no durable multi-run real sensor history yet.

**Formal verification is selective infrastructure, not a repo-wide rewrite.** It belongs on Tier 2–3 surfaces: auth and permissions, pricing and billing, parsers, and state machines. Rattle's research preview shows AI-assisted proof can reach real systems performance — verified zlib, a ray tracer, and an x86/Linux model — while showing why production adoption is still premature and why every proof needs a threat model. The practical architecture is a separation of powers: humans own intent, empirical tests and maintainability sensors ground reality, formal methods remove input-space blind spots, a small explicit TCB names what remains unproved, and an evidence gate makes the result reviewable.

---

## 1. The specification crisis: why green checks are not enough

Agents changed the economics of writing software, not of trusting it. A team can generate changes faster than any human can read them, so the bottleneck moves from authoring to **establishing justified trust**. The existing assurance stack — unit tests, coverage reports, code review — assumed humans wrote the code and could explain their assumptions. Agents share their assumptions with the tests they write, and satisfy a weak checker faster than they satisfy a user.

GitHub Next's PDD Kit documents four failure modes:

1. **Plans aren't binding.** A design doc states intent, but natural language imposes no hard constraint on generated code. Subtle edge cases drift between the plan and implementation.
2. **Tests check what was built.** When an agent writes implementation and tests, coverage can look excellent while both share the same blind spot. The tests confirm the code's assumptions instead of the requirements.
3. **Line-by-line review doesn't scale.** Human attention is fixed and agent throughput is not. Reviewers skim and approve.
4. **Vibe verification.** Asked to "formally verify" its work, an agent emits weak invariants: `ensures true`, or a one-sided condition such as "only the right password gets a token" — trivially satisfied by rejecting every password. The checkmark turns green and creates false confidence worse than no check at all, because it looks like mathematics.

PDD Kit's case studies make this concrete. In the Pet Store async-login example, the requirement was *"You only get a token with the right password; only admin accounts get admin tokens."* Proving the first half alone is satisfied by a login that always denies; the tool surfaced the missing side as a decision card — must the right password *always* succeed? Writing down that biconditional changed the specification. In the shipping-fee walkthrough, tests passed at $49.99 and $50.01 and missed $50.00; a later adversarial check found a $10 coupon that checkout ignored.

The lesson is not "tests are bad." Tests are how software meets reality: UIs, databases, clocks, networks, and third-party libraries cannot be proved from first principles in a reasonable budget. The lesson is that **tests and proofs answer different questions**. Tests ask, "Did it work on the cases I tried?" Formal verification asks, "Does every input allowed by the specification produce an output that satisfies it?" Neither subsumes the other, and neither can be answered without knowing the specification.

[FIGURE 1 — `docs/figures/fig-01-spectrum.svg`: The verification spectrum]

---

## 2. What formal verification actually guarantees

Formal verification is not one technique. It is a spectrum of assurance methods that trade proof-engineering cost for strength of guarantee. The practical question is not "formal or empirical?" but "which layer answers the risk I actually carry?"

At the empirical end, linters catch structural and pattern mistakes; unit tests pin known cases; end-to-end tests drive real user flows; property-based tests generate many inputs against invariants; differential tests compare a new implementation to a legacy oracle; fuzzing and deterministic simulation explore deep state and fault schedules; mutation testing grades tests by injecting bugs; and maintainability sensors observe internal quality (lint thresholds tuned to AI failure modes with self-correction guidance, dependency/layer rules, coverage-vs-mutation gaps, and scheduled security/data-handling/modularity reviews). These methods are cheap for agents to generate, cheap to re-run, and grounded in the real runtime. Keep the loop itself honest: tune evaluation recall only until the next gain would overfit; split tuning examples from a fixed held-out test set and keep a size-matched clean control; a check that pulls in a reviewer must say why; and treat flaky, slow, or pre-commit-heavy tests as feedback failures rather than retry targets.

At the formal end, model checking (TLA+, Quint, Apalache) exhaustively explores a finite protocol or state-machine model and returns concrete counterexample traces. Bounded model checking (Kani and similar tools) checks bit-precise properties up to a loop or input bound. Deductive verification (Verus, LemmaScript, Pulse, Dafny, F*) proves contracts for **all** inputs in the stated domain. End-to-end stacks (CompCert, seL4, Rattle/AnTT) push proofs from source or IR down to machine code or a kernel model.

Every technique has a boundary. A deductive proof guarantees exactly what its `requires` and `ensures` clauses say. A model check guarantees an invariant only inside the modeled state space; it says nothing about code unless you check conformance. A proof tool trusts its kernel, solver, compiler, runtime, and external items. Rattle's documentation is unusually honest: source-to-MIR lowering is trusted, stack overflow is modeled as allowed so immediate overflow satisfies contracts vacuously, side channels and liveness are unproved, FFI axioms can void all guarantees, and the x86/Linux model is tested against real silicon rather than proved equal to it.

Serious teams therefore do not choose between formal and empirical verification. AWS Cedar is the gold standard: a Lean 4 formal specification and proof of core authorization properties (`cedar-lean`), paired with millions of differential randomized tests (`cedar-drt`) comparing it to the production Rust implementation. The formal model eliminates unknown input cases inside the model; differential testing attacks the model-to-code gap. PDD Kit makes the same move at the workflow level: prove what can be proved, name every external assumption with `// TRUSTED:` plus an empirical test, and label every claim **Proven**, **Tested**, **Trusted**, or **Not applicable**.

**Empirical verification grounds your system in reality. Formal verification eliminates blind spots inside the model.** Formal verification does not make the specification problem disappear. It makes it unavoidable. That is the point.

[FIGURE 2 — `docs/figures/fig-02-failure-modes.svg`: Four failure modes, one root problem]

---

## 3. Empirical verification beyond tests: maintainability sensors

Tests answer whether behavior matches expectations on sampled cases; they do not tell you whether the codebase remains easy and low-risk to change. Birgitta Böckeler's *Maintainability sensors for coding agents* (Thoughtworks, May 2026) frames an agent harness as **guides and sensors**: guides tell the agent what to do, while sensors run alongside the agent, in CI, on a slower cadence, or in production, and give it evidence to self-correct before a human review.

Sensors are **computational** (deterministic tools: type checker, lint, SAST, dependency rules, tests + coverage, incremental mutation, pre-commit secret scan) or **inferential** (LLM reviews against checklists: security, data handling, dependency freshness, modularity). They run at four cadences: in-session, after integration/CI, repeatedly/scheduled for drift, and production. The empirical loop is not just "run more tools"; the tools must be designed so agents can act on them:

- **Tune lint to AI failure modes.** Maximum function arguments, file length, function length, and cyclomatic complexity were not in ESLint's default preset and had to be configured. Agents make custom rules cheap to author, but activating many rules at once surfaces a mix of noise and real issues and can cause feedback overload and over-engineered refactors. Static analysis also cannot judge semantic quality and can create a false sense of security.
- **Put self-correction guidance in sensor output.** A custom formatter turned warnings into instructions — for example, `no-explicit-any` told the agent to make a judgment call and, if it keeps the type, suppress with a visible reason. Thresholds could be raised as a reviewable exception rather than forcing binary suppress-or-comply. Exceptions become a review entry point; missing guidance showed up as the agent raising the complexity threshold whenever it was inconvenient.
- **Enforce architecture with dependency rules.** `dependency-cruiser` rules expressed a layered module structure in deterministic terms and recapped the whole layering concept in each error message; a rule required every new file to live in the predefined structure. This beats describing structure in markdown, with the limit that it only expresses what imports/filenames/folders capture.
- **Treat coupling metrics carefully.** Fan-in/fan-out visualisations were tedious; an LLM report grounded in a coupling CLI was more digestible but misread deliberate high-coupling patterns (a dependency-injection factory, a shared schema, an index contract) as god modules. Coupling data is most useful for risk triage and reviewer token prioritization; an inferential **modularity review** with strong prompts was far more fruitful, finding duplicate routes, semantic duplication, repeated request parameters, and misplaced auth code. Running important inferential reviews multiple times surfaced additional findings; scoping them to changed files remains open.
- **Measure test effectiveness, not just coverage.** When agents write tests, coverage is not enough: tests may encode faulty behavior, and high coverage can coexist with weak assertions. Böckeler's `mappers.ts` had 100% statement and 75% branch coverage but no unit tests, and Stryker reported 13 surviving mutants because a large acceptance test merely executed the functions. Mutation testing exposed the gap; a query script over Stryker's large JSON report kept results context-efficient and supported changed-file/hotspot views. Mutation is compute-heavy, so incremental/manual runs are common.
- **Log sensor history and prune.** Recording sensor state per check answers whether sensors fail less over time (guides/models improving), which never fail (candidates to prune), and which fail frequently (guides need strengthening). "Always green" is as suspicious as "always red." Harness integration is reliability-limited: an instruction in a skill/`AGENTS.md` is easiest but was often ignored; hooks, git hooks, and a custom Pi extension can enforce checks but need monitoring. Sensors also conflict (line-length vs. function-length pushing complexity into component props), need a standard JSON schema so new sensors do not require bespoke parsers, and should be sandboxable and fast.

**What ProofLab demonstrates.** The repo's 2026-12-22 addendum implements this loop on the Python `prooflab` modules: deterministic lint thresholds with guidance and reasoned suppressions, a dependency/layer rule, a synthetic coverage-mutation gap fixture, cargo-mutants report querying, and sensor history/trend mechanics. The measurements are deliberately honest: 9 tests; clean baseline 0 findings/0 suppressions; synthetic gap fixture flags 1/3; actual cargo-mutants report 19 tested/18 caught/0 missed/1 unviable with `src/pricing.rs` at 0 mutants. No LLM inferential modularity review or durable multi-run real sensor history is claimed. Sensors do not replace tests or proofs; they extend the empirical plane to internal quality and are themselves subject to feedback, evaluation, and pruning.

---

## 4. PDD Kit's answer: intent first, proof second

PDD Kit is to formal methods what Spec Kit is to spec-driven development. It shifts the human's job from reading generated code line by line to **validating intent in plain language**, then uses proofs to bind code to that intent. It is explicitly a research prototype (MIT-licensed, created December 9, 2026; Alex Lavaee, Matthai Philipose, Maggie Appleton, and Krzysztof Cieślak), so read it as a workflow blueprint, not a production promise.

**Decision cards and the intent artifact.** Before code or proofs, the agent reads the repository and produces plain-language decision cards exposing ambiguities. The Pet Store examples are canonical: is the $50 cutoff inclusive at exactly $50.00? Is "the right password gets a token" one-sided or biconditional? The output is an **intent artifact** — approved decisions, a flow diagram, and a **spec landscape** separating what will be proved from what remains trusted or out of scope. The human signs off before proof work starts. Skipping this step is what produces vibe verification: a proof is only as good as the sentence it formalizes.

**SPOTs and spec mutation.** PDD Kit draws on Microsoft Research's April 2026 work on **SPOTs — Small Proof-Oriented Tests**: small concrete cases proved directly from the spec alone. A SPOT asks whether the specification is strong enough for a client to prove a concrete observable claim. If the spec says "only right passwords succeed" but not "right passwords do succeed," the positive SPOT cannot be proved and the gap becomes visible. Spec mutation injects a bug into a clause of the specification (for example, flipping `<` to `<=`) in a scratch copy and checks whether the proof still goes through. A surviving mutant means the clause was not constraining behavior; an unviable mutant is excluded from scoring. Any survivor claimed to be "equivalent" must be confirmed by a **reviewer from a different AI model family** than the one that wrote the spec. Independence is the point.

**Two reviewers, two adversaries, and the trust gate.** In `pdd-plan`, two independent reviewer agents audit the draft spec and examples and both must approve in the same round. In `pdd-prove`, two adversary agents try to construct inputs where the proof passes but the intent fails. Code or proof bugs loop back for repair; a **spec bug goes back to the human for approval** and is never silently fixed by weakening an `ensures` clause or adding an `assume`/`admit`. Every external dependency a proof must trust — a password hash, database lookup, token signer — carries a `// TRUSTED:` comment explaining why, directly above it. A CI trust gate enforces a one-to-one match between proof assumptions and justifications, zero hidden proof escapes, and that the release build compiles the exact code the verifier checked. The PR becomes a **receipt**: each requirement is Proven, Tested, Trusted, or Not applicable, alongside the spec mutation score, escape count, and new trusted assumptions. Once a behavior is proved for all inputs, redundant example-based unit tests can be pruned.

**What works, and what remains hard.** The backends mirror the state of the art: Rust via Verus; TypeScript via LemmaScript (a tech preview lowering `//@` contracts to Lean 4); C and C# via Pulse; protocols via TLA+/Apalache; Lean natively; and **no direct backend for Python or Go**, where the unit stays an explicit trusted boundary under empirical tests. In the Pet Store demo the proofs hold only as strongly as six trusted wrappers, and the spec still has to come from a human.

[FIGURE 3 — `docs/figures/fig-03-intent-proof-tcb.svg`: Intent-first proving and the trust gate]

---

## 4b. The planning plane: making plans binding

A short pointer to the white paper's new section (curated draft; details there): PDD Kit now runs inside Chopin as a planning partner, and Chopin names the planning gaps — no interactivity, single-player, decisions with no owner, text-only plans. The plugin now has a planning plane of the same shape as its verification side: `PLAN.json` with worked examples per option, decision cards a person settles with a reason and an append-only history, three states (`draft` → `ready` → `approved`), generated `PLAN.html`, and a plan gate in the verdict. Worked examples become SPOTs and refuted twins. ProofLab's rounding decision shows the point: green proof, ambiguous intent, a person's decision, corrected wording, and Verus rejecting the other reading (`refuted: 1/1`).

## 5. Rattle and the end-to-end frontier

Anthropic's **Rattle** (Apache-2.0, created December 17, 2026) is a research preview that explicitly states it is **not maintained, not accepting contributions, and not security audited**. It contains known holes and must not be used for production deployment or verifying untrusted code.

It consists of `rattle/` (a Rust-like dependently typed systems language, compiler, and standard library with contracts in AnTT, a Polonius-style borrow checker, verification of `unsafe` blocks, and a self-hosted optimizing backend aiming for 10× faster debug builds and under 100 ms incremental edit-to-binary); `antt/` (a dependent type theory and proof assistant built on predicative **Cartesian cubical type theory**, with predictable implicit/instance solving, bidirectional checking and synthesis with **no mutable goal state**, opaque-by-default definitions with controlled unfolding for parallel cached checking, and a fast plus Aeneas-verified slow kernel); and `x86-model/` (a formal operational semantics of x86-64 TSO and Linux processes in Lean and AnTT, validated by heavy Claude-driven red-teaming and hardware fuzzing — **tested, not proved**, against real silicon).

The demos are ambitious, and the repo presents several as preliminary: a verified `exprc` compiler with a one-line end-to-end theorem that running the emitted x86 bytes prints what the source interpreter returns; a verified zlib with three implementations (including AVX-512 assembly) checked against a roughly 500-line RFC 1950/1951 spec and decompressing around 1.5× faster than libdeflate in preliminary benchmarks; a verified ray tracer from the rendering equation through floating point, SIMD, BVH, and threads; almost all of Lean's Mathlib (230,000+ theorems) checked in about six minutes cold on 16 cores in a preliminary run; and an executable x86-model booting Linux from reset to shell on four processors and running CPython, OpenJDK, nginx, and even Lean checking a proof about the model on itself.

Rattle's most valuable contribution may be its **threat model culture**. The source-to-MIR lowering is trusted and has had silent miscompilation bugs; stack overflow is modeled as allowed, so a program that overflows immediately satisfies contracts vacuously and still has to be run; timing, memory usage, side channels, and liveness are unproved; a C import's declared contract is an axiom and one false axiom voids everything including memory safety; the final executable links unverified AnTT and musl; stale caches and inferred axioms have produced soundness holes; `--unproved` builds make no guarantees; and the environment assumes no debugger, no `/proc/self/mem` tampering, standard file descriptors, working hardware, and x86-64 Linux.

The takeaway is not "deploy Rattle." It is that end-to-end verified toolchains are becoming technically plausible for AI-assisted work, and that the same discipline belongs in every smaller formal effort: **state what the proof covers, name the assumptions, and run the system.** Rattle belongs on the Phase 3 R&D watchlist; its threat-model rigor belongs in Phase 2 today.

---

## 6. The industry landscape converges on hybrid verification

I surveyed the broader ecosystem in `docs/verifying-agent-code-at-scale.md`; GitHub metrics were verified via the GitHub API on December 20, 2026. The tools are numerous, but successful patterns are consistent:

1. **Model or spec plus differential testing.** AWS Cedar is the template: a clean Lean specification plus continuous randomized differential tests tying it to production code. It works even when an end-to-end verified toolchain is out of reach.
2. **Generation is separated from verification.** Rules live on the base branch, CI fetches them read-only, and checkers run with different tools, contexts, or model families. An author that can edit its own grader is not being verified.
3. **Mutation testing is becoming an anti-vibe-verification gate.** Injecting bugs into specs and tests is the most direct way to catch tautological assertions and vacuous contracts.
4. **For distributed state, deterministic simulation and chaos loops deliver outsized returns.** TigerBeetle's VOPR abstracts clock, network, disk, and RNG so failures replay from a single seed; FoundationDB and Anthropic's Claude Docs chaos loop share the philosophy. When full proofs are uneconomical, deterministic fault injection explores far more schedules than manual tests.
5. **Sensors supplement guides and must themselves be evaluated.** Maintainability sensors with self-correction guidance, dependency rules, coverage+mutation checks, and state-history telemetry catch internal-quality drift that functional tests and proofs miss; they create false confidence or feedback overload if turned on without guidance and pruning.

The synthesis is a risk-tiered portfolio: **Tier 0–1** gets empirical checks, maintainability sensors with self-correction guidance, and diff-triggered review; **Tier 2** (auth, billing, migrations, parsers) gets property + differential + mutation + coverage-mutation gap checks plus selective in-place proofs and SPOTs; **Tier 3** (consensus, ledgers, crypto, compilers, kernels) gets TLA+/Quint models with trace replay, DST/fuzzing, and formal threat models. The full tiering is in `docs/verifying-agent-code-at-scale.md`.

---

## 7. My build: ProofLab, from empirical baseline to formal gate

I wanted this paper's claims to rest on something I built and measured, not only primary-source reading. The repo already held the research synthesis, the phased plan, and the interactive guide, so I treated `docs/implementation-plan.md` as the specification and implemented Phases 0–3 as a small Rust crate plus scripts under `reference/`: **ProofLab**, with Python and TypeScript parity harnesses for the Phase 3 hardening layer, a polyglot contract prover under `prover/` for the Python/TypeScript pure subset, and a deterministic maintainability-sensor demo.

The demo has two deliberately different modules, matching the plan's Tier 2/3 recommendation:

- **Pricing** (`reference/src/pricing.rs`) — **Tier 2**: floor-rounded `apply_coupon`, `shipping_fee` free at or above $50.00, and `order_total` applying the coupon before the shipping cutoff on a bounded input domain.
- **Auth** (`reference/src/auth.rs`) — **Tier 3 state machine**: issue, activate, refresh, revoke, and expire; usable iff active and `now < expires_at`; terminal revoked/expired states; immutable role/id/issued_at.

A small `pricing_legacy` oracle exists solely for differential testing. It checks the shipping cutoff against the pre-discount subtotal — the one intended migration change, encoded in an allowlist predicate. `boundary.rs` contains the two external text parsers (`decode_rule`, `parse_coupon_percent`) marked `// TRUSTED:` with empirical tests. The caller owns `now`; that trust decision is documented in the auth intent artifact.

**v1: empirical and hygiene layer (Phases 0–1).** A root `REVIEW.md` with severity tags, non-negotiable rules, and 12 diff-triggered reliability items; a repo-local verify skill and `AGENTS.md`; a fast `verify.sh` loop; a commit stamp gate supporting `off`/`observe`/`enforce`, `Verified-By:` trailers, a reason for `none`, and a session escape hatch after two consecutive blocks (7 test cases). Property tests with `proptest` cover round-trip, invariants, idempotency, equivalence, and coupon extremes; a deterministic 5,000-sample differential harness compares against the legacy oracle with an allowlist; a diff-checklist engine selects triggered items; and a seeded-defect evaluation harness captures the baseline.

**v2: intent artifacts, proofs, models, and trust gates (Phase 2).** Before touching the proof, I wrote intent artifacts with decision cards and a spec landscape. Pricing decisions pinned the inclusive $50 cutoff after the coupon, floor rounding with 0%/100% extremes, the single intended legacy migration change, and the bounded input domain. Auth decisions pinned positive non-overflowing TTL, biconditional usability, terminal non-resurrectable revoked/expired states, and refresh changing only `expires_at`.

Then the formal layer:

1. **Verus in-place contracts** on `apply_coupon`, `shipping_fee`, and `order_total`, including the floor formula and exact composition, with a nonlinear-arithmetic hint for the bounded multiplication.
2. **Seven SPOTs** in `verification/spots/pricing_spots.rs`: 4999 costs 500, 5000 is free, $50 with 10% coupon yields 5000, $50 with 0% is free, a 100% coupon is zero, 101 at 10% floors to 90, and 0% is identity.
3. **A TLA+ model of the auth token** with named actions, finite bounds (time/expiry ≤ 4, TTL 1–2), a `terminal_seen` history variable to catch resurrection, and invariants `TypeOK`, `TerminalNeverUsable`, `IssuedNeverUsable`, `NoResurrection`, and `RoleNeverChanges`. TLC runs breadth-first and dumps the action-labeled state graph.
4. **Trace replay:** an extractor parses the TLC DOT graph, enumerates every action path up to depth 4 deterministically into a generated Rust module, and `tests/trace_replay.rs` replays each trace against `auth::Token`, checking state, expiry, role, and terminal history at each step.
5. **Spec-clause mutation:** a scratch-copy harness applies six contract flips to the Verus pricing file and three model mutations to TLA+, classifies each as killed by proof, killed by TLC, or survived, and never hides a survivor.
6. **Trust gate and receipt:** `trust-gate.mjs` scans verified sources for `assume(`, `admit(`, `sorry`, `axiom`, `external_body`, and `unsafe`; requires each `// TRUSTED:` comment to have a justification and a `// TRUSTED-TEST:` mapping to an existing test; and checks a SHA-256 manifest recorded after Verus succeeds. The PR receipt records seven requirements, the spec mutation score, escape count, and new trusted assumptions, enforced by `check-receipt.mjs` and CI.

**v3: continuous hardening and polyglot parity (Phase 3).** I added a seeded deterministic simulation testing (DST) simulator over the auth token state machine — injectable logical clock, SplitMix64 RNG, in-memory disk with injected write failures and crash/reload, per-step usability and terminal-state invariants — plus a deterministic seeded boundary fuzzer for the `TRUSTED` parsers, a multi-language TCB audit (`tcb-audit.mjs` → `verification/tcb-report.json`), and a nightly workflow with enlarged budgets. Python and TypeScript harnesses mirror pricing, auth, boundary parsing, property/differential tests, and TLA+ trace replay against the same model and traces. Same seed → identical DST hashes in all three languages (seed 42/100: `trace_hash=e4c23079b3050775`, `final_digest=3972e90693deaa90`); 200-seed sweep: 705 write failures, 2,510 reloads, 0 violations; fuzz: 0 failures; Python and TypeScript each 21 tests with 800 Hypothesis/fast-check generated cases/runs and 95 traces / 332 steps replayed; TCB audit: 6 trusted items, 81 trusted LoC / 1,815 source LoC (ratio 0.044628). It is a demo over an in-repo token service and parsers, not production hardening; there is no hosted 24/7 fuzzing, `cargo-fuzz`/libFuzzer, or Rattle/AnTT experiment, and the nightly workflow is configured but was not run on a schedule locally.

**v4: a Stage 1 agent-friendly contract prover for Python/TypeScript (`prover/`, 2026-12-21).** Since neither language has a usable in-place proof backend here, `prover/` verifies pure functions over `Int`/`Bool` in a defined subset: `requires`/`ensures` contracts, local immutable bindings, conditionals, module-local calls, and positive-literal floor division. Frontends (Python `ast`, TypeScript compiler API) emit one canonical JSON IR; the encoder ground-instantiates callee contracts (opaque by default) or bodies (`--unfold`); Z3 returns `unsat`/`sat`/`unknown`; `sat` yields a parameter counterexample; unsupported constructs yield diagnostics and are never reported proved. Borrowed from Rattle/AnTT design (attributed; no Rattle code used): no mutable goal state, opaque-by-default with controlled unfolding, declaration-level content-hash caching, and a threat model that states what is trusted (Z3 as unverified oracle, both frontends, IR/SMT encoding, cache, specs) and not claimed (time, memory, side channels, strings/floats/collections/JS `number`, proof certificates). Measured: 43 tests pass; Python and TypeScript pricing **3/3 proved** each with identical canonical IR; 3 seeded defects per language caught with concrete counterexamples; cache run 1 miss → run 2 hit; opaque caller fails while `--unfold` caller proves on a contract-only fixture; a weakened contract can still prove a wrong body (spec quality stays human-owned). TypeScript verified code uses `bigint`; literals above `2^53−1` are rejected.

**v5: maintainability sensors (2026-12-22).** `reference/scripts/sensors.py` adds a deterministic, stdlib-only sensor loop: lint thresholds (file/function length, args, cyclomatic complexity) with self-correction guidance and reasoned visible suppressions; dependency/layer rules; a labeled synthetic coverage-vs-mutation gap report; a context-efficient cargo-mutants report query; and sensor state history/trend diagnostics. Measured: 9 tests pass; clean Python lint/dependency baseline passes with 0 findings and 0 suppressions; the synthetic fixture flags 1/3 files (`src/mappers.ts`: 1.0 statement, 0.75 branch coverage, 13/13 survivors); the actual cargo-mutants report reads 19 tested / 18 caught / 0 missed / 1 unviable with `src/pricing.rs` at 0 mutants. Scope is narrow: Python lint/deps only, synthetic gap fixture, no LLM inferential modularity review, and no durable multi-run real sensor history yet.

No independent LLM reviewer or adversary agents were run: this environment has no subagent tool, and I will not claim multi-agent review that did not happen. SPOTs, spec mutation, and the trust gate are the automated stand-ins; the two-reviewer/two-adversary loop remains a documented gap.

[FIGURE 4 — `docs/figures/fig-04-prooflab-architecture.svg`: ProofLab architecture and trust boundary]

---

## 8. What I measured

All figures come from `reference/RESULTS.md` (core runs on December 20, 2026; Phase 3 added 2026-12-21; maintainability sensors added 2026-12-22) and `prover/RESULTS.md` (2026-12-21): Rust 1.99.1, Verus `0.2026.12.13.c2ee748`, `vstd = 0.0.0-2026-12-13-1030`, TLA+ tools 1.8.0 on OpenJDK 21, Node 26.13.0, Python 3.15.2, `cargo-mutants` 27.1.0, `proptest` 1.12.0, `hypothesis` 6.177.1, `fast-check` 5.0.1, TypeScript 5.9.3 for the prover frontend (7.1.2 for the parity harness), and Z3 4.16.0.

The benchmark applies 12 single-edit defects (6 pricing, 6 auth) to a scratch copy. They are synthetic and tied to the decision cards, not historical incidents. The **v1 empirical stage** runs the durable property, differential, auth, and trusted-boundary tests; the **formal stage** runs `cargo verus verify` for pricing and `cargo test --test trace_replay` for auth; the clean baseline is unmutated.

**Detection by defect:** pricing — P1 cutoff-exclusive (v1 missed, Verus caught), P2 factor-101, P3 round-up, P5 ignores-fee, P6 100%-coupon (v1 + Verus), P4 cap-boundary (v1 missed, Verus caught). Auth — A2 revoked-usable, A3 expired-usable, A4 expiry-boundary, A5 refresh-from-issued (v1 caught); A1 revoke-issued and A6 role-escalation (v1 missed, trace replay caught).

**v1 empirical: 8/12 (9/12 with the pruned examples restored). Formal layer directly: 8/12 (all six pricing defects plus A1 and A6). v2: 12/12. Clean baseline: all stages pass.**

The four v1 misses are what formal methods are for. An exclusive $50 cutoff and a top-of-range cap branch are boundary cases sampled tests are unlikely to hit; Verus rejects both for all valid inputs. Revoke-from-issued and role-escalation-on-refresh were unexercised branches that TLA+ and trace replay visited. Conversely, A2–A5 (all in `is_usable`) were caught empirically; trace replay checks transitions, not that predicate, so the layers complement each other.

| Measurement | Result |
| --- | --- |
| Verus verification | `14 verified, 0 errors` for prooflab (+`2408 verified, 0 errors` for `vstd`); 3 pricing contracts and 7 SPOTs; **0 proof escapes** |
| Spec mutation | **9/9 killed, 0 survived, 0 unviable** — 6 Verus contract mutants by proof, 3 TLA+ model mutants by TLC |
| TLC model check | **90 states generated, 49 distinct, 0 left on queue**, depth **9**, no invariant violation; optimistic fingerprint-collision estimate `1.1E-16` |
| Trace replay | **95 traces, 332 steps, 0 divergences** |
| Trust gate | `1 verified source, 2 trusted boundaries, 0 escapes`; **6/6** tests pass including five seeded failure fixtures and one comment-ignore check |
| Property tests | 6 randomized `proptest` properties × 256 cases = **1,536 generated cases**, plus one fixed rejection test |
| Differential tests | `seed=0xc0ffee samples=5000 matches=4943 allowlisted=57 mismatches=0` |
| Code mutation | `cargo-mutants`: **19 mutants tested, 18 caught, 1 unviable, 0 missed, 0 timeout** (~26s); **0 mutants for `src/pricing.rs`** because the `verus!` macro hides items from the syn-based mutator |
| Stamp gate · checklist · receipt | **7/7** stamp tests · 12 checklist items (9 triggered on demo paths) · **7 valid receipt requirements** |
| Pruning | **28 → 24 tests** after deleting four example tests strictly superseded by the proof; 32 Rust tests after Phase 3 additions; full suite green |
| Maintainability sensors (2026-12-22) | **9 tests**; Python lint/dependency baseline pass (0 findings, 0 suppressions); synthetic coverage-mutation fixture flags **1/3** (`src/mappers.ts`, 1.0 statement coverage with 13/13 survivors); actual cargo-mutants report `19 tested / 18 caught / 0 missed / 1 unviable`, `src/pricing.rs` 0 mutants |
| Phase 3 DST | Seed 42/100: `trace_hash=e4c23079b3050775 final_digest=3972e90693deaa90` identical in Rust/Python/TypeScript; 200×100 sweep: 705 write failures, 2,510 reloads, 0 violations in all three |
| Phase 3 fuzzing | Rust seed 1 / 10,000 iterations → 0 failures; Python and TypeScript 2,000 iterations each → 0 failures |
| Phase 3 polyglot harnesses | Python and TypeScript each **21 tests pass** (Hypothesis/fast-check 4 properties × 200 = 800 generated cases/runs; 95 traces / 332 steps replayed; 0 divergences) |
| Phase 3 TCB audit | **6 trusted items** (2/language), 81 trusted LoC / 1,815 source LoC, ratio 0.044628; 6/6 audit tests pass |
| Contract prover (`prover/`) | **43 tests pass**; Python and TypeScript pricing **3/3 proved** each with identical canonical IR; 3 seeded defects per language caught with counterexamples; cache miss → hit; opaque vs `--unfold` behavior verified; weakened-contract spec-gap witness recorded |

Two honest details matter. `cargo-mutants` generated no mutants for `pricing.rs` — a tooling limitation, not evidence that the pricing tests are strong: the `verus!` macro body is outside what it parses, so pricing mutation comes from the spec-mutation harness and seeded-defect evaluation. And the Verus count of 14 includes three pricing functions, seven SPOTs, and supporting definitions; the claim that matters is zero errors plus the contracts and SPOTs. The spec-mutation matrix shows those contracts constrain behavior: flipping the cutoff to strict `>`, changing the factor to `101 - percent`, weakening the postcondition to `<=`, dropping preconditions, claiming shipping is always zero, or swapping fee branches all fail verification; allowing refresh from revoked, expiring into active, or escalating role on refresh all produce TLC counterexamples.

The layered evaluation is the most useful result for a team deciding where to spend effort. Formal verification did not replace the property, differential, and auth tests; it closed specific gaps they left open and made the spec itself testable. The empirical layer caught four defects the formal model did not directly cover; the formal layer caught four the empirical suite missed.

[FIGURE 5 — `docs/figures/fig-05-measured-results.svg`: What the build measured]

---

## 9. What is still open, honestly

- **Demo scope and synthetic evidence.** The crate is not a production service; the 12 seeded defects and checklist items are synthetic or derived from public boundary patterns and decision cards, not historical incidents. The 8/12 → 12/12 result (9/12 → 12/12 with the pruned examples restored) validates the method on this benchmark, not a prediction about a real codebase.
- **Maintainability sensors are a narrow demo.** The lint/dependency checks cover Python `reference/python/prooflab/*.py` only; the coverage-mutation gap fixture is synthetic; no LLM inferential modularity/coupling review was executed; and no durable multi-run real sensor history exists yet (the mechanics are tested with temporary/fixture history). Sensor suppressions and threshold changes are visible review entry points, not silent passes.
- **No independent LLM reviewers or adversaries.** No subagent tool was available, so the PDD Kit two-reviewer/two-adversary loops and cross-model equivalent-mutant rule were not executed. SPOTs and spec mutation are automated stand-ins; no equivalent-mutant claims were made because there were zero survivors.
- **The trusted boundary is empirical.** `decode_rule`, `parse_coupon_percent`, and the caller-supplied clock have tests, not proofs. The clock is an explicit parameter rather than hidden global state, which makes the boundary visible but does not verify it.
- **The TLA+ model is finite, and replay is bounded.** TLC checks a model with time/expiry ≤ 4, TTL 1–2, one initial state, and fixed role history; trace replay checks paths to depth 4. The `is_usable` defects (A2–A5) were caught by tests, not replay, because the harness checks transitions and resulting state/expiry/role, not the helper.
- **Verus, Z3, Rust, and `vstd` are trusted.** The SHA-256 manifest guards against post-verification edits and the trust gate scans for escapes, but neither proves the toolchain sound.
- **`cargo-mutants` has a macro blind spot.** It sees `src/auth.rs`, not the `verus!` pricing body. Spec mutation and seeded defects fill that gap here; a larger Verus codebase needs a macro-aware mutation strategy.
- **Observe mode only.** The stamp gate tests all three modes, but CI configures `observe`, as the implementation plan requires before enforcement; false-positive rates need real team data.
- **Phase 3 is a demo, not production hardening.** ProofLab includes seeded DST and boundary fuzzing over an in-repo token service and parsers, a multi-language TCB audit report (one snapshot; trend needs future audits), and a configured nightly workflow; it is not a production distributed service, has no hosted 24/7 OSS-Fuzz or cargo-fuzz/libFuzzer, and no Rattle/AnTT experiments were run. The nightly workflow was not executed on a schedule from the local environment. Python/TypeScript parity harnesses still have no in-place proof backend here (empirical + TLA+ trace replay only), and Rattle/AnTT, `verify-rust-std`, and Lean 4/Aeneas/LemmaScript remain on the R&D watchlist (`docs/phase3-rd-watchlist.md`).
- **Contract prover is a Stage 1 pure-subset prototype.** `prover/` verifies only pure `Int`/`Bool` functions with module-local calls and positive literal divisors; strings, floats/JS `number`, collections, loops, recursion, imports, and effects are rejected. Z3 is a trusted oracle (no checked proof certificates), both frontends and the IR/SMT encoder and cache are trusted, TypeScript verified code uses `bigint` and literals above `2^53−1` are rejected, and a weakened contract can still prove a wrong body (demonstrated in the tests). The Rattle-style kernel/frontend ideal and proof certificates remain future work; Rattle's threat-model structure is adapted with attribution and no Rattle code is used.
- **Intent still belongs to humans.** ProofLab's decision cards were authored by me. The largest residual risk is a specification that is precise, two-sided, proved, and still wrong about what the user wanted; PDD Kit keeps that step visible rather than automating it away.

---

## 10. The emerging way to build trustworthy systems in the agent era

Putting the sources and ProofLab results side by side, a consistent architecture emerges: a separation of powers where each layer has one job and a clear trust boundary, so no single check or author is the root of trust.

- **Intent plane.** Humans approve plain-language intent and decision cards before proof work; the spec landscape says what will be proved, trusted, or left out of scope. Meaning is not delegated to the model.
- **Empirical plane.** Fast verify skills, E2E flows, property/differential tests, mutation, fuzzing, deterministic simulation, and maintainability sensors (lint thresholds with self-correction guidance, dependency rules, coverage-mutation gap, scheduled modularity/security reviews) ground the system in its runtime and its structure. Base-branch `REVIEW.md` rules, diff-triggered checklists, and visible suppressions/threshold exceptions keep review focused without letting authors edit their own judges.
- **Formal plane.** Selective in-place contracts (Verus, LemmaScript, Pulse, Dafny), design models (TLA+, Quint, Apalache), SPOTs, and spec-clause mutation prove whole input spaces where the blast radius justifies it. Proof bugs loop back; spec bugs go to the human.
- **Trust-boundary plane.** Every unproved dependency is named with `// TRUSTED:` and an empirical test; escapes fail CI; a trust gate and verified-source hash ensure the shipped code is the checked code. The TCB is measured and shrunk over time.
- **Evidence and governance plane.** PRs carry receipts (Proven/Tested/Trusted/Not applicable), mutation scores, escape counts, and new assumptions. Commit gates roll out `observe → enforce` with bounded retries and an escape hatch; flaky tests are fixed or deleted, redundant tests pruned, and humans review evidence and intent rather than proof lines.

### Ten design principles

1. **Specify intent before proving code.** An approved intent artifact is cheaper than a beautifully proved wrong specification.
2. **Make specs two-sided.** Write SPOTs for positive and negative concrete cases; a contract that only rejects bad inputs is not a specification.
3. **Mutate the spec and tests.** Never hide a surviving mutant or call it equivalent without an independent reviewer from a different model family.
4. **Name and test the trusted base.** Every `// TRUSTED:` wrapper gets a justification and empirical test; treat proof escapes as security incidents.
5. **Match strength to blast radius.** Formalize auth, billing, permissions, parsers, and state machines — not the whole repository or the UI layer.
6. **Anchor proofs to running systems.** Trace replay, trusted-boundary tests, E2E flows, and runtime execution remain mandatory even at the Rattle frontier.
7. **Separate authoring from judging.** Rules and gates live on the base branch; an author cannot edit its own grader.
8. **Validate the checker.** Use mutation and seeded/historical defect benchmarks against known-bad inputs and clean controls, and report both.
9. **Roll out observe-first and prune continuously.** Measure false positives, cap retries, delete unfixable flakes, prune tests superseded by proofs, and use sensor-state history to retire rules/sensors that never fail while fixing frequently failing ones.
10. **Review evidence, not proofs.** Humans sign off on intent, assumption changes, and receipts — not generated proof lines.

[FIGURE 6 — `docs/figures/fig-06-five-planes.svg`: Five planes, each with one job]

---

## 11. Conclusion

The agent era does not make formal verification obsolete. It makes it economically necessary — and dangerously easy to fake.

When humans read every line, formal verification was a specialist tool for kernels, compilers, and cryptography. Now agents write both implementation and tests, and both can share the same blind spot. A green test run samples a few inputs; a green checkmark can certify a specification that says almost nothing. Proof of the wrong thing looks exactly like proof of the right thing.

PDD Kit, Cedar, and the wider ecosystem point to the constructive answer: make intent explicit, make specifications two-sided, prove what matters, test the trusted boundary, and turn the result into a receipt a human can review. Rattle shows where the frontier could go — verified code down to machine bytes — and why every guarantee must ship with a threat model, explicit holes, and a reminder to run the program.

ProofLab was small, but it measured the difference. The empirical suite caught 8 of 12 seeded defects (9 with the pruned examples restored); the formal layer caught the boundary and state-transition gaps it missed, bringing the combined result to 12 of 12, with 9 of 9 spec mutants killed, 49 distinct TLC states without violation, 95 traces replayed without divergence, and a trust gate naming exactly two external assumptions and zero escapes. A later Phase 3 pass added cross-language DST/fuzzing and a 6-item TCB audit; the Stage 1 contract prover then proved the pure Python and TypeScript pricing functions 3/3 each via SMT-LIB2 → Z3 and caught the same seeded defects with counterexamples, while naming what remains out of scope. A 2026-12-22 addendum added a deterministic maintainability-sensor demo — 9 tests, clean baseline pass, synthetic coverage-mutation gap fixture flagging 1/3, and actual cargo-mutants report 19/18/0/1 — while keeping its Python-only lint/deps scope, synthetic fixture, and absent inferential review explicit. It also showed where work remains: the `verus!` mutation blind spot, the finite model, the unproved parsers and clock, the prover's narrow subset and trusted Z3 oracle, and the human decision cards no solver can write for you.

The emerging way to build trustworthy systems is a separation of powers. Humans define intent. Empirical tests and sensors ground reality. Formal methods quantify over the model. An explicit, tested trust boundary names what remains unproved. A receipt makes the claim reviewable. The proofs we ship should be as strong as the claims we make — and nothing like as hollow as a green checkmark.

---

## Sources and code

**Repository:** https://github.com/cwijayasundara/formal_verifications_research_v1.0

- White paper (text): `docs/formal-verification-whitepaper.md`
- Interactive white paper (single-file HTML): `docs/interactive-guide.html`
- Research synthesis: `docs/verifying-agent-code-at-scale.md`
- Implementation roadmap: `docs/implementation-plan.md`
- ProofLab reference harness and results: `reference/README.md`, `reference/RESULTS.md`
- Polyglot contract prover: `prover/README.md`, `prover/RESULTS.md`, `prover/THREAT_MODEL.md`
- Phase 3 R&D watchlist and exit-gate status: `docs/phase3-rd-watchlist.md`
- Maintainability sensors demo: `reference/scripts/sensors.py`, `reference/scripts/sensors.test.py`, `reference/evaluation/sensors-config.json`, `reference/evaluation/sensor-fixtures/coverage-mutation-gap.json`
- Claude Code plugin: `plugins/formal-verification/README.md`

**Primary external sources**

- GitHub Next — PDD Kit project page (November 2026): https://githubnext.com/projects/pdd-kit/
- GitHub Next / Microsoft Research — `githubnext/pdd-kit` (MIT; created December 9, 2026; research prototype): https://github.com/githubnext/pdd-kit
- Anthropic / Addy Osmani — *How the Claude Code team thinks about verification* (November 16, 2026): https://claude.dev/blog/how-the-claude-code-team-thinks-about-verification/
- Anthropic companion posts: *How the Claude Code team does code review* (October 15, 2026), *Using a "chaos loop" to harden the Claude Docs launch* (November 17, 2026), *Our PRs doubled every 45 days* (December 8, 2026): https://claude.dev/blog/solving-code-review-at-anthropic/ · https://claude.dev/blog/chaos-loop-claude-docs-launch/ · https://claude.dev/blog/our-prs-doubled-every-45-days/
- Anthropic — `anthropics/rattle` (Apache-2.0; created December 17, 2026; research preview, unmaintained, unaudited): https://github.com/anthropics/rattle/tree/main
- Microsoft Research (Nik Swamy and Shuvendu K. Lahiri) — *Spotting Specification Gaps with Small Proof-Oriented Tests* (April 16, 2026): https://risemsr.github.io/blog/2026-04-16-spotting-specs/
- Birgitta Böckeler (Thoughtworks) — *Maintainability sensors for coding agents* (May 27, 2026): https://martinfowler.com/articles/sensors-for-coding-agents.html
- AWS Cedar verification: https://github.com/cedar-policy/cedar-spec · https://github.com/cedar-policy/cedar
- Rust verification ecosystem: https://github.com/model-checking/kani · https://github.com/model-checking/verify-rust-std · https://github.com/verus-lang/verus · https://github.com/AeneasVerif/aeneas
- Proof assistants and languages: https://github.com/leanprover/lean4 · https://github.com/dafny-lang/dafny · https://github.com/FStarLang/FStar · https://github.com/midspiral/lemmascript · https://github.com/Z3Prover/z3
- Model checking and simulation: https://github.com/tlaplus/tlaplus · https://github.com/apalache-mc/apalache · https://github.com/informalsystems/quint · https://github.com/tigerbeetle/tigerbeetle
- Static analysis, fuzzing, property and mutation testing: https://github.com/facebook/infer · https://github.com/semgrep/semgrep · https://github.com/google/oss-fuzz · https://github.com/HypothesisWorks/hypothesis · https://github.com/dubzzz/fast-check · https://github.com/proptest-rs/proptest · https://github.com/stryker-mutator/stryker-js · https://github.com/sourcefrog/cargo-mutants

*External metrics were verified on December 20, 2026. ProofLab measurements are original results from this build; seeded defects, checklist items, the coverage-mutation gap fixture, and the sensor-console history scenario are synthetic demonstration artifacts, not production incident data or durable sensor history. Figures are original SVGs in `docs/figures/`.*

**Author:** Chaminda Wijayasundara. **Build, implementation, and measurements:** Chaminda Wijayasundara and **pi** (https://pi.dev/); model `accounts/fireworks/models/deepseek-v4p1-flash-1214` (medium), provider Fireworks AI (https://fireworks.ai/).
