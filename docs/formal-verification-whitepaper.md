# From Vibe Verification to Mathematical Proof: Building Formally Verified Systems in the Agent Era

*A white paper on what formal verification actually guarantees, how intent-first proof workflows close the specification gap, what happened when I built a reference harness (ProofLab), and the architecture that is emerging.*

**Chaminda Wijayasundara · December 2026**

---

## Executive summary

Coding agents now write a large and growing share of production code. Anthropic reports that roughly **90%** of Claude Code's code is written and reviewed by Claude, and that across its CLI and apps the revert rate fell by about **two-thirds** while landing **more than 7× as many changes** between June and October 2026. The bottleneck has flipped from authoring to **establishing justified trust**.

The failure mode is not bad code. It is evidence that is green on the wrong thing. GitHub Next's PDD Kit names four interlocking failures: **plans aren't binding**, **tests check what was built** rather than what was meant, **line-by-line review doesn't scale**, and **"vibe verification"** produces vacuous or one-sided proofs for code that still fails the user. A proof that "only the right password gets a token" is satisfied by a login that denies everyone. A shipping-fee check at `$49.99` and `$50.01` misses the `$50.00` boundary. The checkmark is not the guarantee. The specification is.

I studied the primary sources — PDD Kit, Anthropic's Claude Code verification material, and Rattle — then implemented the adoption roadmap in this repository as a runnable harness, **ProofLab**. It applies Phases 0–2 of the implementation plan to two modules: a pricing/coupon/shipping core verified in place with Verus contracts, and an auth token state machine model-checked in TLA+ and replayed against Rust. Every number below is reproducible from `reference/RESULTS.md`.

The results point to one conclusion:

**Empirical tests sample inputs; formal proofs quantify over all valid inputs — and both are only as strong as their specification and trusted base.**

In a seeded benchmark of 12 realistic defects, the empirical layer (property, differential, auth, trusted-boundary tests) caught **8 of 12**, or **9 of 12** with the example tests we had pruned as redundant restored. Adding the formal layer — Verus proofs for pricing, TLA+-generated trace replay for auth — caught **12 of 12**, including four the empirical suite missed: an exclusive `$50` cutoff, a top-of-range coupon boundary bug, a rejected revoke on an issued token, and a silent role escalation on refresh. The clean baseline passed every stage.

**Vibe verification is the real enemy. Intent artifacts, decision cards, SPOTs, and spec-clause mutation are not ceremony; they are the difference between a proof and a green lie.**

ProofLab shipped 7 SPOTs, 3 in-place Verus contracts, a TLA+ model checking 49 distinct states to depth 9 with zero invariant violations, 95 replayed traces over 332 steps with zero divergences, and **9 of 9 spec-clause mutants killed** (6 Verus contract flips, 3 TLA+ model mutants). On code mutation, `cargo-mutants` killed 18 of 18 viable auth mutants (one unviable) and generated zero mutants for the `verus!`-annotated pricing file — an honest tooling blind spot, not a win.

**Keep the trusted computing base small, explicit, and empirically tested.** ProofLab names exactly two `// TRUSTED:` parsing wrappers and one caller-supplied clock; each wrapper has a passing test; the trust gate reports `1 verified source, 2 trusted boundaries, 0 escapes`; five seeded violation fixtures (escapes in verified or verification sources, missing justification, missing test mapping, stale hash) fail the gate. A receipt records every requirement as **Proven**, **Tested**, **Trusted**, or **Not applicable**, and four example tests superseded by proofs were pruned (28 → 24 tests, all green).

**Formal verification is selective infrastructure, not a repo-wide rewrite.** It belongs on Tier 2–3 surfaces: auth and permissions, pricing and billing, parsers, and state machines. Rattle's research preview shows AI-assisted proof can reach real systems performance — verified zlib, a ray tracer, and an x86/Linux model — while showing why production adoption is still premature and why every proof needs a threat model. The practical architecture is a separation of powers: humans own intent, empirical tests ground reality, formal methods remove input-space blind spots, a small explicit TCB names what remains unproved, and an evidence gate makes the result reviewable.

The rest of this paper covers the specification crisis, what formal verification guarantees, PDD Kit, Rattle, the industry landscape, my ProofLab build, the measurements, the gaps, and the emerging architecture.

---

## 1. The specification crisis: why green checks are not enough

Agents changed the economics of writing software, not of trusting it. A team can generate changes faster than any human can read them, so the bottleneck moves from authoring to **establishing justified trust**. The existing assurance stack — unit tests, coverage reports, code review — assumed humans wrote the code and could explain their assumptions. Agents share their assumptions with the tests they write, and satisfy a weak checker faster than they satisfy a user.

GitHub Next's PDD Kit project documents four failure modes that appear again and again when teams scale coding agents:

1. **Plans aren't binding.** A design document says what should happen, but natural language imposes no hard constraint on generated code. Subtle edge cases drift between the plan and the implementation, and nothing fails until production does.
2. **Tests check what was built.** When an agent writes both the implementation and its unit tests, coverage can look excellent while both share the same blind spot. The tests confirm the code's assumptions instead of the requirements.
3. **Line-by-line review doesn't scale.** Human attention is fixed and agent throughput is not. Reviewers skim, approve, and hope.
4. **Vibe verification.** An agent is asked to "formally verify" its work and responds with weak invariants: `ensures true`, or a one-sided postcondition such as "only the right password gets a token" — which is trivially satisfied by rejecting every password. The checkmark turns green and creates false confidence that is worse than no check at all, because it looks like mathematics.

PDD Kit's case studies make this concrete. In the Pet Store async-login example, the requirement was *"You only get a token with the right password; only admin accounts get admin tokens."* Proving the first half alone is satisfied by a login that always denies; the tool surfaced the missing side as a decision card — must the right password *always* succeed? Writing down that biconditional changed the specification. In the shipping-fee walkthrough, tests passed at `$49.99` and `$50.01` and missed `$50.00`; a later adversarial check found a `$10` coupon that checkout ignored.

The lesson is not "tests are bad." Tests are how software meets reality: UIs, databases, clocks, networks, and third-party libraries cannot be proved from first principles in a reasonable budget. The lesson is that **tests and proofs answer different questions**. Tests ask, "Did it work on the cases I tried?" Formal verification asks, "Does every input allowed by the specification produce an output that satisfies it?" Neither subsumes the other, and neither can be answered without knowing the specification.

---

## 2. What formal verification actually guarantees

Formal verification is not one technique. It is a spectrum of assurance methods that trade proof-engineering cost for strength of guarantee. Figure 1 places the main families on that spectrum; the practical question is not "formal or empirical?" but "which layer answers the risk I actually carry?"

![Figure 1. The verification spectrum](./figures/fig-01-spectrum.svg)

