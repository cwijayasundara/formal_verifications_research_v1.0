---
description: Propose a plan with worked-example decision cards; a person settles decisions, marks it ready, and approves it
argument-hint: <name>
arguments: name
---

Propose the plan for `$name` before any spec or proof work. This is the human gate that prevents vibe verification. You write `verification/$name/PLAN.json` and its generated views; you never edit production source, and you never settle a decision, mark the plan ready, or approve it.

## 1 — Read the evidence

Read `verification/$name/INTENT.md`, `PREFLIGHT.md`, and `ASSESSMENT.md` if present. Read the chosen pilot's code, tests, and any existing docs. If no assessment exists, run `/formal-verification:formalize-assess $name` first.

Run the specialist agent `intent-elicitor` (foreground and wait) or, if subagents are unavailable, do the analysis yourself. Ask it for plain-language decision cards with worked examples, not implementation advice.

## 2 — Propose `PLAN.json`

Write `verification/$name/PLAN.json` (`schema: "plan/v1"`, validated by `plan.py validate`):

- **Intent** in plain language.
- **Requirements:** stable IDs (`R1`, `R2`, …), statement, `critical`, disposition (`prove`, `test`, `trust`, `not_applicable`), `entrypoint` (`file` and `symbol`; the function the proof covers as itself), `files` the requirement governs, the decisions it depends on, and the evidence that will back it.
- **Input limits:** on each requirement whose function takes integers, declare `inputs` for that function: `{"<name>": {"min": int, "max": int, "at": [int]}}`, each key optional. `min` and `max` are the accepted range; put in `at` every threshold the function compares against (for example `{"total_after_discount_cents": {"min": 0, "at": [5000]}}`). `plan.py validate` warns about a `prove` requirement without them.
- **Decisions** (`DC-<AREA>-N`): the question, why it matters, and 2–3 options. **Every option carries at least one worked example**: concrete `input` and `output` values (for example `{subtotal: 101, percent: 10} → {payable: 90}`). Two options that give the same output for the same input are indistinguishable; `plan.py validate` reports them. Every decision has `status: "open"` and an `opened` history event carrying the question.
- **Flow:** nodes (`input`, `step`, `output`, `external`, `trusted`) and edges, taken from the code you read. Each decision anchors to the node it governs. In `PLAN.html` a reader clicks a step to see its decisions, the requirements that cite them and their proof status. Give a node `requirements` or `trust` (lists of ids) when the requirements or trusted inputs behind it are not found through its decisions; ids that do not exist fail `validate`.
- For a Python or TypeScript entrypoint, give each decision a `binding`: `{"file", "symbol", "args": [input keys in call order], "result": output key}`, or a list of them, one per language. It ties the worked examples to the real function, so they are run and proved.
- `recommended`: the option you would choose. `source_commit`: the current commit, so later unplanned changes are found. Optional `scope`: globs of code this plan governs.
- Optional `diagrams`: `{id, kind, title, nodes, edges}` with kind `flow`, `state`, `sequence`, `data` or `deployment`. Add one when it explains the plan better than text. Its nodes become clickable when they list `requirements` or `trust`.
- `out_of_scope`, `trusted_inputs` (one assumption per entry, `<id>: why it holds`; each gets its own card to accept or reject), and empty `readiness` and `approvals` lists.

Then run:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" validate
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" render
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" export-pdd
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" html
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" boundaries
```

`render` writes `INTENT_ARTIFACT.md` and `DECISIONS.json`; `export-pdd` writes `plans/<name>.md` in the PDD Kit plan shape; `html` writes `PLAN.html`, the offline flow map with the decision cards. `boundaries` writes `boundaries.json`, the accepted and refused cases that follow from the input limits, for tests to read; `boundaries --check` fails when it is missing or out of date. Do not edit these views or that file by hand.

## 3 — Ask the person to settle

Offer `PLAN.html` first: the person opens it, picks options, gives reasons, supports or objects, comments and approves, then downloads `plan-responses.json`. Apply that file only when the person tells you to:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" apply --responses "<path to plan-responses.json>"
```

All answers are applied or none, and a file made from an older version of the plan is refused. Never write or edit that file yourself.

Or ask in the conversation: show the open decisions with their worked-example tables and ask which option is right for each. Ask at most four at a time. Then run, for each answer the person gives, the exact command they named:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" --dir "verification/$name" settle --decision DC-AREA-1 --option a --why "<the person's one-sentence reason>" --by "<person's name>" --role "<their role>"
```

The `--why` is required (at most 300 characters) and keeps the person's words. If nobody answers, the decision stays `open`: the plugin treats it as assumed, not approved, and the verdict is capped at **PARTLY PROVEN**. You never run `settle` with an answer the person did not give.

## 4 — Ready, then approved

Ask the person to read the plan and type this themselves:

```text
/formal-verification:formalize-approve $name <code>
```

The code is the first 8 characters of the plan's hash, shown on the brief, so they approve the version they read. A hook records `ready` and `approved`. You cannot start this command, schedule it, or run `plan.py mark-ready` or `approve`: a guard refuses. An approval inside `plan-responses.json` counts as a claim, so the person still types this command.

`draft` → `ready` → `approved` are three separate states. Readiness means the plan validates; it is not permission to prove. Any change to the plan's binding content after approval (a settled decision, a requirement) reverts it to `draft` until a person approves it again. **Do not start oracles, a spec, or a proof until `plan.py` reports `state: "approved"`.**

## 5 — Finish

End with three lines:

- **Plan:** `verification/$name/PLAN.json` (draft / ready / approved) and its views `INTENT_ARTIFACT.md`, `PLAN.html`, `plans/<name>.md`.
- **Open decisions:** the IDs still open, or "none".
- **Next command:** `/formal-verification:formalize-review $name` once the plan is approved (or stay here until it is).
