# Planning and Verification Planes — Design Doc

**Date:** 2026-12-29 (revised the same day after a deep dive of the primary sources)
**Status:** approved 2026-12-29 (the rounding decision resolved as the current behaviour)
**Approach chosen in conversation:** 2 of 3 — "artifact + generators". Collaboration model: **asynchronous**: people review and approve files; there is no live multi-user session.

## Intent and why

The premise of this research package is that in an AI SDLC the implementation step is cheap and the bottleneck is planning and review. The verification side of the repo is deep: empirical oracles, Verus/TLA+ proofs, a trust gate, and a verdict computed by a script. The planning side is thin: `/formalize-intent` writes a Markdown file and a `DECISIONS.json` whose entries hold only `status`, `source`, and `rationale`. Nothing checks a plan, nothing renders it, and nothing binds evidence to it.

The repo's own newest measurement points at the same place. The evaluator-agent arm (`reference/scripts/eval-reviewer.py`, uncommitted when this was written) caught 11 of 12 seeded defects. The one miss (P3, rounding) and a false block on *clean* pricing have one cause: the intent artifact says "the discount is rounded down", while the contract, five implementations, a named SPOT and a passing Verus proof all say the discounted *total* is floored. Every gate was green on a spec that contradicts the stated intent. That is the failure this design exists to remove. On 2026-12-29 the author resolved the ambiguity in favour of the current behaviour: the discounted total is floored. The code was right; the intent text was wrong.

The goal is a comprehensive, file-based, offline workflow for both steps — planning and verification — for teams that do not run GitHub Next's Chopin server, and that stays compatible with the upstream tools.

## Deep dive: what each source contributes

Fetched and read on 2026-12-29. Dates and statuses are as published then.