At the empirical end, linters catch structural and pattern mistakes; unit tests pin known cases; end-to-end tests drive real user flows; property-based tests generate many inputs against invariants; differential tests compare a new implementation to a legacy oracle; fuzzing and deterministic simulation explore deep state and fault schedules; mutation testing grades tests by injecting bugs. These methods are cheap for agents to generate, cheap to re-run, and grounded in the real runtime.

At the formal end, model checking (TLA+, Quint, Apalache) exhaustively explores a finite protocol or state-machine model and returns concrete counterexample traces. Bounded model checking (Kani and similar tools) checks bit-precise properties up to a loop or input bound. Deductive verification (Verus, LemmaScript, Pulse, Dafny, F*) proves contracts for **all** inputs in the stated domain. End-to-end stacks (CompCert, seL4, Rattle/AnTT) push proofs from source or IR down to machine code or a kernel model.

Every technique has a boundary. A deductive proof guarantees exactly what its `requires` and `ensures` clauses say. A model check guarantees an invariant only inside the modeled state space; it says nothing about code unless you check conformance. A proof tool trusts its kernel, solver, compiler, runtime, and external items. Rattle's documentation is unusually honest: source-to-MIR lowering is trusted, stack overflow is modeled as allowed so immediate overflow satisfies contracts vacuously, side channels and liveness are unproved, FFI axioms can void all guarantees, and the x86/Linux model is tested against real silicon rather than proved equal to it.

Serious teams therefore do not choose between formal and empirical verification. AWS Cedar is the gold standard: a Lean 4 formal specification and proof of core authorization properties (`cedar-lean`), paired with millions of differential randomized tests (`cedar-drt`) comparing it to the production Rust implementation. The formal model eliminates unknown input cases inside the model; differential testing attacks the model-to-code gap. PDD Kit makes the same move at the workflow level: prove what can be proved, name every external assumption with `// TRUSTED:` plus an empirical test, and label every claim **Proven**, **Tested**, **Trusted**, or **Not applicable**.

The key mental model is simple:

> **Empirical verification grounds your system in reality. Formal verification eliminates blind spots inside the model.**

Formal verification does not make the specification problem disappear. It makes it unavoidable. That is the point.

![Figure 2. Four failure modes, one root problem](./figures/fig-02-failure-modes.svg)

---

## 3. PDD Kit's answer: intent first, proof second

PDD Kit is to formal methods what Spec Kit is to spec-driven development. It shifts the human's job from reading generated code line by line to **validating intent in plain language**, then uses proofs to bind code to that intent. It is explicitly a research prototype (MIT-licensed, created December 9, 2026; Alex Lavaee, Matthai Philipose, Maggie Appleton, and Krzysztof Cieślak), so read it as a workflow blueprint, not a production promise. Its architecture is the clearest description I have seen of how formal verification becomes practical for agent-written code.

### Decision cards and the intent artifact

Before code or proofs, the agent reads the repository and produces **decision cards**: plain-language questions exposing ambiguities the user may not have thought through. The Pet Store examples are canonical: is the `$50` cutoff inclusive at exactly `$50.00`? Is "the right password gets a token" one-sided or biconditional? The output is an **intent artifact** — approved decisions, a flow diagram, and a **spec landscape** separating what will be proved from what remains trusted or out of scope. The human signs off before proof work starts. Skipping this step is what produces vibe verification: a proof is only as good as the sentence it formalizes.

### SPOTs and spec mutation

PDD Kit draws on Microsoft Research's April 2026 work on **SPOTs — Small Proof-Oriented Tests**: small concrete cases proved directly from the spec alone. A SPOT asks whether the specification is strong enough for a client to prove a concrete observable claim. If the spec says "only right passwords succeed" but not "right passwords do succeed," the positive SPOT cannot be proved and the gap becomes visible.

Spec mutation injects a bug into a clause of the specification (for example, flipping `<` to `<=`) in a scratch copy and checks whether the proof still goes through. A surviving mutant means the clause was not constraining behavior; an unviable mutant is excluded from scoring. Any survivor claimed to be "equivalent" (no observable behavioral change) must be confirmed by a **reviewer from a different AI model family** than the one that wrote the spec. Independence is the point.

### Two reviewers, two adversaries, and the trust gate

The workflow separates authoring from judging in both phases. In `pdd-plan`, two independent reviewer agents audit the draft spec and examples and both must approve in the same round. In `pdd-prove`, two adversary agents try to construct inputs where the proof passes but the intent fails. Code or proof bugs loop back for repair; a **spec bug goes back to the human for approval** and is never silently fixed by weakening an `ensures` clause or adding an `assume`/`admit`.

Every external dependency a proof must trust — a password hash, database lookup, token signer — carries a `// TRUSTED:` comment explaining why, directly above it. A CI trust gate enforces a one-to-one match between proof assumptions and justifications, zero hidden proof escapes (`assume`, `admit`, and friends), and that the release build compiles the exact code the verifier checked. The PR becomes a **receipt**: each requirement is Proven, Tested, Trusted, or Not applicable, alongside the spec mutation score, escape count, and new trusted assumptions. Once a behavior is proved for all inputs, redundant example-based unit tests can be pruned while tests remain on the trusted boundary and end-to-end flows.

### What works, and what remains hard

The backends mirror the state of the art: Rust via Verus; TypeScript via LemmaScript (a tech preview lowering `//@` contracts to Lean 4); C and C# via Pulse; Go via Gobra (per the PDD Kit README fetched 2026-12-29); protocols via TLA+/Apalache; Lean natively; and **no direct backend for Python**, where the unit stays an explicit trusted boundary under empirical tests.

The tool foregrounds its limitation: in the Pet Store demo the proofs hold only as strongly as six trusted wrappers, and the spec still has to come from a human. Independent reviewers are only as independent as their contexts and model families. ProofLab replicates the local mechanics — decision cards, SPOTs, spec mutation, trust gate, receipts — without the independent LLM reviewer layer, covered in the limitations section.

![Figure 3. Intent-first proving and the trust gate](./figures/fig-03-intent-proof-tcb.svg)

---

## 4. The planning plane: making plans binding

PDD Kit's project page says it "runs inside Chopin as a planning partner", and Chopin's own documentation (fetched 2026-12-29) names four planning gaps: plans are not interactive, planning is single-player, decisions have no owner, and plans are walls of text where a diagram would be read faster. Chopin answers them with plan documents linked to a repository, a Planner that proposes edits, **decision cards** that people settle with an explicit Save, a one-sentence **why** on each settled decision, a **draft** or **ready** mark bound to an exact revision (any edit reverts it), and open decisions reported as "assumed, not yet approved".

This package's plugin implemented PDD Kit's proving side closely and its planning side thinly: `/formalize-intent` wrote a free-text intent file and a `DECISIONS.json` with no owner, no history and no check. The paper's own falsification experiment showed the cost. An independent evaluator agent given the plain-language intent read the rounding sentence "the discount is rounded down" and blocked the shipped pricing module, whose contract floors the discounted total (101 cents at 10 percent leaves 90 payable, not 91). The Verus proof, the SPOTs and every property test were green — on the other reading. The defect was in the planning artifact.

