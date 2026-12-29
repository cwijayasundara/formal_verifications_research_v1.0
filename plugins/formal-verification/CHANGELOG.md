# Changelog

Each release gets a new number in `.claude-plugin/plugin.json`; Claude Code only offers an update when that number changes.

## 1.1.0

- **The plan is the artifact.** `verification/<name>/PLAN.json` (`plan/v1`) holds intent, requirements (IDs, entrypoints, files, disposition), decision cards with a worked example for every option, the flow map, and approvals. `INTENT_ARTIFACT.md`, `DECISIONS.json`, `plans/<name>.md` (PDD Kit plan shape) and `PLAN.html` (offline flow map) are generated from it by `scripts/plan.py`.
- **Three states, person-only actions.** `draft` → `ready` → `approved` through `plan.py mark-ready` and `plan.py approve`; `settle`, `reopen`, `discard`, `take`, `record-review`, `convert-to-draft`, `diff`. A recorded role of `agent` cannot settle, approve or convert; any change to the binding content after approval reverts the plan to draft.
- **Worked examples and refuted twins.** `formalize-spec` proves each settled example as a SPOT and each rejected option's example as a refuted twin the verifier must reject.
- **The plan gate.** `proof_pack.py` is **NOT PROVEN** without an approved, validated plan with traced requirements, proved entrypoints, no unplanned file change and a matching `source_commit`; **PARTLY PROVEN** with an open decision on a requirement or fewer than two approving model families. `PLAN.json` is tracked evidence, so a plan edit after capture is stale.
- **New commands.** `formalize-review` and `formalize-decide`.
- **Breaking.** A module without `PLAN.json` is NOT PROVEN.
- **References.** `methodology.md` gains the eight spec-review questions and the routing rule "Which layers each requirement needs"; `toolchains.md` lists Go via Gobra.

## 1.0.0

- **A front door.** `/formal-verification:formalize` asks what you want proved, records the goal in `verification/<name>/INTENT.md`, shows the road, and gives the exact first command.
- **Intent before proof.** `formalize-intent` elicits plain-language decision cards, writes an approved intent artifact and spec landscape, and flags one-sided or ambiguous requirements before any proof work.
- **Empirical oracles first.** `formalize-oracles` builds the verify loop, property tests, differential allowlist, and mutation baseline so formal verification starts from a working reality check.
- **Two-sided specs and SPOTs.** `formalize-spec` drafts in-place contracts or a TLA+ model, small proof-oriented tests (SPOTs), spec-clause mutation, and independent reviewer/adversary passes. Spec changes go back to a human.
- **Proof and trusted base.** `formalize-prove` runs Verus/Kani/TLA+/TLC or the target toolchain, scans for proof escapes, requires every `// TRUSTED:` boundary to carry a justification and empirical test, and records verified-source hashes.
- **Script-computed verdict.** `formalize-verify` re-runs evidence and calls `scripts/proof_pack.py`, which gives each module one verdict from current evidence: **PROVEN**, **PARTLY PROVEN**, or **NOT PROVEN**, with an offline `REPORT.html`.
- **Receipts for humans.** `formalize-prove` / `formalize-verify` generate a PR receipt with Proven/Tested/Trusted/Not applicable rows, spec mutation score, escape count, and new trusted assumptions. `formalize-status` shows progress and the next command.
- **No telemetry.** The plugin makes no network calls and collects no usage data.
