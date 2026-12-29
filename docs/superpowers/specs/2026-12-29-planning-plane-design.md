# Planning Plane — Design Doc

**Date:** 2026-12-29
**Status:** awaiting approval
**Approach chosen in conversation:** 2 of 3 — "artifact + generators": extend the existing plugin and docs with a structured plan artifact, generated views, and a plan gate. Collaboration model: **asynchronous** (people review and approve a file; no live multi-user session).

## Intent and why

The premise of this research package is that in an AI SDLC the implementation step is cheap and the bottleneck is planning and review. The verification side (empirical oracles, Verus/TLA+ proofs, trust gate, script-computed verdict) is deep. The planning side is thin: `/formalize-intent` writes a Markdown file and a `DECISIONS.json` whose entries hold only `status`, `source`, and `rationale`. Nothing checks a plan, nothing renders it, and nobody owns a decision beyond a free-text line.

The repo's own newest measurement points at the same place. The evaluator-agent arm (`reference/scripts/eval-reviewer.py`, uncommitted at the time of writing) caught 11 of 12 seeded defects; the one miss (P3, rounding) and a false block on *clean* pricing share one cause: the intent artifact says "the discount is rounded down" while the contract floors the discounted *total*. The defect was in the planning artifact, not the code.

GitHub Next's Chopin (githubnext/chopin, research prototype) names the four gaps and demonstrates practices for each. This design adopts the practices that fit a file-based, offline, async workflow, and deliberately leaves out the rest.

## Goals

1. **Decisions are records people own.** Every decision card records who opened it, who settled it and when, a one-sentence *why*, the rejected options, and an append-only history. Reopening keeps the old answer. The agent proposes; only a person settles.
2. **Worked examples expose ambiguity before code.** Every option of a decision carries concrete input → output examples. The settled option's examples become the SPOTs the spec must prove; a mismatch is routed to the person, never patched.
3. **Plans are binding.** Requirements carry stable IDs, a disposition (Prove / Test / Trust / Not applicable), the files they govern, and the decisions they depend on. A script-computed **plan gate** feeds the existing verdict: an unapproved or edited-after-approval plan, an unplanned change, or an open decision on a critical requirement cannot be **PROVEN**.
4. **Plans are visual and cannot drift.** An offline single-file `PLAN.html` is generated from the plan: a data-flow map with decision cards anchored to the nodes they govern. The picture is a view of the artifact, never a separately maintained diagram.
5. **Async team review has a digest.** A generated Markdown intent artifact (reviewable as a diff) and a "what changed since the last approval" digest for a PR description.
6. **The mix of empirical and formal techniques is stated as a decision rule and measured in one table.** A routing rule per requirement type, and a defect × layer coverage matrix merged from the benchmarks already in the repo.

## Non-goals