The plugin now has a **planning plane** built the way its verification side is built: state in files, offline scripts, a verdict no model computes by hand.

- **A structured plan.** `verification/<name>/PLAN.json` holds the intent, requirements with stable IDs, an entrypoint (`file`, `symbol`) and a disposition (**Prove**, **Test**, **Trust**, **Not applicable**), decision cards with at least one **worked example** per option, a flow map, and approvals. `INTENT_ARTIFACT.md`, `DECISIONS.json`, a PDD Kit-shaped `plans/<name>.md` and an offline `PLAN.html` (flow map in inline SVG, decision cards on the nodes they govern) are generated from it, so the picture cannot drift from the plan.
- **Decisions people own.** `settle`, `reopen`, `discard`, `take` and `record-review` append history; a settled decision carries who, when, their role, a one-sentence *why* (at most 300 characters), and keeps its earlier answer on reopen. A recorded role of `agent` cannot settle, mark ready, approve or convert to draft. Two options whose examples give the same output for the same input are reported as indistinguishable before anyone builds on them.
- **Three states.** `draft` → `ready` → `approved` are separate person actions. Readiness means the plan validates; it is not permission to prove. Any change to the binding content after approval reverts the plan to draft, and `approved` is what evidence capture requires.
- **Worked examples become tests.** The chosen option's examples become SPOTs proved from the spec; each rejected option's example becomes a **refuted twin** the verifier must reject. In the ProofLab pilot the rejected reading — `apply_coupon(101, 10) == 91` — was injected into a scratch copy and Verus rejected it: `refuted: 1/1`.
- **The plan gate.** `proof_pack.py` is **NOT PROVEN** without an approved, valid plan in which every evidence requirement traces to the plan, every plan requirement has evidence, each `prove` requirement's entrypoint file is in the passing formal evidence (the entrypoint proved as itself), no tracked file is listed by no requirement, and `source_commit` is unchanged for the requirement files. An open decision on a requirement, or fewer than two approving model families, caps the verdict at **PARTLY PROVEN** and is listed in the receipt as assumed, not approved. `PLAN.json` is tracked evidence: editing the plan after capture makes the evidence stale.
- **Async team review.** State stays in files, so a second person reviews a plan as a diff, settles a decision with their own name, records a support or objection take, and reads a generated digest of what changed since approval. No server and no live session; that is the deliberate departure from Chopin.

![Figure 7. The planning plane: a plan that is binding, owned and visual](./figures/fig-07-planning-plane.svg)

The routing rule below is what "predictable delivery" means operationally: each kind of requirement has a minimum set of empirical and formal layers, and exit gates a script can check.

| Requirement kind | Empirical layers | Formal layers | Exit gates |
| --- | --- | --- | --- |
| Tier 0–1 feature or glue | `verify` skill (real app, under 2 minutes), E2E flow, lint and typecheck | None | Evidence fresh; verification stamp not `none`, or a stated reason |
| Tier 2 pure decision logic | Property tests (round-trip, invariant, idempotency, equivalence), differential test with an approved-diff list, diff-scoped mutation | In-place contract on the entrypoint, SPOTs and refuted twins from worked examples, spec-clause mutation | Plan approved; zero escapes; every spec mutant killed or approved across model families; no open decision on the requirement; mutation score reported |
| Tier 2–3 state machine or protocol | Deterministic simulation with injected faults, replay from a seed, trace replay | TLA+/Quint model with trace replay | Model check with zero violations; zero replay divergences |
| Parser or external boundary | Fuzzing, property tests, an empirical test per `// TRUSTED:` clause | A trusted contract the proof relies on | Every trusted piece named, justified and tested; TCB not growing relative to verified code |
| Anything a person must judge | E2E and human review | None | Listed `not applicable` in the plan |

Two facts about neighbouring tools are worth stating precisely. **Spec Kit** is a spec-driven-development workflow — a constitution, specify, plan, tasks, implement, converge — whose artifacts are natural language and checklists; it produces no mathematical specification and nothing a verifier can check against code. PDD Kit is "roughly what Spec Kit is to Spec-Driven Development" for formal methods. And PDD Kit's language list has grown beyond the one this paper first described: its README (fetched 2026-12-29) now names **Go via Gobra** beside Lean, Rust (Verus), TypeScript (LemmaScript) and C/C# (Pulse); Python still has no in-place backend.

---

## 5. Rattle and the end-to-end frontier

PC World's headline version of this story would be "AI can now prove entire systems." The repo says something more interesting and more disciplined.

Anthropic's **Rattle** (Apache-2.0, created December 17, 2026) is a research preview that explicitly states it is **not maintained, not accepting contributions, and not security audited**. It contains known holes and must not be used for production deployment or for verifying untrusted code. Its components are:

- **`rattle/`**: a Rust-like dependently typed systems language, compiler, and standard library. It has `requires`/`ensures` contracts in AnTT, a Polonius-style borrow checker, verification of `unsafe` blocks, and a self-hosted optimizing backend aiming for 10× faster debug builds and under 100 ms incremental edit-to-binary. It is bootstrapped from AnTT with byte-for-byte deterministic final builds.
- **`antt/`**: a dependent type theory and proof assistant built on predicative **Cartesian cubical type theory** with indexed and higher inductive types. Its design targets agent-authored proof scale: predictable implicit/instance solving, bidirectional checking/synthesis with **no mutable goal state** in tactics, and **opaque-by-default definitions with controlled unfolding** (after Gratzer et al.) to enable parallel, declaration-level cached checking. The kernel has a fast executable and an Aeneas-verified slow kernel.
- **`x86-model/`**: a formal operational semantics of x86-64 (TSO memory model) and Linux processes, written in Lean and AnTT, with an executable runner. It encodes Intel/AMD manual semantics plus observed chip-family deviations and is validated by heavy Claude-driven red-teaming and hardware fuzzing — **tested, not proved**, against real silicon.

The demos are ambitious, and the repo presents several as preliminary: a verified `exprc` compiler with a one-line end-to-end theorem that running the emitted x86 bytes prints what the source interpreter returns; a verified zlib with three implementations (including AVX-512 assembly) checked against a roughly 500-line RFC 1950/1951 spec and decompressing around 1.5× faster than libdeflate in preliminary benchmarks; a verified ray tracer from the rendering equation through floating point, SIMD, BVH, and threads; almost all of Lean's Mathlib (230,000+ theorems) checked in about six minutes cold on 16 cores in a preliminary run; and an executable x86-model booting Linux from reset to shell on four processors and running CPython, OpenJDK, nginx, and even Lean checking a proof about the model on itself.