| Source | What it says that changes this design |
| --- | --- |
| **Chopin** (githubnext/chopin `README.md`, `docs/decisions.md`, `docs/implementation-lifecycle.md`, `docs/chat.md`; project page) | Four planning gaps: interactivity, team collaboration, decision ownership, visual explanations. People own the document and every decision; the Planner only proposes. Decisions are records separate from the text, with who/when, a one-sentence *why* (≤ 300 characters), criteria tables marked only by people, history on reopen, and explicit Save by a person. A plan is `draft` or `ready` for one exact revision; any edit reverts it to draft. Open decisions never block a build but are reported as "Assumed, not yet approved". Research can be attached to a decision. |
| **PDD Kit** (project page; `README.md`; skills `pdd-plan`, `pdd-prove`, `create-plan-artifact`, `specreview`, `pdd-ship`) | **It "runs inside Chopin as a planning partner."** Plan states are three, not two: `Status: draft` → `ready to prove` (the plan check passes and two reviewers approve in one round) → the person *explicitly asks* to prove. "Readiness is not permission to prove", "silence isn't approval", "'this makes sense' is comprehension, not confirmation". The plan is "the specification of record": when code disagrees with it, report the disagreement and keep the plan. SPOTs should be written from the intent by someone who has not read the spec; each has a *refuted twin* the verifier must reject. Each entrypoint is proven as itself; a wrapper around a proved core leaves the surrounding code unchecked. An LLM verifier looks for requirements with neither a proof nor a passing check. Languages now include Go (Gobra). |
| **`specreview`** (from Microsoft Research's proof-copilot) | Eight questions for a contract: what it computes, output related to input, every path, what stays the same, preconditions no stronger than the behaviour, call chaining, visibility, and whether each trusted piece is true. Findings are backed by a concrete call: a SPOT, a refuted test, or a wrong implementation that satisfies the contract. |
| **How the Claude Code team thinks about verification** (Addy Osmani, claude.dev, Nov 16, 2026) | Verification loops are what let a team run many agents in parallel. Invest first in E2E tests ("hard to fool"), then property tests (round-trip, invariant, idempotency, equivalence) and differential tests with an approved-diff list. A repo-local `verify` skill boots and drives the real app. A check still failing after three rounds goes to a person. Code owners write their own checks and say why a reviewer is pulled in. A diff-triggered reliability checklist (39 items). Rules are read from the base branch, never the PR. Cheap checks run first. Commit stamps include `none`; new gates start in `observe`. Reviewers are reviewed: reverts, maintainer rejections before merge, a clean control set, and recall tracked separately per stage. Misses become rules after two PRs, three disprover agents and a human. Flaky tests are fixed or deleted with a reason. Rules are pruned. |
| **Maintainability sensors for coding agents** (Birgitta Böckeler, martinfowler.com, May 27, 2026) | Sensors run at three cadences: in the session (type checker, lint with rules for AI shortcomings, dependency rules, tests, incremental mutation, secret scan), in the pipeline, and on a schedule (security review, data-handling review, dependency freshness, modularity review — the last is inferential and worth running more than once). Guidance belongs inside the sensor message; suppressions and threshold raises are visible and reviewable. Coverage is not test effectiveness: a file with 100% statement coverage had 13 surviving mutants. Coupling data alone was too noisy; semantic review found the real problems. Watch for feedback overload and sensor conflicts, and ask which guides sensors can replace. |
| **Spec Kit** (github/spec-kit `README.md`) | Spec-driven development: a constitution once per project, then `/speckit-specify`, `-plan`, `-tasks`, `-implement`, `-converge`, plus clarification, checklists and consistency analysis. Also bug-fixing and idea-assessment processes. All artifacts are natural language. It creates no mathematical specification; PDD Kit is "roughly what Spec Kit is to Spec-Driven Development" for formal methods. |
| **SPOTs** (Swamy and Lahiri, risemsr.github.io, Apr 16, 2026) | Component specs must be two-sided: strong enough for the implementation proof and precise enough for client proofs. A SPOT is a small concrete test proved to always succeed from the spec alone; it also documents the API and shakes out modelling bugs when actually run. Agents writing SPOTs found several gaps in AutoCLRS. |
| **Verus** (verus-lang/verus `README.md`) | Static proof that Rust code satisfies `requires`/`ensures` for all executions, for a subset of Rust, under active development. |
| **Rattle** (anthropics/rattle `README.md`, `rattle/docs/THREAT_MODEL.md`) | Research preview, unmaintained, unaudited. A program that overflows its stack satisfies any contract vacuously, so the program must still be run. A foreign function's contract is an axiom and one false axiom voids everything. Known holes: stale caches, inferred axioms, editing during a build, misleading contracts. The specs and trusted assumptions are what people must still review. |

## Goals

1. **Decisions are records people own**, with a *why*, rejected options, an append-only history, and a named settler. The agent proposes; only a person settles.
2. **Worked examples expose ambiguity before code.** Every option carries concrete input → output examples. The settled option's examples become SPOTs, and each rejected option's examples become **refuted twins** the verifier must reject.
3. **Plans are binding.** Requirements carry IDs, a disposition (Prove / Test / Trust / Not applicable), the entrypoint and files they govern, and the decisions they depend on. A script-computed **plan gate** feeds the existing verdict.
4. **Plans are visual and cannot drift.** `PLAN.html` is generated from the plan file.
5. **Approval is explicit and separate from readiness.** `draft`, `ready`, and `approved` are distinct states with different people's actions behind them.
6. **Async team review has a digest**, and teammates who are not driving the agent can settle decisions and register support or objection.
7. **The mix of empirical and formal techniques is a written routing rule with checkable exit gates, and one coverage matrix shows what each layer uniquely catches.**
8. **Compatibility with upstream PDD Kit**: the generated plan Markdown follows the PDD Kit plan shape, so a team that later installs PDD Kit can run its plan check on it.

## Non-goals

- Real-time multi-user editing, a server, accounts, hosted runners, chat pacing, or MCP (Chopin's live features).
- Mermaid, CDN assets, or any network call in generated pages. Rendering is Python standard library → inline SVG/HTML.
- A decision settled by a model, or an approval recorded without a person asking for it.
- New proof backends; changes to verdict rules other than the plan gate; changes to base-branch `REVIEW.md` or CI gates.
- Runtime-checked contracts for `prover/`. Noted as future work.
- Replacing Chopin or PDD Kit. This is the file-based, async counterpart for teams without a Chopin server.

## Anti-goals (failure even if it technically works)

- A plan format so heavy that teams fill it in after the code is written to satisfy the gate.
- A diagram anyone edits by hand.
- An "approval" an agent can record without a person saying yes. The same limit as the plugin's existing gates; it must be stated wherever it applies.
- Any number in the docs that was not run, or that does not match `reference/RESULTS.md` (REVIEW.md rule 5).

## Constraints

- Plugin scripts: Python 3.9+ standard library only; deterministic output; no timestamps in rendered artifacts (the docs check and CI compare bytes). Dates are stored only when a person settles, takes, or approves.
- Generated HTML escapes all plan text.
- Existing tests stay green and grow: `scripts/tests` (9 now), `tests/test_plugin.py` (8 now; `COMMANDS` and `AGENTS` lists updated), the README §4 docs check.
- `claude plugin validate --strict` when the CLI is present.
- Work on the `planning-plane` branch; nothing merges to `main` without the user's review.

## What is taken from Chopin

Chopin is experimental research software and is a reference for practices, not a dependency.

| Chopin practice | Here | How |
| --- | --- | --- |
| People own the document and every decision | Taken | `plan.py settle/reopen/discard` record actor and role; an agent role cannot settle. |
| Decisions are records, separate from the text, with history | Taken | `history` is append-only; a settled answer is superseded, never overwritten. |
| Choice decisions, criteria marked only by people | Taken (simplified) | Options with a tradeoff; an optional criteria table whose marks are recorded only in a person's settle event. |
| Settling is an explicit person's Save | Taken | Settle is a person-run command or a command the agent runs only after the person answers. |
| A one-sentence *why* per settled decision | Taken | `settled.why`, ≤ 300 characters. |
| Research before settling; "Ask someone" with Supports / Objects | Partly | Codebase evidence on every card; `takes` with `supports` / `objects` by a named person. Web research is out of scope. |
| Option previews (tables, diagrams, snippets) | Taken (tables) | Worked-example tables per option in `PLAN.html`. |
| Draft / Ready bound to an exact revision | Taken | `approvals[].plan_sha256`; any change to the hashed content reverts the plan to draft. |
| Open decisions never block a build; listed as assumed | Adapted | Open decisions cap the verdict at **PARTLY PROVEN** and are listed in the receipt. |
| `record_plan_source` | Taken | `source_commit`, checked against HEAD by the gate. |
| Decisions anchor to passages; a discarded key is never reused | Taken | Decisions anchor to flow nodes; a discarded ID is retired. |
| Verbatim words of a person | Taken | `settled.by`, `takes[].by` stored as given. |
| Live cursors, chat pacing, group turn-taking, hosted builds, MCP | Not taken | Async and file-based. |

## The design

### 1. `verification/<name>/PLAN.json` — the source of truth

Replaces the hand-written `DECISIONS.json`. `INTENT_ARTIFACT.md`, `DECISIONS.json` and the PDD Kit-shaped `plans/<key>.md` become generated views.

```json
{
  "schema": "plan/v1",
  "name": "pricing",
  "source_commit": "<sha or null>",
  "state": "draft",
  "intent": "Plain-language intent.",
  "requirements": [
    {"id": "R1",
     "statement": "A percentage coupon leaves floor(subtotal × (100 − percent) / 100) cents payable.",
     "notes": "Intent wording corrected on 2026-12-29; the earlier text said the discount is rounded down.",
     "critical": true,
     "disposition": "prove",
     "entrypoint": {"file": "reference/src/pricing.rs", "symbol": "apply_coupon"},
     "files": ["reference/src/pricing.rs", "reference/verification/spots/pricing_spots.rs"],
     "decisions": ["DC-PRICING-2"],
     "evidence": "Verus ensures on apply_coupon; SPOT S-ROUND-1; refuted twin RT-ROUND-1"}
  ],
  "decisions": [
    {"id": "DC-PRICING-2",
     "question": "When a percentage coupon does not divide evenly, what is rounded and which way?",
     "why_it_matters": "At subtotal 101 and 10% the two readings charge different totals.",
     "origin": "agent",
     "status": "settled",
     "anchor": {"node": "apply_coupon"},
     "basis": [{"file": "reference/src/pricing.rs", "symbol": "apply_coupon"}],
     "options": [
       {"id": "a", "label": "Round the discount down",
        "examples": [{"input": {"subtotal": 101, "percent": 10}, "output": {"discount": 10, "payable": 91}}]},
       {"id": "b", "label": "Floor the discounted total",
        "examples": [{"input": {"subtotal": 101, "percent": 10}, "output": {"discount": 11, "payable": 90}}]}
     ],
     "criteria": ["matches stated intent", "migration"],
     "settled": {"option": "b", "by": "Chaminda Wijayasundara", "role": "author",
                 "on": "2026-12-29", "why": "Keep the shipped, proved behaviour; the intent wording is corrected to match it."},
     "takes": [],
     "history": [{"event": "opened", "by": "intent-elicitor", "role": "agent", "on": "2026-12-29"}]}
  ],
  "flow": {
    "nodes": [
      {"id": "subtotal", "kind": "input", "label": "Subtotal (cents)"},
      {"id": "apply_coupon", "kind": "step", "label": "apply_coupon"},
      {"id": "parse", "kind": "trusted", "label": "parse_coupon_percent (TRUSTED)"}
    ],
    "edges": [{"from": "subtotal", "to": "apply_coupon"}]
  },
  "out_of_scope": ["latency", "side channels"],
  "trusted_inputs": ["caller-supplied clock"],
  "readiness": {"plan_check": null, "reviews": []},
  "approvals": []
}
```

Rules `plan.py validate` enforces (exit 1 with JSON findings):

- IDs are unique; a discarded decision's ID is retired; every requirement, decision and anchor reference resolves.
- Every option has at least one worked example. Every settled decision has `option`, `by`, `role`, `on`, `why` (≤ 300 characters), and its history. A settled decision whose `role` is `agent` is invalid.
- Two-sidedness: a requirement that rejects anything has one example that succeeds and one that is rejected, or a finding.
- **Ambiguity check:** two options of one decision whose examples give the same output for the same input are a finding ("indistinguishable on their examples").
- A question cannot change without an `edited` history event.
- Deterministic ordering: arrays render in file order; the script sorts only where it writes.

**Plan hash scope** (my call): `plan_sha256` covers `intent`, `requirements`, `flow`, `out_of_scope`, `trusted_inputs`, and each decision's `id`, `question`, `options`, `anchor`, `status`, `settled`. It excludes `takes`, `history` and `readiness`, so a teammate's take or a review verdict does not revert an approved plan. Settling or reopening a decision changes the hash and reverts the plan to draft until it is approved again, as Chopin does when a settled answer folds back into the document.

### 2. Three states, three actions

| State | Entered by | What it means |
| --- | --- | --- |
| `draft` | Default; or any change to hashed content after `approved` | Being written. Nothing may be proved against it. |
| `ready` | A person runs `mark-ready` after `validate` passes with no findings | The plan is complete enough to ask for approval. Not permission to prove. |
| `approved` | A person runs `approve` with the plan hash | Proof and evidence capture may start. "Silence isn't approval": a model may ask, never approve. |

`convert-to-draft` is a person's hold that an agent cannot lift. The gate reports which of these happened when it refuses.

### 3. `scripts/plan.py`

| Subcommand | What it does |
| --- | --- |
| `validate` | The rules in §1. |
| `render` | Writes `INTENT_ARTIFACT.md` (intent, decision cards with option tables, spec landscape, approvals) and `DECISIONS.json` (compatible shape). |
| `export-pdd` | Writes `plans/<key>.md` in the PDD Kit plan shape: first line `Status: draft | ready to prove`, Summary, Entrypoints with `### Formal Spec`, invariants as `<details>` folds, Gherkin scenarios tagged `@test @spot_<name>` or `@test @refuted_<name>`, `## Decisions` with `**Answer:**`, Glossary, Trusted Computing Base. Links point at source lines at `source_commit` when it is set. |
| `html` | Writes `PLAN.html`. |
| `settle`, `reopen`, `discard` | Append history; refuse an agent role, a changed question, and an unsaved state. |
| `take` | Adds a `supports` / `objects` take by a named person. |
| `mark-ready`, `approve`, `convert-to-draft` | Append an approval event with the plan hash. `approve` refuses a plan with findings. `convert-to-draft` refuses an agent role. |
| `record-review` | Appends a reviewer verdict `{reviewer, model_family, verdict, on, findings}` to `readiness.reviews`. |
| `diff --since approved` | Markdown digest of everything changed since the last approval, for a PR description. |
| `gate` | Emits the plan-gate result for `proof_pack.py`. |

### 4. `PLAN.html`

One offline file, no scripts or external assets. A flow map in inline SVG: `input`, `step` and `output` nodes in columns, `external` and `trusted` nodes in a dashed box. Each decision is a badge on its anchored node that opens a `<details>` card with the question, an example table per option, the settled answer with its *why*, takes, and history. The header shows the state, who approved it and when, readiness findings, and open decisions. Below the map: the spec landscape table, and "Assumed, not yet approved" for open decisions.

### 5. The plan gate

`proof_pack.py` gains a plan gate. New **NOT PROVEN** conditions:

- `PLAN.json` is missing or `validate` reports findings.
- The plan is not effectively approved: no `approved` event, the current plan hash differs from the hash in the latest approval, or a later `draft` event exists.
- Traceability: an evidence requirement ID is not in the plan; a plan requirement with a disposition other than `not_applicable` has no evidence requirement; or a requirement's `entrypoint.file` is absent from the passing formal evidence's `source_hashes` (the entrypoint was not proved as itself).
- An unplanned change: a file in the evidence `source_hashes`, other than `PLAN.json`, is listed by no requirement (my call: one explicit list beats a guessed notion of "production file").
- `source_commit` is set and differs from HEAD.

New **PARTLY PROVEN** conditions (no NOT PROVEN failure):

- An open or reopened decision is attached to a requirement. It is listed in the receipt as assumed, not approved.
- `readiness.reviews` does not hold two approving verdicts from different model families. A plan without independent review can be at most partly proved, as upstream PDD Kit's "the plan is then not reviewed".

Freshness: `capture_evidence.py` adds `PLAN.json` to its default tracked files, so an edit after capture is stale evidence (existing rule 5). `VERDICT.json`, `VERIFICATION.md`, `REPORT.html` and `RECEIPT.md` gain a **Plan** section: state, approver, open decisions, review status, traceability result.

Compatibility: a module without `PLAN.json` is **NOT PROVEN**. The plugin moves to 1.1.0 and the CHANGELOG says so. The end-to-end fixture gets a plan.

### 6. Commands and agents

- `formalize-intent`: the elicitor proposes `PLAN.json` with options and worked examples, flow nodes from the code it read, and `entrypoint` per requirement. It settles nothing. The person settles, marks ready, and approves. The command then runs `render`, `export-pdd` and `html`.
- `formalize-review <name>` (new): runs two `spec-reviewer` passes that use the eight `specreview` questions and the worked examples, each running `validate` itself and recording a verdict with its model family. Without two different families it records the plan as not independently reviewed.
- `formalize-spec`: each settled example becomes a SPOT proved from the spec alone; each rejected option's example for the same input becomes a **refuted twin** the verifier must reject. A SPOT that proves a different output than the example is an intent or spec bug for the person. The command never edits an example to match the code.
- `formalize-oracles`, `formalize-prove`, `formalize-verify`: evidence requirement IDs, entrypoints and files come from the plan; evidence is captured only for an `approved` plan.
- `formalize-decide <name>` (new): lists open decisions and takes; runs `settle`, `reopen`, `take` and `diff`; never edits requirements, code or approvals.
- `formalize-status`: reports state, what changed since approval, and review status.
- `intent-elicitor` agent: adds worked examples to its card format and is told never to settle. `spec-reviewer` agent: the `specreview` questions, read-only.

### 7. The routing rule and what "predictable" means

Per requirement, by disposition and blast radius, the minimum layer set and its exit gates:

| Requirement kind | Empirical layers | Formal layers | Exit gates for "predictable" |
| --- | --- | --- | --- |
| Tier 0–1 feature or glue | `verify` skill (real app, < 2 min), E2E flow, lint and typecheck | None | Evidence fresh; verification stamp not `none`, or a stated reason |
| Tier 2 pure decision logic (pricing, policy, permissions) | Property tests (round-trip, invariant, idempotency, equivalence), differential test against the previous implementation with an approved-diff list, diff-scoped mutation | In-place contract on the entrypoint, SPOTs and refuted twins from worked examples, spec-clause mutation | Plan `approved`; zero escapes; every spec mutant killed or approved with a cross-family review; no open decision on the requirement; code mutation score reported with survivors visible |
| Tier 2–3 state machine or protocol | Deterministic simulation with injected faults, replay from a seed, trace replay against the implementation | TLA+/Quint model with trace replay | Model check with zero violations; zero replay divergences; replay covers the entrypoint's traces |
| Parser or external boundary | Fuzzing, property tests, an empirical test per `// TRUSTED:` clause | A trusted contract the proof relies on | Every trusted piece named, justified and tested; TCB count not growing relative to verified code |
| Anything a person must judge (messages, screens, speed) | E2E and human review | None | Listed `not_applicable` in the plan |

Cross-cutting practices from the Claude Code team and Böckeler: cheap checks first; a failing check goes to a person after three rounds; rules live on the base branch; new gates start in `observe`; sensors run in the session, in the pipeline and on a schedule, with guidance inside the message and visible suppressions; mutation testing is the effectiveness check for AI-written tests; reviewers are reviewed against reverts and a clean control; misses become rules after two PRs; rules and tests are pruned.

And, from Rattle: a proof is run, not only checked. Empirical layers stay mandatory under every formal layer.

### 8. Coverage matrix

`reference/scripts/coverage-matrix.py` reads `evaluation/layer-results.json`, the scenario results and the evaluator grading, and writes one Markdown table: defect × layer (local tests, property/differential, formal proof or model check, simulation or exhaustive, evaluator agent), marking each defect that exactly one layer catches. Deterministic, with a unit test. It depends on the evaluator arm's grading code, which is uncommitted work by the user, so this task waits for that commit.

### 9. Pilot on ProofLab, and what the rounding decision changes

The author's decision on 2026-12-29: **keep the current behaviour.** A percentage coupon leaves `floor(subtotal × (100 − percent) / 100)` cents payable, so at subtotal 101 and 10% the customer pays 90.

The code, the Verus contract, the Python and TypeScript implementations, the two `prover/` examples and the SPOT `spot_coupon_floor_rounding_101_at_10_percent_is_90` already say this and do not change. What changes is the intent text in `reference/verification/intent/pricing-intent.md`, which says "the discount is rounded down to whole cents". It is corrected to state the decided behaviour, with the decision recorded. The paper gains its clearest case of "a green proof on a spec that contradicts the stated intent", resolved by a person, not by an agent.

The pilot:

1. Write `PLAN.json` for `pricing` and `auth` in `reference/verification/plan/<name>/` with worked examples on every decision (my call on location: beside the intent artifacts it succeeds, with no top-level `verification/` directory; `plan.py` takes `--dir` and the plugin commands pass `verification/<name>`).
2. Settle `DC-PRICING-2` as option *b* with its *why*, record a take from the intent text as overruled, and mark the plan `approved`.
3. Add the refuted twin for the rejected reading (the verifier must reject 91 at subtotal 101, 10%). No production code, contract or existing SPOT changes.
4. Correct the intent wording and re-run every gate to show nothing moved: `bash reference/scripts/ci-local.sh`, the prover suite, and the plugin tests. Numbers are recorded in `reference/RESULTS.md` only if they were run.
5. Plan-gate tests with seeded fixtures, each with its expected verdict: plan missing; findings; draft; ready but not approved; edited after approval; decision settled by an agent; unplanned file change; unknown requirement ID; entrypoint file not in the proof evidence; open decision on a requirement (**PARTLY PROVEN**); single review family (**PARTLY PROVEN**); clean approved plan (**PROVEN** when the other gates pass).
6. **Evaluator re-run** (approved by the user): re-run `eval-reviewer.py` with the worked-example intent to see whether P3 and the clean-pricing false block change. It calls a paid model and is not deterministic, so it stays out of CI; its result is recorded with its run date and model names, or not at all if it does not run.

### 10. Documentation

- White paper: a section "The planning plane: making plans binding" (Chopin and PDD Kit's integration, the three states, worked examples and refuted twins, the plan gate, the routing rule, the coverage matrix) and a corrected account of Spec Kit and of PDD Kit's languages. The limitations section gains the async-collaboration limit, the agent-approval limit, and is reconciled with the evaluator arm once that work is committed. The rounding example is told as it happened: ambiguous intent, green proof, a person's decision, corrected wording.
- New figure `docs/figures/fig-07-planning-plane.svg`; `fig-06` unchanged.
- Interactive guide: one exhibit on `DC-PRICING-2` showing both readings with the worked example, following the single-file, no-dependency pattern.
- Plugin `README.md`, `CHANGELOG.md` (1.1.0), `references/methodology.md`, `references/toolchains.md` (Go via Gobra, per the PDD Kit README), `references/templates.md`, `skills/formal-verification/SKILL.md`; root `README.md` measured-results block, with only numbers that were run.

## Approaches considered

1. **Document only.** Cheapest, but nothing becomes binding; a plan that contradicts the intent would still pass every gate, which is exactly the measured failure.
2. **Artifact + generators (chosen).** A structured plan, generated views, a plan gate, worked examples with refuted twins, three states, independent review recorded in evidence, and a measured pilot. It gives planning the same script-computed check that verification has and fits the plugin's file-based, offline principles. Cost: a schema, one script, verdict additions, fixture updates, the verified-code change in §9, and the break that a module without a plan is NOT PROVEN.
3. **A multi-user planning workbench.** Chopin already is one, and PDD Kit already runs inside it. Rebuilding a server would be a product, not a research extension, and the user chose async collaboration.

## Left to the builder

- SVG layout constants and the visual style of `PLAN.html` (match the report and the guide; readable at 10–20 nodes).
- Exact wording of command steps, as long as person-only gates stay person-only.
- Test organisation inside `scripts/tests/test_scripts.py` and `tests/test_plugin.py`.
- How the export names Gherkin scenarios and tags, as long as it follows the PDD Kit plan shape; the export is not validated by `pdd-kit tool plan check` unless PDD Kit is installed, and the docs say so.

## Resolved in conversation

- **The rounding decision.** Resolved on 2026-12-29 as the current behaviour (§9). The earlier answer, "round the discount down", was withdrawn by the author in the same conversation; the design records only the final decision.
