---
description: Rank high-blast-radius modules and recommend a verification backend
argument-hint: <name>
arguments: name
---

Assess the repository for `$name` and recommend what is worth proving. This command reads only; it writes `verification/$name/ASSESSMENT.md` and `verification/$name/assessment.json` through a deterministic script.

## 1 — Run the scanner

From the workspace root:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/scan_repo.py" --root "<workspace>" --name "$name" --out "verification/$name"
```

Read `verification/$name/assessment.json`. The script ranks files by risky-path/content signals into Tier 0–3:

- **Tier 3** — critical/core infrastructure: crypto, consensus, ledgers, compilers, kernels, sandboxes.
- **Tier 2** — high-risk domain logic: auth/permissions/tokens/sessions, billing/pricing/coupons, parsers/serializers, state machines/queues/retries.
- **Tier 1** — standard product logic; automated empirical checks and diff-triggered review.
- **Tier 0** — docs, styling, non-critical glue.

If the scanner finds no candidates, do a short manual pass for the surface in `INTENT.md` and say the keyword scan was inconclusive. Never pretend the scanner saw what it did not.

## 2 — Interpret with the code, not the score alone

For each of the top three candidates, state in one sentence:

1. What failure would hurt most if this module were subtly wrong (money, access, data loss, stuck state)?
2. What oracle can check it: a property test, a differential/legacy comparison, a TLA+ model, or an in-place contract?
3. Which backend fits the language and toolchain present (`${CLAUDE_PLUGIN_ROOT}/references/toolchains.md`):
   - Rust → Verus (in-place) or Kani\* (bounded); TLA+ for protocol state.
   - TypeScript → LemmaScript through `prove.py` (tech preview), or TLA+ (or Quint\*) for state machines.
   - C/C# → Pulse\*; Java → Dafny\* or TLA+; Python → Nagini through `prove.py`; Go → property/differential tests plus an explicit trusted boundary, or isolate a pure core in Verus (or Dafny\*, Lean\*).
   - \* The plugin cannot read this tool's output yet, so its evidence does not count. Say so when you recommend it.
4. What the human must decide (scope slice, boundary values, whether legacy quirks are intended).

If a tool is missing, still name the recommended backend and say it is not installed here; the empirical layer does not wait for it.

## 3 — Recommend one pilot

Choose one module or state machine as the pilot, not the whole repository. Match verification strength to blast radius: Tier 2–3 get formal work; Tier 1 gets empirical oracles and a diff-triggered checklist; Tier 0 gets CI. Write the recommendation and tradeoffs into `ASSESSMENT.md` under `## Recommendation` (append to the script output; keep the script's table intact). Do not edit `assessment.json` by hand.

## 4 — Finish

End with three lines:

- **Recommended pilot:** `<path>` — why, in one sentence.
- **Backend:** `<backend>` (installed here: yes/no).
- **Next command:** `/formal-verification:formalize-intent $name` with a one-line reason.