Rattle's most valuable contribution may be its **threat model culture**. The source-to-MIR lowering is trusted and has had silent miscompilation bugs; stack overflow is modeled as allowed, so a program that overflows immediately satisfies contracts vacuously and still has to be run; timing, memory usage, side channels, and liveness are unproved; a C import's declared contract is an axiom and one false axiom voids everything including memory safety; the final executable links unverified AnTT and musl; stale caches and inferred axioms have produced soundness holes; `--unproved` builds make no guarantees; and the environment assumes no debugger, no `/proc/self/mem` tampering, standard file descriptors, working hardware, and x86-64 Linux.

The takeaway is not "deploy Rattle." It is that end-to-end verified toolchains are becoming technically plausible for AI-assisted work, and that the same discipline belongs in every smaller formal effort: **state what the proof covers, name the assumptions, and run the system.** Rattle belongs on the Phase 3 R&D watchlist; its threat-model rigor belongs in Phase 2 today.

---

## 6. The industry landscape converges on hybrid verification

I surveyed the broader ecosystem in `docs/verifying-agent-code-at-scale.md`; GitHub metrics below were verified via the GitHub API on December 20, 2026. The tools are numerous, but the successful patterns are consistent.

| Project / ecosystem | Organization | Category | Approach and best use | Key tradeoff |
| --- | --- | --- | --- | --- |
| **Cedar** (`cedar-spec`, `cedar-lean`, `cedar-drt`) | AWS | Hybrid formal + differential | Lean 4 spec/proofs paired with millions of differential randomized tests against Rust production code | Maintaining spec-code equivalence |
| **Verus** | MSR / CMU / ETH / VMware et al. | Deductive verification | In-place `requires`/`ensures` proofs for Rust systems code; PDD Kit's flagship Rust backend | Proof ergonomics; Z3 variance on hard lemmas |
| **Kani** | AWS / Model Checking | Bounded model checking | Bit-precise CBMC-backed checks for UB, panics, overflows, and assertions in Rust | Loop/input bounds limit unbounded proofs |
| **`verify-rust-std`** | Rust Foundation / Model Checking | Stdlib verification | Tool-agnostic effort uniting Flux, ESBMC, Kani, KMIR, and VeriFast for the Rust standard library | Fragmented tooling; long-term effort |
| **Lean 4 / Dafny / F\* + Pulse** | Lean FRO / Amazon / MSR + Inria | Proof assistants and verification-aware languages | Expressive specs and separation-logic verification for crypto, auth, policy, and C/C# backends | Specialist skill and proof-engineering cost |
| **TLA+ (TLC) / Apalache / Quint** | Lamport / Linux Foundation; Informal Systems | Model checking | Exhaustive finite-state checks for consensus, replication, leases, and token state machines | Verifies the design, not the code; needs trace replay |
| **CompCert / seL4** | Inria / AbsInt; seL4 Foundation | End-to-end verification | Verified C compilation and a verified microkernel from abstract spec to binary | Multi-person-year cost; C subset, lower peak optimization |
| **TigerBeetle (VOPR) / OSS-Fuzz** | TigerBeetle; Google | Deterministic simulation and fuzzing | Seeded cluster simulation with injected faults; continuous coverage-guided fuzzing | Fault-injectable architecture; oracles for logic bugs |
| **Property and mutation testing** (Hypothesis, fast-check, proptest; StrykerJS, cargo-mutants) | Open-source ecosystems | Empirical and meta-verification | Randomized invariant testing across Python/TS/Rust; injected-fault grading of tests | Property quality is agent/human-dependent; mutation compute cost |
| **Infer / Semgrep** | Meta; Semgrep | Static analysis | Compositional separation-logic analysis at meta scale; fast source-like pattern rules for diff guardrails | Bug classes, not full functional correctness |
| **Maintainability sensors** (ESLint thresholds + custom guidance, dependency-cruiser, GitLeaks, coupling/modularity review, sensor history) | Thoughtworks experiment; OSS ecosystems | Computational + inferential feedback loops | Tuned lint thresholds for AI failure modes, layer/dependency rules, coverage-vs-mutation gap, scheduled security/data-handling/modularity reviews, visible suppressions, and state-history pruning | Noisy metrics; false alarms on deliberate patterns; feedback overload; sensor conflicts |

Five patterns recur:

1. **Model or spec plus differential testing.** AWS Cedar is the template: a clean Lean specification plus continuous randomized differential tests tying it to production code. It works even when an end-to-end verified toolchain is out of reach.
2. **Generation is separated from verification.** Rules live on the base branch, CI fetches them read-only, and checkers run with different tools, contexts, or model families. An author that can edit its own grader is not being verified.
3. **Mutation testing is becoming an anti-vibe-verification gate.** Injecting bugs into specs and tests is the most direct way to catch tautological assertions and vacuous contracts.
4. **For distributed state, deterministic simulation and chaos loops deliver outsized returns.** TigerBeetle's VOPR abstracts clock, network, disk, and RNG so failures replay from a single seed; FoundationDB and Anthropic's Claude Docs chaos loop share the philosophy. When full proofs are uneconomical, deterministic fault injection explores far more schedules than manual tests.
5. **Sensors supplement guides and must themselves be evaluated.** Böckeler's maintainability-sensor experiment shows the practical loop: deterministic sensors (lint thresholds tuned to AI failure modes, dependency rules, coverage+mutation, SAST/secret scans) with self-correction guidance in their messages, slower inferential reviews for modularity/security/data handling, and state-history telemetry that reveals never-failing rules to prune and frequently failing rules to fix. Sensors catch internal-quality drift that functional tests and proofs miss, but they create false confidence or feedback overload if turned on without guidance and pruning.

The synthesis is a risk-tiered portfolio: Tier 0–1 gets empirical checks and diff-triggered review; Tier 2 (auth, billing, migrations, parsers) gets property + differential + mutation plus selective in-place proofs and SPOTs; Tier 3 (consensus, ledgers, crypto, compilers, kernels) gets TLA+/Quint models with trace replay, DST/fuzzing, and formal threat models. The full tiering is in `docs/verifying-agent-code-at-scale.md`.

---

## 7. My build: ProofLab, from empirical baseline to formal gate

I wanted this paper's claims to rest on something I built and measured, not only primary-source reading. The repo already held the research synthesis, the phased plan, and the interactive guide, so I treated `docs/implementation-plan.md` as the specification, created the `formal-verification-whitepaper` branch, and implemented Phases 0–3 as a small Rust crate plus scripts under `reference/`: **ProofLab** (with Phase 3 extended to Python and TypeScript parity harnesses).

The demo has two deliberately different modules, matching the plan's Tier 2/3 recommendation:

