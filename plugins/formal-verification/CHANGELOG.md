# Changelog

Each release gets a new number in `.claude-plugin/plugin.json`; Claude Code only offers an update when that number changes.

## 2.0.0

- **`formalize-build` builds a feature from a plan you approve.** Claude asks about every question that changes the behaviour. After your approval one agent writes the tests from the plan alone, a second writes the code, and a third uses the running app knowing only the plan. `formalize` sends requests for something new there, and `formalize-status` shows where a build is.
- **Plans for a build** (`"profile": "build"`) state for each requirement its risk, its kinds of checks and examples. Anything with several users or with time names its actors, actions, invariants and bounds. `plan.py brief` prints the page to read before approving.
- **`verify.py`** locks the tests before the code exists, after seeing them fail, and later runs every check again in clean copies. It says VERIFIED, PARTLY VERIFIED or NOT VERIFIED. Tests that notice fewer than 80% of small code changes are not enough.
- **Only a person approves.** You type `/formal-verification:formalize-approve <name> <code>` with the code from the brief, and a hook records it. `guard.py` keeps each agent to its own files and reports a locked test that changed. It is not a shell sandbox: CI is the real gate.
- **Evidence comes from real tool output.** A command that checked nothing, such as `true`, a run without tests or a run with only skipped tests, is NOT PROVEN.
- **Fixed.** Tests on a copy of the project could load the original code and miss a change. A time limit now stops every child process.
- **Breaking.** PROVEN needs the approver's GitHub review, and an approval that nobody typed caps the verdict at PARTLY PROVEN. Trace replay counts only beside a passing model check. A TLC model needs an invariant or a property. Tools whose output the plugin cannot read no longer count. Python 3.12 or later is needed.

## 1.7.0

- **Input limits in the plan.** A requirement can declare `inputs`: the minimum, maximum and thresholds of each integer input. `plan.py boundaries` writes `boundaries.json` with every limit, every threshold and their neighbours, and marks the values that must be refused. Tests in every language can read it. `--check` fails when the file is missing or out of date. More than 1000 cases for one requirement is an error, never a silent sample. `validate` warns about a `prove` requirement without limits.
- **Approvers see the limits.** `PLAN.html`, `INTENT_ARTIFACT.md`, the exported plan and `plan.py diff` show them. Limits are part of what a person approves, so adding or changing them needs a new approval. Plans without limits keep their approval.
- **Proof that a removed test cost nothing.** `test_gap.py --baseline <earlier report>` prints a `LOST` line and exits 1 for each small code change that used to be caught and now survives, and for each line or file that no test runs any more. It exits 2 when the two runs cannot be compared, for example because the source changed or the report is from an older version. It covers Python and TypeScript. Above `--max-mutants` changes in a file it tries a sample, so a loss outside the sample can go unseen.
- **Five test-quality rules** in `formalize-oracles` and the `empirical-oracle-engineer` agent. Among them: an oracle must not call the code it checks, a mock must say what it leaves out, and a test is removed only with proof that nothing is lost.

## 1.6.0

- **Clickable diagrams.** Click a step in `PLAN.html` to see its decisions, the requirements that rest on them and whether each is proven or tested. Steps with nothing linked say so. Diagram nodes can name `requirements` and `trust` ids. It works by keyboard and needs no script.
- **Proof status in the plan page.** `proof_pack.py` refreshes an existing `PLAN.html`. When the page is generated, the status counts only if the plan and the checked files are unchanged since the verdict; otherwise it reads "out of date". Verdicts from older versions read "out of date" until `proof_pack.py` runs again.

## 1.5.0

- **`formalize-quality`** and `quality.py` check Python and TypeScript for long files and functions, too many arguments, deep branching, imports across layers and import cycles. Each finding says how to fix it. `--since` fails only on what is new or worse, exceptions need a reason and stay visible, and `--history` shows trends.
- `test_gap.py` records which test command measured each file.

## 1.4.0

- **One card for each trusted input.** `PLAN.html` shows every assumption separately, and a person accepts or rejects each one (`plan.py sign-trust`, or `apply`). A missing sign-off or a rejection caps the verdict at PARTLY PROVEN. A sign-off counts only for the wording it was given for, and does not change the plan's approval.
- **`formalize-verify-skill`** writes a project's own verify skill. `verify_skill.py` tests it: complete, passes every time, fast, changes no tracked files, and notices small code changes.
- **`test_gap.py`** measures line coverage and unnoticed code changes for Python and TypeScript, using the project's own tests.

## 1.3.0

- **A commit gate.** Hooks record which checks passed and on which files, and report (`observe`, the default) or block (`enforce`) a commit that no passing check covers or whose message does not say how it was verified. Two blocks in a row, then an escape that is logged. Projects set it in `verification/gate.json`, read from the base branch.
- **A finish check (opt-in).** Runs the project's own check when Claude finishes with unchecked changes; at most three rounds before a person is asked.
- **`formalize-gate`** reviews the gate's log and sets it up. `gate.py commits` lists how each commit was verified.

## 1.2.0

- **Python and TypeScript proofs.** `prove.py` proves planned entrypoints with Nagini or LemmaScript + Dafny, or searches for counterexamples with CrossHair; runs each worked example on the code and proves it from the contract; checks that rejected options are refuted; and mutates function bodies. `fetch_provers.py` installs pinned verifiers after a person approves.
- **Named assumptions.** Termination, imports, JavaScript numbers and Python types are reported by id and cap the verdict until `trusted_inputs` names them.
- **An interactive plan page.** `PLAN.html` takes answers, reasons, objections, comments and approval offline; `plan.py apply` records them all or none. New diagram kinds: state, sequence, data, deployment. Generated views that exist are rewritten after every event, so none shows an older state.
- **A plan gate that binds.** Now refused: unplanned files that no evidence tracks, a `not_applicable` critical proof, a swapped statement, approvers not in `approvers.json`, `tested` without a captured run, and moving `source_commit` without a new approval. Now capped at PARTLY PROVEN: unanswered objections, open comments, reviewer findings and reviews of older content.
- **Identity.** `proof_pack.py` can require the approver's own GitHub review, and `--fail-under` sets the exit code.
- **Fixed.** A time limit now also stops grandchildren of a captured command, which could hang forever.
- **Breaking.** `source_commit` is the baseline for unplanned changes and no longer has to match the listed files. Existing plans need `approvers.json`, a fresh approval and fresh reviews to be PROVEN again.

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