- Real-time multi-user editing, a server, accounts, or a hosted runner pool (Chopin's live features). State stays in files under `verification/<name>/`.
- Mermaid, CDN assets, or any network call in the generated page. Rendering is Python stdlib → inline SVG/HTML.
- Automatic settling of decisions by a model, including "the model agreed in chat".
- Changing proof backends, verdict rules other than adding the plan gate, or ProofLab verified sources (the pilot may change an *intent decision*, which is the user's call — see Open questions).
- Runtime-checked contracts for the `prover/` (one contract, several checkers). Noted as future work; not designed here.
- Changing the base-branch `REVIEW.md` rules or CI gates.

## Anti-goals (failure even if it technically works)

- A plan schema so heavy that teams fill it in after the code is written to satisfy the gate.
- A diagram that is prettier than it is faithful, or that anyone edits by hand.
- An "approval" that an agent can record without a person saying yes (same limit as the plugin's existing gates; must be stated, not hidden).
- Any measurement in the docs that was not run, or that does not match `reference/RESULTS.md` (REVIEW.md rule 5).

## Constraints

- Plugin scripts: Python 3.9+ standard library only, deterministic output, no timestamps in rendered artifacts (the repo's docs check and CI rely on stable bytes). History and approval timestamps are recorded only when a person settles/approves.
- Generated HTML escapes all plan text; no plan string is ever emitted as markup.
- Existing tests must stay green: `python3 -m unittest discover -s plugins/formal-verification/scripts/tests` (9 tests, to grow), `python3 plugins/formal-verification/tests/test_plugin.py` (8 tests, `COMMANDS`/`AGENTS` lists updated), docs check in README §4.
- `claude plugin validate --strict` if the CLI is present.
- Work happens on a feature branch; nothing is merged to `main` without the user's review.

## What Chopin does, and what this design takes

Source: `githubnext/chopin` `README.md`, `docs/decisions.md`, `docs/implementation-lifecycle.md`, `docs/chat.md` (fetched 2026-12-29). Chopin is experimental research software; it is a reference for practices, not a dependency.

| Chopin practice | Taken here | How |
| --- | --- | --- |
| "People own the document and every decision." The Planner only proposes edits. | Yes | `plan.py settle/reopen/discard` record an actor and role. A decision whose `settled.by_role` is an agent is invalid. |
| Decisions are records separate from the document; "later edits cannot change what the team decided"; reopened decisions keep history; the question's original words never change. | Yes | `history` is append-only; `validate` rejects a changed question without an `edited` event; settled answers are never overwritten, only superseded. |
| Choice decisions with options, and a criteria table marked Yes / Partly / No by people only ("The Planner never sets the cell marks"). | Yes (simplified) | Options with a tradeoff and an optional criteria table; marks recorded only in a person's settle event. |
| Settling is an explicit Save by a person: "Drafts, Planner suggestions, and agreement in Chat never settle a decision alone." | Yes | Settle is a person-run command; the model is instructed to ask and then stop. |
| Each settled decision has a one-sentence **why** (≤ 300 characters) that the Planner may draft but never overwrite. | Yes | `settled.why`, length-checked; an agent-drafted why is a proposal until the person saves it. |
| Research before settling: web research, codebase investigation, "Ask someone" with Supports / Objects takes. | Partly | Codebase evidence is already required on cards (`file:line`). A `takes` list (`supports` / `objects`, named person) on open decisions gives async teammates a voice. Web research is out of scope. |
| Option previews can hold diagrams, tables, and code snippets. | Yes (tables and examples) | Worked-example tables per option render in `PLAN.html`. |
| Draft / Ready mark bound to an exact revision: any edit reverts to draft; a person's "Convert to draft" hold cannot be overridden by an agent. | Yes | `state` plus `approvals[].plan_sha256`. `gate` recomputes the plan hash: any byte changed after the last Ready approval is treated as draft. |
| Builds are blocked by unresolved comments and unfinished investigations; open decisions never block a build but are listed as "Assumed, not yet approved". | Adapted to verdicts | Missing evidence blocks **PROVEN**; open decisions cap the verdict at **PARTLY PROVEN** and are listed in the receipt as assumed, not approved. |
| `record_plan_source`: a build uses the exact commit the plan recorded. | Yes | `source_commit`, checked against the working tree by `gate`. |
| Anchoring: decisions attach to passages; a card is never recreated with a discarded key. | Yes | Decisions anchor to flow nodes; a discarded decision's ID cannot be reused. |
| Stable links and exact source quotes ("never shows a generated label as the words of a person"). | Yes | `settled.by` words are stored verbatim; renders quote them. |
| Live cursors, chat pacing, group turn-taking, hosted builds, MCP. | No | Non-goal: async, file-based. |

## The design

### 1. `verification/<name>/PLAN.json` (source of truth)

Replaces hand-written `DECISIONS.json`. `INTENT_ARTIFACT.md` and `DECISIONS.json` become **generated views**, so the readable artifact always matches the structured one.

```json
{
  "schema": "plan/v1",
  "name": "pricing",
  "source_commit": "<sha or null>",
  "state": "draft",
  "intent": "Plain-language intent, one or more paragraphs.",
  "requirements": [
    {
      "id": "R2",
      "statement": "Shipping is free exactly when the discounted total is at least 5000 cents.",
      "critical": true,
      "disposition": "prove",
      "decisions": ["DC-PRICING-1"],
      "files": ["reference/src/pricing.rs"],
      "evidence": "Verus ensures on shipping_fee; SPOTs S2, S3"
    }
  ],
  "decisions": [
    {
      "id": "DC-PRICING-2",
      "question": "When a percentage coupon does not divide evenly, what is rounded and which way?",
      "why_it_matters": "At subtotal 101 and 10% the two readings charge different totals.",
      "origin": "agent",
      "status": "open",
      "anchor": {"node": "apply_coupon"},
      "options": [
        {"id": "a", "label": "Round the discount down", "tradeoff": "Customer never pays more than the exact discount.",
         "examples": [{"input": {"subtotal": 101, "percent": 10}, "output": {"discount": 10, "total": 91}}]},
        {"id": "b", "label": "Floor the discounted total", "tradeoff": "Matches the current contract.",
         "examples": [{"input": {"subtotal": 101, "percent": 10}, "output": {"discount": 11, "total": 90}}]}
      ],
      "criteria": ["blast radius", "migration"],
      "settled": null,
      "takes": [],
      "history": [{"event": "opened", "by": "intent-elicitor", role": "agent", "on": "2026-12-29"}]
    }
  ],
  "flow": {
    "nodes": [
      {"id": "subtotal", "kind": "input", "label": "Subtotal (cents)"},
      {"id": "apply_coupon", "kind": "step", "label": "apply_coupon"},
      {"id": "discounted", "kind": "output", "label": "Discounted total"},
      {"id": "parse", "kind": "trusted", "label": "parse_coupon_percent (TRUSTED)"}
    ],
    "edges": [{"from": "subtotal", "to": "apply_coupon", "label": ""}]
  },
  "out_of_scope": ["latency", "side channels"],
  "trusted_inputs": ["caller-supplied clock"],
  "approvals": []
}
```

Rules enforced by `plan.py validate`:

- IDs are unique; a discarded decision's ID cannot be reused; requirement and anchor references resolve.
- `state` is `draft` or `ready`. `approvals` is append-only; each entry has `event` (`ready` / `draft`), `by`, `role`, `on`, `plan_sha256`.
- Every option has at least one worked example. Every settled decision records the chosen option, `by`, `role`, `on`, `why` (≤ 300 characters), and keeps `history`.
- A decision settled by a role of `agent` is invalid.
- Two-sidedness: a settled decision must have at least one example that succeeds and, where the requirement rejects anything, one that is rejected. One-sided settled decisions are reported as a finding, not silently passed.
- **Ambiguity check:** two options of an open decision whose examples give the same output for the same input are reported ("options are indistinguishable on their examples"); a settled decision whose examples agree with a *rejected* option's examples on every shared input is a finding.
- Deterministic ordering: arrays are rendered in file order; the script sorts only where it writes.
- **Plan hash scope.** The `plan_sha256` in an approval covers `intent`, `requirements`, `flow`, `out_of_scope`, `trusted_inputs`, and for each decision its `id`, `question`, `options`, `anchor`, `status`, and `settled`. It excludes `takes` and `history`, so a teammate adding a take does not revert an approved plan. Settling or reopening a decision does change the hash and therefore reverts the plan to draft until a person marks it ready again (my call: the binding content changed, and it mirrors Chopin folding a settled answer back into the document). The gate's message says which happened.

### 2. `scripts/plan.py`

Standard library only. Subcommands:

| Subcommand | What it does |
| --- | --- |
| `validate` | The rules above. Exit 1 with findings; JSON output. |
| `render` | Writes `INTENT_ARTIFACT.md` (intent, decision cards with options and worked examples, spec landscape from `requirements.disposition`, approvals) and `DECISIONS.json` (compatible shape: `id, question, decision, status, source, rationale`). |
| `html` | Writes `PLAN.html`. |
| `settle <DC> --option <id> --by "Name" --role "role" --why "..."` | Appends a settled answer and history event. Refuses an unsaved draft-by-agent, a changed question, and an agent role. |
| `reopen <DC> --by ... --role ...` | Moves the settled answer to history; status `reopened`. |
| `discard <DC> --by ... --role ...` | Status `discarded`; ID retired. |
| `take <DC> --by ... --supports\|--objects --note "..."` | Adds an async teammate's take. |
| `mark-ready` / `convert-to-draft` | Appends an approval event with the current plan hash. `convert-to-draft` by a person cannot be overridden by an agent instruction (the command refuses `--role agent` for it). |
| `diff --since ready` | Markdown digest of changes since the last `ready` approval: added/changed requirements, settled, reopened, and discarded decisions, takes. For PR descriptions. |
| `gate` | Emits the plan-gate result consumed by `proof_pack.py` (below). |

### 3. `PLAN.html`

One offline file, no scripts and no external assets. Layout: a flow map in inline SVG with columns left to right — `input`, `step`, `output`, with `external` / `trusted` nodes in a dashed box beneath. Edges are arrows with labels. Each decision is a badge on its anchored node; clicking a node opens a `<details>` card with the question, options as worked-example tables, the settled answer and its *why*, and the history. A header states the plan state (`draft` / `ready`), who approved it and when, and the count of open decisions. Below the map: the spec landscape table and "Assumed, not yet approved" for open decisions on requirements.

All plan text is HTML-escaped. Byte output is deterministic for the same `PLAN.json`.

### 4. The plan gate and verdict changes

`proof_pack.py` gains a plan gate. New **NOT PROVEN** conditions:

- `PLAN.json` is missing or fails `validate`.
- The plan is not effectively ready: no `ready` approval, or the current plan hash differs from the hash in the latest `ready` approval (any edit after approval reverts the plan to draft), or a later `draft` event exists.
- Traceability fails: an evidence requirement ID is not in the plan (an unplanned requirement), or a plan requirement with disposition other than `not_applicable` has no evidence requirement.
- An unplanned change: a file recorded in the evidence `source_hashes` that lies under a verified module but is listed by no plan requirement.
- `source_commit` is set and differs from the working tree's HEAD.

The unplanned-change check covers every file in the evidence `source_hashes` other than `PLAN.json`; a requirement's `files` therefore lists the spec, model, and test artifacts it depends on as well as production sources (my call: one explicit list beats a guessed notion of "production file").

New **PARTLY PROVEN** condition (no NOT PROVEN failure):

- An open or reopened decision is attached to a requirement. The receipt lists these under "Assumed, not yet approved".

Freshness: `capture_evidence.py` adds `verification/<name>/PLAN.json` to its default tracked files, so editing the plan after evidence was captured is stale evidence (existing rule 5). `VERDICT.json`, `VERIFICATION.md`, `REPORT.html` and `RECEIPT.md` show a **Plan** section: state, approver, open decisions, traceability result.

Backward compatibility: none for modules without `PLAN.json` — they are **NOT PROVEN** until a plan exists. The plugin version moves to 1.1.0 and the CHANGELOG says so. The end-to-end fixture in `tests/test_plugin.py` gets a plan.

### 5. Command and agent changes

- `formalize-intent`: the elicitor proposes `PLAN.json` (decisions with options and worked examples, flow nodes from the code it read). The person settles decisions with `plan.py`, marks the plan ready, and the command then runs `render` and `html`. The command stops if any decision is settled by the model.
- `formalize-spec`: every worked example of a settled decision becomes a SPOT or a property-test case. A SPOT that cannot be proved from the spec, or that proves a different output than the example, is an **intent or spec bug for the person**; the command must not edit the example to match the code.
- `formalize-oracles`, `formalize-prove`, `formalize-verify`: use requirement IDs and `files` from the plan; evidence `requirements.json` IDs must match the plan.
- New command `formalize-decide <name>`: for a teammate who is not driving the agent. Lists open decisions and takes, runs `plan.py settle/reopen/take/diff`, and never edits requirements or code.
- `formalize-status`: reports plan state and what changed since the last approval.
- `intent-elicitor` agent: adds worked examples to its card format and is told never to settle.

### 6. Routing rule and coverage matrix (docs + one script)

- **Routing rule** in the paper and `references/methodology.md`: for each requirement, the minimum layer set by disposition and blast radius. Tier 2 pure decision logic: proof or model check + property tests + spec mutation. State machines: TLA+/Quint + trace replay + DST. Parsers and external boundaries: trusted annotation + fuzz + property tests. Tier 0–1: verify loop + diff-triggered review. Each row names the exit gate that makes "predictable" checkable: disposition evidence fresh, zero escapes, 100% of spec-clause mutants killed (or approved equivalents), no open decision on a critical requirement, receipt signed by a person.
- **Coverage matrix**: `reference/scripts/coverage-matrix.py` reads `evaluation/layer-results.json`, the scenario results, and the evaluator grading, and writes one Markdown table: defect × layer (local tests, property/differential, formal proof or model check, simulation/exhaustive, evaluator agent), marking defects that exactly one layer catches. Deterministic, with a unit test. It depends on the evaluator arm's grading code, which is uncommitted work by the user; this task waits for it.

### 7. Pilot and measurement on ProofLab

1. Write `PLAN.json` for `pricing` and `auth` under `reference/verification/plan/<name>/PLAN.json`, with worked examples on every decision and a flow map from the existing modules. `plan.py` takes an explicit `--dir`; the plugin commands pass `verification/<name>`, so the pilot and the plugin share one script (my call on location: it keeps the pilot beside the intent artifacts it succeeds, without adding a top-level `verification/` directory to the repo).
2. Show the ambiguity mechanism on `DC-PRICING-2`: the two readings differ at subtotal 101, 10% (pay 91 vs pay 90). Record the user's answer as a settled decision with a *why*.
3. Prove the settled worked examples as SPOTs. A mismatch between the settled example and the existing contract is reported to the user as a decision to change the contract or the intent; it is never resolved by the agent.
4. Plan-gate tests with seeded fixtures, each expected to give the stated verdict: plan missing; plan in draft; plan edited after `ready`; decision settled by an agent; unplanned file change; unknown requirement ID; open decision on a critical requirement (**PARTLY PROVEN**); clean plan (**PROVEN** where the other gates pass).
5. Optional, at the user's cost: re-run `eval-reviewer.py` with the worked-example intent to see whether P3 and the clean-pricing false block change. It calls a paid model and is not deterministic, so it is not in CI and no number is claimed unless it is run.
6. Record every measured number in `reference/RESULTS.md` before any doc cites it.

### 8. Documentation

- White paper: a new section "The planning plane: making plans binding" (Chopin practices, what was taken and why, the evaluator finding, the plan gate, the routing rule, the coverage matrix). The limitations section gains the async-collaboration limit and the agent-approval limit, and is reconciled with the evaluator arm once that work is committed.
- New figure `docs/figures/fig-07-planning-plane.svg`; `fig-06` is left unchanged.
- Interactive guide: one new exhibit — the `DC-PRICING-2` two readings with the worked example — following the existing single-file, no-dependency pattern.
- Plugin `README.md`, `CHANGELOG.md` (1.1.0), `references/methodology.md`, `references/templates.md`, `skills/formal-verification/SKILL.md`, root `README.md` measured-results block (only numbers that were run).

## Approaches considered

1. **Document only.** A planning chapter, a guide exhibit, a methodology reference. Cheapest, but nothing becomes binding: the measured failure (an ambiguous intent artifact passing every gate) would still pass.
2. **Artifact + generators (chosen).** A structured plan, generated readable and visual views, a plan gate in the existing verdict, worked-example decision cards, and a measured pilot. It reuses the plugin's file-based, offline, script-computed-verdict principles and gives planning the same kind of check that verification already has. Cost: schema, one script, verdict-rule additions, fixture updates, and the honest break that modules without a plan become NOT PROVEN.
3. **A multi-user planning workbench.** A live collaborative web app. It would deliver Chopin's interactivity most directly, but it is a product rather than a research extension, conflicts with the no-server, state-in-files design, and the user chose async collaboration.

## What is left to the builder

- Exact SVG layout constants and the visual style of `PLAN.html` (match the existing report and guide; keep it readable at 10–20 nodes).
- The precise wording of command steps, as long as the person-only gates stay person-only.
- Test organization inside `scripts/tests/test_scripts.py` and `tests/test_plugin.py`.
- Where the routing rule lives in `references/methodology.md`.

## Open questions for the user (theirs)

1. **`DC-PRICING-2`.** Which reading is the intended one: round the *discount* down (subtotal 101 at 10% → discount 10, pay 91), or floor the discounted *total* (discount 11, pay 90)? The current contract implements the second; the intent text says the first. The answer decides whether the pilot changes the contract or the intent wording, and it is recorded as the first settled decision with a *why*.
2. **Evaluator re-run.** Whether to spend paid model calls on step 7.5. Default if unanswered: not run; no number claimed.
