---
description: Elicit decision cards, approve the intent artifact, and separate prove/test/trust
argument-hint: <name>
arguments: name
---

Elicit and record the intent for `$name` before any spec or proof work. This is the human gate that prevents vibe verification. You write `verification/$name/INTENT_ARTIFACT.md` and `verification/$name/DECISIONS.json`; you never edit production source.

## 1 — Read the evidence

Read `verification/$name/INTENT.md`, `PREFLIGHT.md`, and `ASSESSMENT.md` if present. Read the chosen pilot's code, tests, and any existing docs. If no assessment exists, run `/formal-verification:formalize-assess $name` first.

Run the specialist agent `intent-elicitor` (foreground and wait) or, if subagents are unavailable, do the analysis yourself. Ask it for plain-language decision cards, not implementation advice.

## 2 — Decision cards (plain language, two-sided)

Produce a small set of cards (usually 3–8) that expose ambiguities a user would recognize. Each card has:

- **ID** (`DC-<AREA>-N`) and a one-line question in the user's terms.
- **Why it matters:** what changes if the answer differs.
- **Options:** 2–3 concrete options with the tradeoff, and your recommended default.
- **Two-sided check:** does the requirement say both what must succeed and what must fail? (For example "only the right password gets a token" must become "the right password always gets a token AND every wrong or revoked credential is rejected.")

Typical areas: inclusive/exclusive thresholds, rounding, ordering of discounts/fees, input bounds, terminal states, role/id immutability, clock/time assumptions, malformed input behavior, whether legacy quirks are intended.

Do not ask what the code or existing docs already answer. Never silently choose an answer for the person.

## 3 — Ask the person

Use AskUserQuestion for the cards that remain open (ask at most four at a time; batch the rest). In a headless run, record the recommended defaults clearly as **unconfirmed** open items; do not claim approval.

Then write:

- `verification/$name/DECISIONS.json`: array of `{id, question, decision, status: "confirmed"|"open", source: "human"|"code"|"recommended", rationale}`. Preserve the person's words for confirmed answers.
- `verification/$name/INTENT_ARTIFACT.md`: plain-language intent; the decision cards; and a **Spec landscape** table with one row per requirement and its disposition: **Prove** (all-input contract/model), **Test** (property/differential/trusted-boundary empirical check), **Trust** (explicit `// TRUSTED:` boundary with empirical test), or **Not applicable**. Also name the out-of-scope items and the trusted inputs (for example a caller-supplied clock).

## 4 — Human approval gate

Ask the person to confirm the intent artifact or correct it. Record approval in `INTENT_ARTIFACT.md` under `## Approval` with name/role and date. **If any decision is unconfirmed or the person has not approved, stop and say so; do not start formal specs or proofs.** A later spec change must come back to this gate.

## 5 — Finish

End with three lines:

- **Intent artifact:** `verification/$name/INTENT_ARTIFACT.md` (approved / awaiting approval).
- **Open decisions:** the IDs still open, or "none".
- **Next command:** `/formal-verification:formalize-oracles $name` (or stay here until approval is given).