- **Pricing** (`reference/src/pricing.rs`): **Tier 2**. `apply_coupon` (floor-rounded percentage), `shipping_fee` (free at or above `$50.00`), and `order_total` (coupon then shipping on the discounted total, with a bounded input domain). This is the in-place deductive verification target.
- **Auth** (`reference/src/auth.rs`): **Tier 3 state machine**. Token issue, activate, refresh, revoke, and expire, with usable iff active and `now < expires_at`, terminal revoked/expired states, and immutable role/id/issued_at. This is the design-model + conformance target.

A small `pricing_legacy` oracle exists solely for differential testing. It checks the shipping cutoff against the pre-discount subtotal — the one intended migration change, encoded in an allowlist predicate. `boundary.rs` contains the two external text parsers (`decode_rule`, `parse_coupon_percent`) marked `// TRUSTED:` with empirical tests. The caller owns `now`; that trust decision is documented in the auth intent artifact.

### v1: the empirical and hygiene layer (Phases 0–1)

Before writing proofs I put the guardrails in place:

- **Phase 0 hygiene:** a root `REVIEW.md` with severity tags, rules, and 12 diff-triggered items; a repo-local Pi `verify` skill and `AGENTS.md`; a `verify.sh` loop (`cargo fmt --check`, `cargo clippy --all-targets -- -D warnings`, tests); a commit stamp gate supporting `off`/`observe`/`enforce`, `Verified-By:` trailers, a `Verification-Skip-Reason:` for `none`, and a session escape hatch after two consecutive blocks (7 test cases, including hatch reset).
- **Phase 1 oracles:** `proptest` properties for round-trip encoding, pricing invariants, coupon-code idempotency, reference equivalence, and coupon extremes; a deterministic 5,000-sample differential harness against the legacy oracle with an allowlist; a diff-checklist engine; a seeded-defect evaluation harness; and a `cargo-mutants` wrapper.
- **Phase 0/1 maintainability sensors (demo, added 2026-12-22):** a deterministic stdlib-only Python sensor CLI (`reference/scripts/sensors.py`) with lint thresholds tuned to AI failure modes and self-correction guidance, reasoned visible suppressions, dependency/layer rules, a coverage gap report (synthetic at first, measured since 2026-12-29), cargo-mutants report querying, and sensor history/trend diagnostics. Measured in `reference/RESULTS.md`: 8 tests pass; the size, complexity and layer limits pass on 23 Python and TypeScript files with no exceptions; after tests were added, none of 144 small code changes goes unnoticed (12 did at first); actual cargo-mutants report reads 19 tested / 18 caught / 0 missed / 1 unviable with `src/pricing.rs` at 0 mutants.

The pricing implementation is the same file that receives Verus contracts: it compiles as ordinary Rust through `vstd` (`verus!` erases specs for normal builds), and the same bytes are verified by `cargo verus verify`. That avoids the "verified copy drifted from production copy" failure mode.

### v2: intent artifacts, proofs, models, and trust gates (Phase 2)

For each module I wrote an **intent artifact** with decision cards and a spec landscape before touching the proof:

- **Pricing (`DC-PRICING-1..4`):** inclusive `$50` cutoff applied **after** the coupon; floor rounding with `0%` identity and `100%` zero; legacy pre-discount-cutoff behavior as the single intended migration change; inputs bounded at `MAX_SUBTOTAL_CENTS = 100_000_000_000`, with the trusted boundary rejecting larger values.
- **Auth (`DC-AUTH-1..4`):** positive, non-overflowing TTL; **biconditional** usability (active and `now < expires_at`, all other states rejected); revoked/expired terminal and non-resurrectable; refresh changes only `expires_at`, leaving role, id, and issued-at immutable.

Then the formal layer:

1. **Verus in-place contracts** on `apply_coupon`, `shipping_fee`, and `order_total`, including the floor formula and exact composition, with a nonlinear-arithmetic hint for the bounded multiplication.
2. **Seven SPOTs** in `verification/spots/pricing_spots.rs`: 4999 costs 500, 5000 is free, `$50` with 10% coupon yields 5000, `$50` with 0% is free, a 100% coupon is zero, 101 at 10% floors to 90, and 0% is identity.
3. **A TLA+ model of the auth token** with named actions, finite bounds (time/expiry ≤ 4, TTL 1–2), a `terminal_seen` history variable to catch resurrection, and invariants `TypeOK`, `TerminalNeverUsable`, `IssuedNeverUsable`, `NoResurrection`, and `RoleNeverChanges`. TLC runs breadth-first and dumps the action-labeled state graph.
4. **Trace replay:** an extractor parses the TLC DOT graph, enumerates every action path up to depth 4 deterministically into a generated Rust module, and `tests/trace_replay.rs` replays each trace against `auth::Token`, checking state, expiry, role, and terminal history at each step.
5. **Spec-clause mutation:** a scratch-copy harness applies six contract flips to the Verus pricing file and three model mutations to TLA+, classifies each as killed by proof, killed by TLC, or survived, and never hides a survivor.
6. **Trust gate and receipt:** `trust-gate.mjs` scans verified sources for `assume(`, `admit(`, `sorry`, `axiom`, `external_body`, and `unsafe`; requires each `// TRUSTED:` comment to have a justification and a `// TRUSTED-TEST:` mapping to an existing test; and checks a SHA-256 manifest recorded after Verus succeeds. The PR receipt records seven requirements, the spec mutation score, escape count, and new trusted assumptions, enforced by `check-receipt.mjs` and CI.

No independent LLM reviewer or adversary agents were run: this environment has no subagent tool, and I will not claim multi-agent review that did not happen. SPOTs, spec mutation, and the trust gate are the automated stand-ins; the two-reviewer/two-adversary loop remains a documented gap.

### v3: continuous hardening and polyglot parity (Phase 3)

