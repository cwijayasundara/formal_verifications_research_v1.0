---
description: Run two independent reviews of an approved plan against the spec-review questions and record their verdicts
argument-hint: <name>
arguments: name
---

Review the approved plan for `$name` before any spec is written against it. You write `readiness.reviews` entries in `verification/$name/PLAN.json` through `plan.py record-review`; you never edit requirements, decisions, or approvals.

## 1 — Read

Read `verification/$name/PLAN.json`, `PLAN.html`, and the code the requirements name. If the plan is not `approved` (`plan.py --dir "verification/$name" validate` prints the state), stop and point to `/formal-verification:formalize-intent $name`.

## 2 — Two independent reviews

Run two `spec-reviewer` passes (foreground, wait for both), each on a different model family when the harness allows it, and never hand either your conclusions. Each reviewer runs `plan.py validate` itself and answers the eight questions in `references/methodology.md` for every `prove` requirement, backing each finding with a concrete worked example from the plan. Each returns `approve` or `findings` with evidence.

Record each verdict as it is returned, with the reviewer's own model family:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" record-review --reviewer "<reviewer>" --model-family "<family>" --verdict approve|findings --note "<findings or empty>" --by "<person recording>" --role "<role>"
```

If only one model family is available, record both reviews with that family and say so. A recorded review helps the person decide, but it is only typed text: reports show it as claimed and it does not count as independent. Without the approver's own GitHub review of the pull request, the verdict is capped at **PARTLY PROVEN**.

## 3 — Findings

A finding against a requirement or a decision is a person's decision. Never edit the plan to satisfy a reviewer: report the finding and return to `/formal-verification:formalize-intent $name`. A finding against code is noted for `/formal-verification:formalize-oracles $name`.

## 4 — Finish

End with three lines:

- **Reviews:** `<n> approve, <m> findings`, families `<list>`.
- **Open findings:** the IDs still unresolved, or "none".
- **Next command:** `/formal-verification:formalize-oracles $name` when both reviews approve (or back to `/formal-verification:formalize-intent $name`).
