# Formal Verification Methodology

This plugin implements the intent-first, layered verification workflow described in the companion white paper (`docs/formal-verification-whitepaper.md` in the ProofLab repository) and the PDD Kit / Claude Code verification practices it synthesizes.

## The problem

Agents can write code and its tests faster than a human can read them. Four failures follow:

1. **Plans aren't binding.** A design doc does not constrain generated code.
2. **Tests check what was built.** Agent-written tests share the implementation's blind spots.
3. **Line-by-line review doesn't scale.**
4. **Vibe verification.** A proof or checkmark can be green on a vacuous or one-sided spec.

## The layered answer

| Layer | Question it answers | Evidence |
| --- | --- | --- |
| Intent | What must be true, in plain language? | Decision cards, intent artifact, spec landscape, human approval |
| Empirical | What happens on real flows and generated inputs? | Verify loop, property tests, differential oracle, mutation, trusted-boundary tests |
| Formal | Does every valid input satisfy the spec? | In-place contracts (Verus/Pulse/LemmaScript/Dafny), TLA+/Quint model check, SPOTs, spec-clause mutation |
| Trust boundary | What remains unproved? | `// TRUSTED:` justification + mapped empirical test, escape scan, verified-source hash |
| Evidence | Can a person review the claim? | `proof_pack.py` verdict, `VERIFICATION.md`, `REPORT.html`, PR receipt |

## Seven non-negotiables

1. **Intent before proof.** A proof of the wrong spec is worse than no proof.
2. **Two-sided specs.** Require both "good input succeeds" and "bad input fails". Write SPOTs for both sides.
3. **Mutate the spec.** If flipping a clause leaves the proof green, the clause does not constrain behavior. Never hide a survivor; an equivalent-mutant claim needs a human approver and an independent reviewer from a different model family.
4. **Name and test the trusted base.** Every external assumption gets a `// TRUSTED:` justification and an empirical test. Proof escapes (`assume`, `admit`, `sorry`, `axiom`, `external_body`, `assume_specification`, `unsafe`) are failures unless explicitly vendored into a reviewed allowlist.
5. **Match strength to blast radius.** Auth, billing, permissions, parsers and state machines justify formal work; UI and glue stay empirical. Tier 2–3 only.
6. **Keep proofs anchored to running systems.** Trace replay, trusted-boundary tests, E2E flows and runtime execution remain mandatory even when a proof passes.
7. **A script computes the verdict.** The model produces code, specs and explanations; `proof_pack.py` reads current evidence and names one verdict per module. Humans own intent, spec-change approval, trusted assumptions, equivalent mutants, and signing the receipt.

## Verdict meanings

- **PROVEN:** all gates clean; every critical requirement is Proven; non-critical requirements may be Proven, Tested (with passing oracle evidence), Trusted (explicit boundary with test), or Not applicable; spec mutation has no unapproved survivors; no proof escapes; evidence is fresh.
- **PARTLY PROVEN:** no failed gate, but one or more critical requirements are only Tested or Trusted, or a human accepted an equivalent mutant.
- **NOT PROVEN:** something failed, is missing, or is stale: proof/model check failed, violations/divergences, escapes, untested trusted boundary, unapproved survivor, missing requirements, or source changed after evidence was recorded.

Exact rules are in `verdict-rules.md` and implemented in `scripts/proof_pack.py`.

## The eight spec-review questions

For every `prove` requirement's contract, ask: does it state what the function computes; does it relate the output to the input; does it cover every path (errors, empty cases, refusal); does it say what stays the same; is the precondition no stronger than the behaviour; can calls be chained; is the postcondition visible and usable by callers; and is every trusted piece true at its boundaries? Back each finding with a concrete call: a SPOT the contract does not imply, a refuted test the verifier accepts, or a wrong implementation the contract admits.

## Which layers each requirement needs

Per requirement, by disposition and blast radius: the minimum empirical and formal layers, and the exit gates that make "predictable" checkable.

| Requirement kind | Empirical layers | Formal layers | Exit gates |
| --- | --- | --- | --- |
| Tier 0–1 feature or glue | `verify` skill (real app, under 2 minutes), E2E flow, lint and typecheck | None | Evidence fresh; verification stamp not `none`, or a stated reason |
| Tier 2 pure decision logic (pricing, policy, permissions) | Property tests (round-trip, invariant, idempotency, equivalence), differential test against the previous implementation with an approved-diff list, diff-scoped mutation | In-place contract on the entrypoint, SPOTs and refuted twins from the worked examples, spec-clause mutation | Plan `approved`; zero escapes; every spec mutant killed or approved with a cross-family review; no open decision on the requirement; code mutation score reported with survivors visible |
| Tier 2–3 state machine or protocol | Deterministic simulation with injected faults, replay from a seed, trace replay against the implementation | TLA+/Quint model with trace replay | Model check with zero violations; zero replay divergences; replay covers the entrypoint's traces |
| Parser or external boundary | Fuzzing, property tests, an empirical test per `// TRUSTED:` clause | A trusted contract the proof relies on | Every trusted piece named, justified and tested; TCB count not growing relative to verified code |
| Anything a person must judge (messages, screens, speed) | E2E and human review | None | Listed `not_applicable` in the plan |

Cross-cutting practices: cheap checks run first; a check still failing after three rounds goes to a person; rules live on the base branch, never in the change they judge; new gates start in `observe` mode; sensors run in the session, in the pipeline and on a schedule, with guidance inside the message and visible suppressions; mutation testing is the effectiveness check for agent-written tests; agent-written tests follow the test-quality rules in `commands/formalize-oracles.md`; reviewers are reviewed against reverts and a clean control set; misses become rules after two PRs; rules and tests are pruned. A proof is run, not only checked: the empirical layers stay mandatory under every formal layer.