Phase 3 adds a deterministic simulation testing (DST) simulator over the auth token state machine: an injectable logical clock, SplitMix64 RNG, in-memory disk with injected write failures and crash/reload, and per-step usability/terminal-state invariants. A single integer seed replays a run, and the same seed produces identical `trace_hash` and `final_digest` in Rust, Python, and TypeScript. A deterministic seeded boundary fuzzer targets the `TRUSTED` parsers with input shrinking and seed replay, a `tcb-audit` script counts trusted annotations and trusted LoC across the three languages into a checked-in report, and a nightly workflow runs enlarged budgets. The Python and TypeScript harnesses mirror pricing, auth, boundary parsing, property/differential tests, and TLA+ trace replay against the same model and traces; neither has an in-place proof backend in this environment (TypeScript's LemmaScript is a tech preview and Python has none), so their formal artifact is model-based trace replay plus mirrored contracts of the Verus-proved pricing core. The R&D watchlist (Rattle/AnTT, `verify-rust-std`, Lean/Aeneas/LemmaScript) is documented in `docs/phase3-rd-watchlist.md`; no toolchain was graduated.

### v4: the planning plane (2026-12-29)

The planning plane adds `plugins/formal-verification/scripts/plan.py` and `PLAN.json` for the pricing and auth pilots (`reference/verification/plan/<name>/`), with generated `INTENT_ARTIFACT.md`, `DECISIONS.json`, PDD Kit-shaped `plans/<name>.md` and offline `PLAN.html`. Both plans are approved; the rounding decision `DC-PRICING-2` is settled for the shipped behaviour with the reason recorded, and the earlier intent wording is corrected. The rejected reading is kept as a refuted twin: `reference/scripts/refute-spot.py` appends `apply_coupon(101, 10) == 91` to a scratch copy of the SPOTs and Verus rejects it (`refuted: 1/1`). The plan gate is wired into `proof_pack.py` and exercised by 13 seeded fixture tests (9 expect **NOT PROVEN**, 2 **PARTLY PROVEN**, 1 **PROVEN**, and a take leaves an approved plan approved). No production source, contract or existing SPOT changed; `ci-local.sh` stays green (Verus 14 verified, 0 errors; TLC 49 distinct states; spec mutation 9/9 killed).

![Figure 4. ProofLab reference architecture and trust boundary](./figures/fig-04-prooflab-architecture.svg)

---

## 8. What I measured

All figures come from `reference/RESULTS.md` (core runs on December 20, 2026; Phase 3 added 2026-12-21; maintainability sensors added 2026-12-22): Rust 1.99.1, Verus `0.2026.12.13.c2ee748`, `vstd = 0.0.0-2026-12-13-1030`, TLA+ tools 1.8.0 on OpenJDK 21, Node 26, Python 3.15, `cargo-mutants` 27.1.0, and `proptest` 1.12.0.

![Figure 5. What the build measured](./figures/fig-05-measured-results.svg)

### The layered comparison: 8/12 → 12/12

The benchmark applies 12 single-edit defects (6 pricing, 6 auth) to a scratch copy. They are synthetic and tied to the decision cards, not historical incidents. The **v1 empirical stage** runs the durable property, differential, auth, and trusted-boundary tests; the **formal stage** runs `cargo verus verify` for pricing and `cargo test --test trace_replay` for auth; the clean baseline is unmutated.

**Detection by defect:** pricing — P1 cutoff-exclusive (v1 missed, Verus caught), P2 factor-101, P3 round-up, P5 ignores-fee, P6 100%-coupon (v1 + Verus), P4 cap-boundary (v1 missed, Verus caught). Auth — A2 revoked-usable, A3 expired-usable, A4 expiry-boundary, A5 refresh-from-issued (v1 caught); A1 revoke-issued and A6 role-escalation (v1 missed, trace replay caught).

**v1 empirical: 8/12 (9/12 with the pruned examples restored). Formal layer directly: 8/12 (all six pricing defects plus A1 and A6). v2: 12/12. Clean baseline: all stages pass.**

The four v1 misses are what formal methods are for. An exclusive `$50` cutoff and a top-of-range cap branch are boundary cases sampled tests are unlikely to hit; Verus rejects both for all valid inputs. The `$50` cutoff is not a formal-only catch, though: a one-line example test at exactly `$50.00` finds it, and we had pruned that test because the proof covered it. With the pruned examples restored, the empirical stage catches 9 of 12, so the fairer reading is that formal methods added three defects, not four. Revoke-from-issued and role-escalation-on-refresh were unexercised branches that TLA+ and trace replay visited. Conversely, A2–A5 (all in `is_usable`) were caught empirically; trace replay checks transitions, not that predicate, so the layers complement each other.

### Proofs, model checking, mutation, and gates

| Measurement | Result |
| --- | --- |
| Verus verification | `verification results:: 14 verified, 0 errors` for `prooflab` (plus `2408 verified, 0 errors` for `vstd`); 3 pricing contracts and 7 SPOTs; **0 proof escapes** |
| Spec mutation | **9/9 killed, 0 survived, 0 unviable** — 6 Verus contract mutants killed by proof, 3 TLA+ model mutants killed by TLC |
| TLC model check | **90 states generated, 49 distinct, 0 left on queue**, complete search depth **9**, no invariant violation; optimistic fingerprint-collision estimate `1.1E-16` |
| Trace replay | **95 traces, 332 steps, 0 divergences** (all state-graph action paths up to depth 4) |
| Trust gate | `1 verified sources, 2 trusted boundaries, 0 escapes`; **6/6** gate tests pass, including five seeded failure fixtures (escapes in manifest or verification sources, missing justification, missing test target, stale hash) and one comment-ignore check |
| Property tests | 6 randomized `proptest` properties × 256 cases = **1,536 generated cases**, plus one fixed rejection test; all 7 pass |
| Differential tests | `seed=0xc0ffee samples=5000 matches=4943 allowlisted=57 mismatches=0` |
| Code mutation | `cargo-mutants`: **19 mutants tested, 18 caught, 1 unviable, 0 missed, 0 timeout** in about 26 seconds. Viable score 18/18; **0 mutants generated for `src/pricing.rs`** because the `verus!` macro hides items from the syn-based mutator |
| Stamp gate | **7/7** tests (enforce block/accept, observe would-block, `none` reason requirement, off, two-block escape hatch and reset) |
| Diff-checklist | 12 items; **9 triggered** on the demo changed paths; 4/4 unit tests pass |
| PR receipt | **7 valid requirements** across Proven/Tested/Trusted/Not applicable; validator 4/4 tests |
| Pruning | **28 → 24 tests** after deleting four example tests strictly superseded by the Verus proof; full suite green |
| Maintainability sensors (2026-12-22) | **8 tests**; size, complexity, layer and cycle limits pass on 23 Python and TypeScript files (0 findings, 0 exceptions); measured coverage gap: **0 of 144** small code changes go unnoticed in six Python and TypeScript files (12 before tests were added); cargo-mutants report `19 tested / 18 caught / 0 missed / 1 unviable`, `src/pricing.rs` 0 mutants |
| Phase 3 DST | Seed 42/100 steps: `trace_hash=e4c23079b3050775 final_digest=3972e90693deaa90` identical in Rust/Python/TypeScript; 200-seed × 100-step sweep: 705 write failures, 2,510 reloads, 0 violations in all three languages |
| Phase 3 fuzzing | Rust `seed=1, iterations=10000, failures=0`; Python/TS `seed=1, iterations=2000, failures=0` |
| Phase 3 polyglot harnesses | Python and TypeScript each **26 tests pass** (Hypothesis/fast-check 4 properties × 200 = 800 generated cases or runs; TLA+ trace replay 95 traces / 332 steps / 0 divergences) |
| Phase 3 TCB audit | **6 trusted items** (2 per language), 81 trusted LoC, 1,797 source LoC, ratio 0.045075; 6/6 audit tests pass |
| Planning plane (2026-12-29) | Plan gate: 13 fixture tests (9 **NOT PROVEN**, 2 **PARTLY PROVEN**, 1 **PROVEN**, 1 take-stability); refuted twin `apply_coupon(101, 10) == 91` rejected by Verus, `refuted: 1/1`; pilot plans validate and are approved (3 tests); plugin scripts **49** tests, plugin structure **9** tests; `ci-local: ok`; prover **96** tests; docs check ok |

Two honest details matter. `cargo-mutants` generated no mutants for `pricing.rs` — a tooling limitation, not evidence that the pricing tests are strong: the `verus!` macro body is outside what it parses, so pricing mutation comes from the spec-mutation harness and seeded-defect evaluation. And the Verus count of 14 includes three pricing functions, seven SPOTs, and supporting definitions; the claim that matters is zero errors plus the contracts and SPOTs. The spec-mutation matrix shows those contracts constrain behavior: flipping the cutoff to strict `>`, changing the factor to `101 - percent`, weakening the postcondition to `<=`, dropping preconditions, claiming shipping is always zero, or swapping fee branches all fail verification; allowing refresh from revoked, expiring into active, or escalating role on refresh all produce TLC counterexamples.

The layered evaluation is the most useful result for a team deciding where to spend effort. Formal verification did not replace the property, differential, and auth tests; it closed specific gaps they left open and made the spec itself testable. The empirical layer caught four defects the formal model did not directly cover; the formal layer caught four the empirical suite missed.

---

## 9. What is still open, honestly

ProofLab is a small demonstration harness, and the paper is more useful if its limits are as explicit as Rattle's.

- **Demo scope and synthetic evidence.** The crate is not a production service; the 12 seeded defects and checklist items are synthetic or derived from public boundary patterns and decision cards, not historical incidents. The 8/12 → 12/12 result (9/12 → 12/12 with the pruned examples restored) validates the method on this benchmark, not a prediction about a real codebase.
- **Maintainability sensors are a narrow demo.** The lint/dependency checks cover Python `reference/python/prooflab/*.py` only; the coverage-mutation gap fixture is synthetic; no LLM inferential modularity/coupling review was executed; and no durable multi-run real sensor history exists yet (the mechanics are tested with temporary/fixture history). Sensor suppressions and threshold changes are visible review entry points, not silent passes.
- **No independent LLM reviewers or adversaries inside the proof loop.** No subagent tool was available, so the PDD Kit two-reviewer/two-adversary loops and cross-model equivalent-mutant rule were not executed. SPOTs and spec mutation are automated stand-ins; no equivalent-mutant claims were made because there were zero survivors.
- **The trusted boundary is empirical.** `decode_rule`, `parse_coupon_percent`, and the caller-supplied clock have tests, not proofs. The clock is an explicit parameter rather than hidden global state, which makes the boundary visible but does not verify it.
- **The TLA+ model is finite, and replay is bounded.** TLC checks a model with time/expiry ≤ 4, TTL 1–2, one initial state, and fixed role history; trace replay checks paths to depth 4. The `is_usable` defects (A2–A5) were caught by tests, not replay, because the harness checks transitions and resulting state/expiry/role, not the helper.
- **Verus, Z3, Rust, and `vstd` are trusted.** The SHA-256 manifest guards against post-verification edits and the trust gate scans for escapes, but neither proves the toolchain sound.
- **`cargo-mutants` has a macro blind spot.** It sees `src/auth.rs`, not the `verus!` pricing body. Spec mutation and seeded defects fill that gap here; a larger Verus codebase needs a macro-aware mutation strategy.
- **Observe mode only.** The stamp gate tests all three modes, but CI configures `observe`, as the implementation plan requires before enforcement; false-positive rates need real team data.
- **Phase 3 is a demo, not production hardening.** DST and seeded fuzzing run against an in-repo token-service simulation and boundary parsers, not a production distributed/storage service; there is no nightly-toolchain `cargo-fuzz`/libFuzzer or hosted 24/7 OSS-Fuzz deployment, and no Rattle/AnTT experiments were run. The nightly workflow is configured but was not executed on a schedule from the local environment. Python/TypeScript harnesses have no in-place proof backend here; TCB tracking has one snapshot, so the trend gate needs future audits. Rattle/AnTT, `verify-rust-std`, and Lean 4/Aeneas/LemmaScript remain on the watchlist in `docs/phase3-rd-watchlist.md`.
- **The planning plane is asynchronous and file-based.** It follows Chopin's practices for decisions, worked examples and revisions, but not its live multi-user editing, hosted planner or runner pool. A team that wants real-time planning should use Chopin; this plugin's state lives in files under `verification/<name>/`.
- **The pilot's approvals were recorded by the agent.** The settlements and approvals in `reference/verification/plan/` were run by the agent on the author's explicit instruction of 2026-12-29 and are recorded under the author's name and role. The scripts refuse an `agent` role, but a person can still instruct a model to act on their behalf; nothing cryptographically proves a human clicked. `readiness.reviews` is empty for the pilot plans (no subagent tool), so a verdict on them would be capped at **PARTLY PROVEN**.
- **Intent still belongs to humans.** ProofLab's decision cards were authored by me. The evaluator arm was re-run on the corrected intent (2026-12-29, Opus 5.6 and Sonnet 5.6, three runs each, 84 reviews, 0 errors): all 12 seeded defects were caught in every run, P3 and the clean-pricing false block included, and clean pricing was approved in all six runs. Clean auth was approved in 5 of 6 runs; the one objection (`activate()` takes no `now`) is a real design finding, not a seeded defect. It is one reviewer, not PDD Kit's two reviewers and two adversaries; the raw reviews grade at verdict level. The largest residual risk is a specification that is precise, two-sided, proved, and still wrong about what the user wanted; PDD Kit keeps that step visible rather than automating it away.

---

## 10. The emerging way to build trustworthy systems in the agent era

Putting the sources and ProofLab results side by side, a consistent architecture emerges: a separation of powers where each layer has one job and a clear trust boundary, so no single check or author is the root of trust.

![Figure 6. Five planes, each with one job](./figures/fig-06-five-planes.svg)

**Intent plane.** Humans approve plain-language intent and decision cards before proof work; the spec landscape says what will be proved, trusted, or left out of scope. Meaning is not delegated to the model.

**Empirical plane.** Fast verify skills, E2E flows, property/differential tests, mutation, fuzzing, deterministic simulation, and maintainability sensors (lint thresholds with self-correction guidance, dependency rules, coverage-mutation gap, scheduled modularity/security reviews) ground the system in its runtime and its structure. Base-branch `REVIEW.md` rules, diff-triggered checklists, and visible suppressions/threshold exceptions keep review focused without letting authors edit their own judges.

**Formal plane.** Selective in-place contracts (Verus, LemmaScript, Pulse, Dafny), design models (TLA+, Quint, Apalache), SPOTs, and spec-clause mutation prove whole input spaces where the blast radius justifies it. Proof bugs loop back; spec bugs go to the human.

**Trust-boundary plane.** Every unproved dependency is named with `// TRUSTED:` and an empirical test; escapes fail CI; a trust gate and verified-source hash ensure the shipped code is the checked code. The TCB is measured and shrunk over time.

**Evidence and governance plane.** PRs carry receipts (Proven/Tested/Trusted/Not applicable), mutation scores, escape counts, and new assumptions. Commit gates roll out `observe → enforce` with bounded retries and an escape hatch; flaky tests are fixed or deleted, redundant tests pruned, and humans review evidence and intent rather than proof lines.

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

---

## 11. Conclusion

The agent era does not make formal verification obsolete. It makes it economically necessary — and dangerously easy to fake.

When humans read every line, formal verification was a specialist tool for kernels, compilers, and cryptography. Now agents write both implementation and tests, and both can share the same blind spot. A green test run samples a few inputs; a green checkmark can certify a specification that says almost nothing. Proof of the wrong thing looks exactly like proof of the right thing.

PDD Kit, Cedar, and the wider ecosystem point to the constructive answer: make intent explicit, make specifications two-sided, prove what matters, test the trusted boundary, and turn the result into a receipt a human can review. Rattle shows where the frontier could go — verified code down to machine bytes — and why every guarantee must ship with a threat model, explicit holes, and a reminder to run the program.

ProofLab was small, but it measured the difference. The empirical suite caught 8 of 12 seeded defects (9 with the pruned examples restored); the formal layer caught the boundary and state-transition gaps it missed, bringing the combined result to 12 of 12, with 9 of 9 spec mutants killed, 49 distinct TLC states without violation, 95 traces replayed without divergence, and a trust gate naming exactly two external assumptions and zero escapes. It also showed where work remains: the `verus!` mutation blind spot, the finite model, the unproved parsers and clock, and the human decision cards no solver can write for you.

The emerging way to build trustworthy systems is a separation of powers. Humans define intent. Empirical tests ground reality. Formal methods quantify over the model. An explicit, tested trust boundary names what remains unproved. A receipt makes the claim reviewable. The proofs we ship should be as strong as the claims we make — and nothing like as hollow as a green checkmark.

---

## Sources and code

### Repository artifacts

- White paper: `docs/formal-verification-whitepaper.md` (this document)
- Research synthesis: `docs/verifying-agent-code-at-scale.md`
- Phased implementation roadmap: `docs/implementation-plan.md`
- Interactive visual guide: `docs/interactive-guide.html`
- Design and implementation plan (this work): `docs/superpowers/specs/2026-12-20-formal-verification-whitepaper-design.md`, `docs/superpowers/plans/2026-12-20-formal-verification-whitepaper-plan.md`
- Reference implementation (ProofLab): `reference/` — quickstart and deliverable map in `reference/README.md`; all measurements in `reference/RESULTS.md`
- Intent artifacts: `reference/verification/intent/pricing-intent.md`, `reference/verification/intent/auth-intent.md`
- Verus contracts + SPOTs: `reference/src/pricing.rs`, `reference/verification/spots/pricing_spots.rs`
- TLA+ model + generated traces: `reference/verification/tla/AuthToken.tla`, `AuthToken.cfg`, `traces.json`, `traces.rs`; extractor `reference/scripts/tla-traces.py`
- Evaluation corpus: `reference/evaluation/defects.json`, `reference/evaluation/checklist.json`, `reference/evaluation/layer-results.json`, `reference/evaluation/README.md`
- Verification receipts and gates: `reference/PR_RECEIPT.md`, `reference/scripts/trust-gate.mjs`, `reference/verification/verified-sources.json`, `.github/workflows/verification.yml`
- Maintainability sensors demo: `reference/scripts/sensors.py`, `reference/scripts/sensors.test.py`, `reference/evaluation/sensors-config.json`, `reference/evaluation/sensor-fixtures/coverage-mutation-gap.json`

### Primary external sources

- GitHub Next — PDD Kit project page (November 2026): https://githubnext.com/projects/pdd-kit/
- GitHub Next / Microsoft Research — `githubnext/pdd-kit` repository (MIT; created December 9, 2026; research prototype): https://github.com/githubnext/pdd-kit
- Anthropic / Addy Osmani — *How the Claude Code team thinks about verification* (November 16, 2026): https://claude.dev/blog/how-the-claude-code-team-thinks-about-verification/
- Anthropic companion posts: *How the Claude Code team does code review* (October 15, 2026), *Using a "chaos loop" to harden the Claude Docs launch* (November 17, 2026), *Our PRs doubled every 45 days* (December 8, 2026): https://claude.dev/blog/solving-code-review-at-anthropic/ · https://claude.dev/blog/chaos-loop-claude-docs-launch/ · https://claude.dev/blog/our-prs-doubled-every-45-days/
- Anthropic — `anthropics/rattle` repository (Apache-2.0; created December 17, 2026; research preview, unmaintained, unaudited): https://github.com/anthropics/rattle/tree/main — including `README.md`, `rattle/docs/THREAT_MODEL.md`, `antt/README.md`, `x86-model/README.md`
- Microsoft Research (Nik Swamy and Shuvendu K. Lahiri) — *Spotting Specification Gaps with Small Proof-Oriented Tests* (April 16, 2026): https://risemsr.github.io/blog/2026-04-16-spotting-specs/
- Birgitta Böckeler (Thoughtworks) — *Maintainability sensors for coding agents* (May 27, 2026): https://martinfowler.com/articles/sensors-for-coding-agents.html
- AWS Cedar verification: https://github.com/cedar-policy/cedar-spec · https://github.com/cedar-policy/cedar
- Rust verification ecosystem: https://github.com/model-checking/kani · https://github.com/model-checking/verify-rust-std · https://github.com/verus-lang/verus · https://github.com/AeneasVerif/aeneas
- Proof assistants and languages: https://github.com/leanprover/lean4 · https://github.com/dafny-lang/dafny · https://github.com/FStarLang/FStar · https://github.com/midspiral/lemmascript · https://github.com/Z3Prover/z3
- Model checking and simulation: https://github.com/tlaplus/tlaplus · https://github.com/apalache-mc/apalache · https://github.com/informalsystems/quint · https://github.com/tigerbeetle/tigerbeetle
- Static analysis, fuzzing, property and mutation testing: https://github.com/facebook/infer · https://github.com/semgrep/semgrep · https://github.com/google/oss-fuzz · https://github.com/HypothesisWorks/hypothesis · https://github.com/dubzzz/fast-check · https://github.com/proptest-rs/proptest · https://github.com/stryker-mutator/stryker-js · https://github.com/sourcefrog/cargo-mutants

*External metrics (GitHub stars/licenses/dates) are drawn from the source index in `docs/verifying-agent-code-at-scale.md`, verified on December 20, 2026. All ProofLab measurements are original results from this build; the seeded defects and checklist items are synthetic demonstration artifacts, not production incident data. Figures are original SVGs drawn for this paper.*
