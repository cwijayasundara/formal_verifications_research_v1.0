---
description: Write a two-sided specification, SPOTs, and spec-clause mutation plan; reviewers and humans approve it
argument-hint: <name>
arguments: name
---

Write the formal specification for `$name` from the approved intent artifact, then try to break the specification before proving anything. This command writes `verification/$name/SPEC.md`, `verification/$name/mutation-plan.json`, review notes, and evidence; it never weakens `ensures` clauses or adds `assume`/`admit` to make a check pass.

## 1 — Read intent and draft the specification

Read `verification/$name/INTENT_ARTIFACT.md`, `DECISIONS.json`, `ORACLES.md`, and `ASSESSMENT.md`. If the intent is not approved, stop and point to `/formal-verification:formalize-intent $name`.

Use `${CLAUDE_PLUGIN_ROOT}/references/templates.md` and `toolchains.md`. Draft:

- **Requirements:** IDs (`R1`, `R2`, ...), plain statement, module, criticality (P0/true when wrong would defeat the module's purpose), disposition (`prove`, `test`, `trust`, `not applicable`), and the evidence that will back it.
- **Contracts or model:** language-appropriate in-place contracts (`requires`/`ensures` for Verus/Pulse/Dafny/LemmaScript) or a finite TLA+/Quint model with named actions and invariants.
- **Two-sided checks:** every safety condition has a positive side (good input must succeed/be usable) and a negative side (bad input/terminal state must fail). Include concrete boundaries.
- **SPOTs (Small Proof-Oriented Tests):** concrete scenarios proved directly from the spec alone, positive and negative. Examples: `shipping_fee(5000) == 0`, `shipping_fee(4999) == 500`, `order_total(5000, 10) == 5000`, a right password always succeeds, a revoked token never is usable.
- **Spec landscape:** what will be proved, what remains tested, what is trusted (explicit `// TRUSTED:` boundary with an empirical test), and what is out of scope.

Write `verification/$name/SPEC.md`. Do not implement proofs here beyond the spec/contracts and SPOTs needed to test the spec.

## 2 — Independent review and adversarial check

Run two independent `spec-reviewer` agents (foreground, wait both) on the draft spec, intent artifact, and SPOTs. They are read-only and look for vacuity, one-sided postconditions, missing boundaries, untested trusted assumptions, and spec drift from intent. If subagents are unavailable, do two separate read-only review passes yourself and say so in `SPEC_REVIEWS.md`. Record every finding and its resolution.

Then run the `proof-adversary` agent (or a separate adversarial pass) to propose concrete inputs where a proof could pass while the intent fails. A **spec bug is a human decision**: stop and ask the person to approve a changed requirement; never silently edit the spec or weaken a clause. Record any changed decision back in `INTENT_ARTIFACT.md` with human approval.

## 3 — Spec-clause mutation

Write `verification/$name/mutation-plan.json` using the schema in `${CLAUDE_PLUGIN_ROOT}/references/templates.md`: a verifier command plus exact clause/site edits (`find` must match exactly once) that should make the proof or model check fail (flip `>=` to `>`, change `100 - percent` to `101 - percent`, remove a precondition, weaken `==` to `<=`, allow refresh from a terminal state, change a role).

Run:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/spec_mutate.py" \
  --workspace "<workspace>" \
  --plan "verification/$name/mutation-plan.json" \
  --out "verification/$name/evidence/spec_mutation.json"
```

Every mutant is killed, survived, or unviable; survivors are reported, never hidden. If a survivor is claimed "equivalent" (no observable behavior change), it needs a human approver and an independent reviewer from a different model family; record that only from the person in `verification/$name/approved_equivalents.json` with `id`, `approved_by`, `reviewer_model_family`, and `reason`. The model never approves its own equivalent mutant. Re-run mutation after any spec fix.

## 4 — Human approval gate

Show the person the spec landscape, the reviewers' findings, the spec mutation score, and any surviving mutant. Ask them to approve the spec for proving or request changes. Record approval in `SPEC.md` under `## Approval`. Do not proceed to proof if the spec is unapproved or a critical decision is open.

## 5 — Finish

End with three lines:

- **Spec:** `verification/$name/SPEC.md` (approved / awaiting approval).
- **Spec mutation:** killed/total, survivors (with whether each is approved).
- **Next command:** `/formal-verification:formalize-prove $name` (only after approval).
