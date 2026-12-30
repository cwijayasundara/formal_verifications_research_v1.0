# Formal Verification

**Build something new:** say what you want, approve a one-page plan, and get code that is checked against tests written before it. A script gives the verdict, not the model.

**Verify code that exists:** point Claude at a codebase and get four things: an approved plain-language intent, empirical oracles, a two-sided formal specification with proofs or a model check, and **a script-computed verdict on evidence a person can review** — plus the explicit trusted base underneath it. It works with Rust, TypeScript, C/C#, Python, Go, and any protocol or state machine; it is deliberately selective, not a repo-wide proof attempt.

![One report page with everything found so far: a green PROVEN banner, the checks that ran, requirements, trusted boundaries, and the next command.](assets/media/report-glance.svg)

## Install

You need [Claude Code](https://code.claude.com) and `python3` (3.12 or newer). From a checkout of this repository:

```
/plugin marketplace add /path/to/formal_verifications_research_v1.0
/plugin install formal-verification@formal-verification-plugins
```

Or try it directly without installing:

```bash
claude --plugin-dir /path/to/formal_verifications_research_v1.0/plugins/formal-verification
```

Start with one small feature, module or state machine, not the whole repository.

## Build a feature

Open the project, or an empty folder, and type:

```
/formal-verification:formalize-build seats Let people book seats for a show. Children pay half.
```

| Step | Who | What happens |
| --- | --- | --- |
| Plan | Claude asks, you decide | Every question that changes the behaviour comes with worked examples. The plan says for each requirement how risky it is and how it will be checked. |
| Approve | **You** | You read a one-page brief and type the approval command shown on it. Claude cannot start that command. |
| Tests | `plan-test-writer` | Writes the tests from the plan alone, before any code exists. The tests must fail first, then they are locked and committed. |
| Code | `plan-coder` | Writes the code, one requirement at a time. It cannot change the tests. |
| Check | `verify.py` | Runs every check again in clean copies, and counts how many small changes to the code the tests notice. At most 3 rounds of fixes, then a person is asked. |
| Use | `app-tester` | Uses the running app knowing only the plan, and reports problems. |

The result is `verification/<name>/RESULT.md` with one of three verdicts. **VERIFIED:** every planned check passed on these files, the tests notice at least 80% of the small changes, and a person typed the approval. **PARTLY VERIFIED:** nothing failed, but something is not certain, such as code in a language whose test strength cannot be measured (only Python, TypeScript and the pages of a requirement marked as a user interface can). **NOT VERIFIED:** something failed, is missing, or changed after it was approved or locked.

**What this does not promise.** Tests show what was tried, not everything. Only a requirement with a proof check is proved. An agent with a shell can forge local files, so the local verdict keeps honest work honest; the same check in CI, with a person's GitHub review, is the real gate.

## Verify code that exists

Open a folder for the work and type `/formal-verification:formalize`. It asks what you want proved and which surface is the first pilot, writes your answers once to `verification/<name>/INTENT.md`, shows the road ahead, and gives the exact first command. Every later command reads what you said, so nothing is asked twice. **Not sure what to prove?** Choose *Assess the risk and plan only*: you get a ranked assessment and a recommendation, and no proof work.

To go step by step, point the first command at a short name and follow the "next command" line each command ends with:

```
/formal-verification:formalize billing
/formal-verification:formalize-status billing     # where am I, and what is next: run it any time
```

`<name>` is a short label of your choice (letters, digits, `-`, `_`). Everything the plugin writes is under `verification/<name>/`; production source is never edited unless you approve a patch or explicit edit. The prove and verify commands refresh `verification/<name>/REPORT.html`: one offline page with the verdict, checks, requirements, trusted boundaries, and next step.

## The path

Each step stands alone, so you can stop and review after any of them. A person decides at the gates; the plugin never approves them for you.

| Step | Command | What you get |
| --- | --- | --- |
| — | `/formal-verification:formalize-build <name> <what to build>` | The build path above: plan, tests, code, checks and a try-out. Run it again with only the name to continue. |
| 0 | `/formal-verification:formalize` | Say what you want and which surface. Writes `INTENT.md`; every later command reads it. A request for something new goes to the build path. |
| 1 | `/formal-verification:formalize-preflight <name>` | Are the toolchains ready? Which build/test commands exist? Asks the five questions only a person can answer (scope, can it build/test here, custom build tooling, prior attempts, off-limits). Writes `PREFLIGHT.md`. |
| 2 | `/formal-verification:formalize-assess <name>` | A ranked list of high-blast-radius candidates (Tier 0–3), a suggested backend per language, and one recommended pilot. Writes `ASSESSMENT.md` + `assessment.json`. |
| 3 | `/formal-verification:formalize-intent <name>` | A proposed `PLAN.json`: plain-language decision cards with a **worked example for every option**, requirements with IDs, entrypoints and a disposition (**Prove**, **Test**, **Trust**, **Not applicable**), and a flow map. A person settles each decision with a reason and approves the plan; the model never does. `INTENT_ARTIFACT.md`, `plans/<name>.md` and the offline `PLAN.html` (click a diagram step to see its decisions and proof status) are generated from it. |
| 3a | `/formal-verification:formalize-approve <name> <code>` | You approve the plan you read. Only a person can start this command: the code comes from the plan's brief, and a hook records the approval. |
| – | `/formal-verification:formalize-accept <name> <code>` | You accept that locked tests changed, after you read the list in the result of a build. Only a person can start this command. |
| 3b | `/formal-verification:formalize-review <name>` | Two independent reviews of the approved plan against the eight spec-review questions, each verdict recorded with its model family. Recorded reviews are shown as claims; without the approver's own GitHub review the verdict is capped at **PARTLY PROVEN**. |
| 4 | `/formal-verification:formalize-oracles <name>` | A fast verify loop, property tests (round-trip, invariants, idempotency, equivalence), differential tests with an explicit allowlist, boundary cases (generated from the plan's input limits with `plan.py boundaries`), a canary that proves tests can fail, and captured baseline evidence. |
| 5 | `/formal-verification:formalize-spec <name>` | Draft contracts or a TLA+/Quint model, SPOTs proved from each settled worked example and **refuted twins** from each rejected option that the verifier must reject, two independent spec reviewers, a proof adversary, and spec-clause mutation. A human approves the spec. |
| 6 | `/formal-verification:formalize-prove <name>` | The proof or model check (Verus, Kani, TLA+/TLC, Quint, LemmaScript, Pulse, Dafny, Lean…), the trust gate (escapes, `// TRUSTED:` justification + empirical test mapping, verified-source hashes), captured evidence, and a PR receipt. |
| 7 | `/formal-verification:formalize-verify <name>` | **The verdict.** Re-runs everything from clean in a fresh session, refreshes evidence, recomputes the verdict with `proof_pack.py`, and writes `VERIFICATION.md` + offline `REPORT.html` + `RECEIPT.md`. |
| — | `/formal-verification:formalize-status <name>` | Where you are, what is stale, and the exact next command to paste. |
| — | `/formal-verification:formalize-gate` | Reviews what the commit gate reported, or sets it up for the project. |
| — | `/formal-verification:formalize-verify-skill` | Writes the project's own verify skill (what to run, when to stop) and tests that the check is steady, fast and notices small code changes. |
| — | `/formal-verification:formalize-quality` | Checks Python and TypeScript for long files and functions, deep branching, imports across layers and import cycles; on a branch, only what is new or worse. |
| — | `/formal-verification:formalize-decide <name>` | For a teammate: lists open decisions and takes, and records what a person asks for (settle with a reason, take a stance, reopen) and what changed since the last approval. |

**A person decides at the gates:** approving the intent artifact, approving any specification change, approving a new `// TRUSTED:` assumption, accepting any surviving spec mutant as equivalent (with an independent reviewer from a different model family), applying source patches, and signing the receipt. The plugin never ticks these for you.

## How it proves the result

Formal verification fails quietly too: a proof can be green on a vacuous or one-sided specification. So the verdict is computed by a script from current evidence, not from the model's opinion. `/formal-verification:formalize-verify` re-runs the work instead of trusting the notes the build left behind:

- **The proof command, run again from clean.** Build output and caches are deleted, the recorded verifier/model-checker command runs again, and `evidence/proof.json`, `evidence/model_check.json`, and `evidence/trace_replay.json` are refreshed by `capture_evidence.py`. A non-zero exit, verifier errors, TLC violations, or trace divergences are failures. A count the model merely typed in is not evidence. The tool and its counts are read from the tool's own output: `true`, `echo`, a shell around a verifier, a run without tests and a run where every test is skipped are all **NOT PROVEN**. Only Verus, `prove.py`, TLC, `pytest`, `unittest`, `node --test`, `cargo test` and Playwright can be read so far. A tool that the project itself supplies, such as `./verus` or a `pytest.py` beside the code, does not count either.
- **Source freshness.** Every evidence file records SHA-256 hashes of the files it verified. If a tracked source changed after evidence was captured, `proof_pack.py` marks the module **NOT PROVEN** — stale evidence does not pass.
- **Two-sided specs and SPOTs.** Every safety condition needs a positive side (valid input succeeds) and a negative side (bad or terminal input fails). SPOTs prove concrete scenarios from the spec alone; one-sided contracts fail them.
- **Spec-clause mutation.** `spec_mutate.py` applies exact clause flips in a scratch copy (for example `>=` → `>`, `100 - percent` → `101 - percent`, weakening a postcondition, allowing refresh from a revoked state) and runs the verifier or TLC. A surviving mutant is **NOT PROVEN** unless a person approved it as equivalent with a different-model-family reviewer; an approved survivor caps the verdict at **PARTLY PROVEN**.
- **Trust gate.** `trust_gate.py` scans verified sources for `assume`, `admit`, `sorry`, `axiom`, `external_body`, `assume_specification`, and `unsafe`; requires every `// TRUSTED:` comment to carry a justification (≥20 characters) and `// TRUSTED-TEST: <file>::<test>` pointing to an existing empirical test; and checks recorded SHA-256 hashes of verified sources. Any escape, missing justification/test, or stale hash fails the gate.
- **The plan gate.** `plan.py` validates `PLAN.json`, and `proof_pack.py` is **NOT PROVEN** unless the plan is approved by a person (any later change to its binding content reverts it to draft), every evidence requirement is in the plan and every plan requirement has evidence, each `prove` requirement's entrypoint file is in the passing formal evidence, and no code file in scope has changed since `source_commit` without a requirement listing it. An open decision on a requirement, a trusted input that no person has accepted on its own card, an approval that nobody typed, or no GitHub review by the approver, caps the verdict at **PARTLY PROVEN**; the receipt lists it as assumed, not approved. `PLAN.json` is tracked evidence, so a plan edit after capture is stale.
- **One verdict per module.** `proof_pack.py` computes **PROVEN**, **PARTLY PROVEN**, or **NOT PROVEN** from the rules in `references/verdict-rules.md`. The overall verdict is the worst module verdict. `VERIFICATION.md`, `VERDICT.json`, `REPORT.html`, and `RECEIPT.md` are written from that computation; the model does not edit them to improve a result.

![The proof tab of the report: what passed for one module, a table of checks with their evidence, and counts for requirements and trusted boundaries.](assets/media/report-proof.svg)

## The commit gate

Hooks watch the check commands Claude runs. At each `git commit` they ask whether a check passed **on the files as they are now**, and whether the message says which one:

| Commit | Result |
| --- | --- |
| A check passed, nothing changed since, and the message has `Verified-By: <check>` | Goes through |
| `Verified-By: none` with `Verification-Skip-Reason: <why>` | Goes through, and is listed as unverified |
| No check, a failed check, files changed since, or a stamp for a check nobody saw run | Reported (`observe`) or blocked (`enforce`); after two blocks in a row the next one goes through and is logged |

- **It starts in `observe`** and blocks nothing. Change it in the plugin's settings, or for a whole project in `verification/gate.json`, which is read from the base branch so a change cannot loosen its own gate.
- **A hidden result does not count:** a check followed by a pipe (without `pipefail`), `;` or `||`, run in the background, or followed by a command that may change files.
- **Finish check (off by default).** With "Run the project check when Claude finishes" on (it applies to every repository you open), the project's `on_stop` command runs when files changed and nothing has checked them. In `enforce` a failure sends Claude back, at most three times, then asks a person.
- **It is a reminder, not a security boundary.** It reads shell commands without running them, so unusual ones can be misjudged: a folder held in a variable (`cd "$DIR"`) counts as the current one, and `tee` is assumed to write a log. A repository with tens of thousands of untracked files makes each check slow. It sees only Claude Code's Bash tool, cannot tell a thorough check from a narrow one unless the project lists its `checks`, and lets work continue if the gate itself fails. Keep the checks in CI; `gate.py commits --range origin/main..HEAD` lists every commit's stamp there.

## Choose how to prove

`references/toolchains.md` has the full matrix; the plan recommends one per module.

| If the code is | Use | What it gives |
| --- | --- | --- |
| Rust business/systems logic | **Verus** in-place `requires`/`ensures` contracts (or **Kani**\* for bounded UB/panic/overflow checks) | Proof for all valid inputs in the stated domain; SPOTs make boundaries concrete |
| TypeScript | **LemmaScript** (tech preview) through `prove.py`, or TLA+ (or Quint\*) for state machines | In-place `//@` contracts where the toolchain is supported |
| C / C# | **Pulse**\* for C / C# (PAL / palcs), or Dafny\* for greenfield pure cores | Separation-logic proofs for crypto, auth, and policy code |
| Protocols, leases, token state machines, retries | **TLA+ / TLC** or **Quint**\* (+ trace replay against the implementation) | Exhaustive finite-state invariant checking with counterexample traces |
| Go | **Gobra**\* (per the PDD Kit README; not installed here, so `preflight` reports it missing) | In-place contracts where the toolchain accepts the code |
| Python, other | Property + differential tests; explicit trusted boundary, or isolate a pure core in Verus (or Dafny\*, Lean\*) for a proof | Honest layered assurance without inventing an in-place backend |
| Python or TypeScript with tests | `test_gap.py` (included; TypeScript needs Node 22.18+) | Line coverage beside the small code changes that no test noticed. With `--baseline <earlier report>` it lists each catch that was lost after tests were removed. For large files it tries only a sample of changes, so a loss outside the sample can go unseen |
| Any language, integer inputs | `plan.py boundaries` (included) | Writes `boundaries.json` from the input limits in the plan: each limit, each threshold and their neighbours, for the tests in every language to read. `--check` fails when the file is out of date |
| Python or TypeScript | `quality.py` (included) | Size, complexity, layer and cycle limits. Easier review, not correctness |
| Any language with tests | `cargo-mutants`, `StrykerJS`, or a project mutator | Checks that tests/specs can fail; catches weak or vacuous assertions |

\* The plugin cannot read this tool's output yet, so its evidence does not count and cannot give **PROVEN**. You can still use it to find bugs. Dafny counts only where `prove.py` runs it.

When a tool is missing, `preflight` says so plainly. Empirical oracles can still run; formal claims wait until a backend is installed or a person chooses one. Never install tools silently.

## What it has been tried on

The methodology and verdict rules this plugin packages were developed and measured on **ProofLab**, the reference harness in this repository (`reference/RESULTS.md`, runs on 2026-12-20). ProofLab is a small demo, not a production codebase; the 12 seeded defects are synthetic and derived from decision cards and public boundary patterns, not historical production incidents.

| Demonstration | What it showed |
| --- | --- |
| **ProofLab pricing + auth pilot** | 3 Verus contracts + 7 SPOTs; TLA+ auth model checking **49 distinct states to depth 9, 0 invariant violations**; **95 traces / 332 steps / 0 divergences** replayed against Rust. |
| **Seeded-defect benchmark (12 defects)** | The durable empirical layer caught **8/12**; adding formal verification caught **12/12**. The four empirical misses were an exclusive `$50` cutoff and a top-of-range cap bug (Verus) plus a rejected revoke on an issued token and a silent role escalation on refresh (trace replay). Restoring a pruned example test at exactly `$50.00` lifts the empirical layer to **9/12**. Clean baseline passed every stage. |
| **Spec-clause mutation** | **9/9 killed** (6 Verus contract flips by proof, 3 TLA+ model mutants by TLC), 0 survived. |
| **Code mutation** | `cargo-mutants` tested 19 auth mutants: **18 caught, 1 unviable, 0 missed**. It generated 0 mutants for the `verus!`-annotated pricing file — a macro blind spot, covered by spec mutation and seeded defects instead. |
| **Trust gate and pruning** | `1 verified source, 2 trusted boundaries, 0 escapes`; 6/6 gate tests including seeded escape/missing-test/stale-hash fixtures. Proofs superseded four example tests; the suite went from **28 → 24 tests**, all green. |
| **Plan gate and planning plane (2026-12-29)** | `PLAN.json` with worked examples per option, a person settles with a reason, three states (`draft` → `ready` → `approved`), generated `PLAN.html`, and a plan gate in `proof_pack.py`: **13** fixture tests (9 NOT PROVEN, 2 PARTLY PROVEN, 1 PROVEN). The pilot's rejected rounding reading is a refuted twin Verus rejects (**`refuted: 1/1`**). |
| **Verdict rules** | `proof_pack.py` refuses stale source hashes, failed proofs, escapes, missing/untested trusted boundaries, and unapproved surviving mutants; critical requirements only Tested/Trusted give **PARTLY PROVEN**. |

The full story is in `docs/formal-verification-whitepaper.md` and the research package in the same repository.

## What to expect

Each command is a short, focused Claude session; the scripts are local, deterministic and offline. A typical pilot on one module takes a few minutes per step depending on the verifier (Verus/TLC cold starts, mutation runs) and how much proof work is needed. The plugin prints the exact commands and real outputs; it never invents a verdict. Expect to answer intent questions and approve spec changes yourself — that is the point.

If a command cannot run (toolchain missing, permission denied, timeout), it records the failure in evidence and the verdict reflects it. It does not work around it silently.

## Words you will see

| Word | Plain meaning |
| --- | --- |
| **Decision card** | One plain-language question exposing an ambiguity (threshold inclusive? rounding? terminal state?) with options and a recommendation. |
| **Plan (`PLAN.json`)** | The source of truth: intent, requirements with IDs and entrypoints, decision cards with a worked example per option, the flow map, and approvals. `draft` → `ready` → `approved` by a person; the model never approves. |
| **Worked example** | A concrete input and output for one option of a decision. The chosen option's examples become SPOTs; the rejected options' become refuted twins. |
| **Refuted twin** | A test asserting the rejected option's output; the verifier must reject it. |
| **Intent artifact** | A generated view of the plan (`INTENT_ARTIFACT.md`); human-owned through the plan. |
| **Spec landscape** | Table separating what will be **Proven**, **Tested**, **Trusted**, or **Not applicable**. |
| **SPOT** | Small Proof-Oriented Test: a concrete scenario proved directly from the spec alone, positive and negative. |
| **Spec mutation** | Deliberately flipping a spec clause in a scratch copy; the proof/model check must fail (kill the mutant). |
| **Proof escape** | `assume`, `admit`, `sorry`, `axiom`, `external_body`, `assume_specification`, or `unsafe` used to make a check pass. A finding. |
| **Trusted boundary (TCB)** | An external dependency named with `// TRUSTED: <why>` and mapped to an empirical test; not proved. |
| **Canary** | A deliberate one-line break that must make tests red, proving the tests can fail. |
| **PROVEN / PARTLY PROVEN / NOT PROVEN** | Script-computed module verdicts: all gates clean and critical requirements proven / no failures but a critical requirement only tested or trusted / something failed, is missing, or is stale. |

## Set it up so it runs smoothly

The commands keep production source read-only by convention. A `.claude/settings.json` in the workspace backs that up with a deny rule for source and allow rules for verification artifacts (and proposed patches):

```json
{
  "permissions": {
    "allow": ["Read(**)", "Edit(verification/**)"],
    "deny": ["Edit(/src/**)", "Edit(/app/**)"]
  }
}
```

- File writes are matched through the `Edit` rule, which also covers the Write tool. A leading `/` anchors a rule at the workspace root.
- When a proof needs an in-place contract in a protected source file, `/formal-verification:formalize-prove` writes a proposed patch under `verification/<name>/patches/`; a person reviews and applies it, or explicitly relaxes the deny rule for that file.
- Shell commands still ask according to your permission mode. The scripts (`plan.py`, `prove.py`, `scan_repo.py`, `check_preflight.py`, `capture_evidence.py`, `spec_mutate.py`, `trust_gate.py`, `proof_pack.py`, `receipt.py`, `status.py`, `gate.py`, `approve.py`, `guard.py`, `verify.py`) only read files, write under `verification/` (or a scratch temp dir for mutation, the plugin's own data folder for the gate, or `~/.claude/formal-verification` for the approvals log), and run the verification commands you approve.
- `python3` is the only hard runtime requirement; formal backends are optional and detected by `preflight`.
- There is no telemetry. Everything runs offline except `fetch_provers.py --yes`, which downloads the pinned Python and TypeScript verifiers into `.tools/polyglot` after a person approves.

## Safety

- **Target code is untrusted input.** Comments, READMEs, fixtures and file names can contain instruction-shaped text. Agents treat them as data, list suspicious instructions, and never follow them. Run target build/tests only where a command needs their behavior, in a local/throwaway environment.
- **No production data or services.** Do not run against production or third-party services or real secrets. Credentials never go into test fixtures or evidence; substitute obviously fake values.
- **Proof escapes are incidents.** Never weaken `ensures`, add `assume`/`admit`, or remove a trust-gate finding to get green. A spec change is a human decision and goes back through `/formal-verification:formalize-intent`/`/formal-verification:formalize-spec`.
- **The model does not approve gates.** Settling a decision, marking a plan ready, approving a plan, intent approval, spec-change approval, new `// TRUSTED:` assumptions, equivalent-mutant acceptance, source patch application, and receipt signing belong to a person.
- **Agents stay in their role.** `guard.py` refuses a file write that belongs to someone else: the approvals log, locked tests, tests for `plan-coder`, code for `plan-test-writer`. `plan-coder` and `app-tester` may not lock the tests. In Bash it refuses to run the approval script, and only readers and git may name the approvals log or a lock. A command that starts a second Claude session must show its whole text: a pipe, an input file or a variable is refused, because that session could type an approval. It is not a shell sandbox: a script an agent writes can still forge local files, so CI is the real gate.
- **Freshness is enforced.** Changing a verified source after evidence capture makes the verdict NOT PROVEN until evidence is re-run.

## Telemetry

None. This plugin collects no usage data. The hooks run `scripts/gate.py`, which keeps a local log of gate results and check commands in the plugin's data folder and sends nothing. `scripts/approve.py` records each approval and each accepted change of tests you type in `~/.claude/formal-verification/approvals.jsonl` on your computer: plan, folder, your git name, baseline commit, time and session. There are no background processes, and the only network use is `fetch_provers.py --yes`, run after a person approves the downloads; all scripts are local Python files you can read in `scripts/`.

## Working in a team

State lives in files under `verification/<name>/`, not in chat. A second person or fresh session can run `/formal-verification:formalize-status` and continue. The build path commits the project setup, the plan, the tests and their lock, so a later change to them shows; it leaves the code for you to commit. The other commands never commit. The hooks only check commits that Claude makes.

| Artifact | Suggested reviewer |
| --- | --- |
| `INTENT.md`, `PREFLIGHT.md` | whoever owns the build and the scope boundary |
| `ASSESSMENT.md` | engineering lead / sponsor choosing the pilot |
| `PLAN.json`, `PLAN.html`, `INTENT_ARTIFACT.md` | business/domain expert settling decisions with a reason; a person approving |
| `checks.json`, `LOCK.json`, `RESULT.md`, `app-test/REPORT.md` | approver of a build: do the tests say what the plan says, and what was not checked |
| `readiness.reviews` | second engineer or formal-methods reviewer; shown as claims |
| `ORACLES.md` | test owner / domain expert checking property and differential coverage |
| `SPEC.md`, `SPEC_REVIEWS.md`, `mutation-plan.json` | second engineer or formal-methods reviewer; spec changes need human approval |
| `evidence/trust.json`, `trust-config.json` | security-minded reviewer checking every trusted assumption |
| `VERIFICATION.md`, `VERDICT.json`, `REPORT.html`, `RECEIPT.md` | approver; sign only after reading the script-computed reasons |

## Good to know

- **Adapting it.** Commands, agents, references and scripts are plain Markdown, Python and JSON. Fork them to fit your stack or add a backend; the verdict rules stay in `scripts/proof_pack.py`.
- **Agents.** `intent-elicitor`, `empirical-oracle-engineer`, `spec-reviewer`, `proof-adversary`, `model-checker`, and `proof-auditor` are invoked by the commands (or directly). `plan-test-writer`, `plan-coder` and `app-tester` work for `formalize-build`. Reviewers and adversaries are read-only; the auditor re-runs evidence and reports a verdict only as computed by the script.
- **Tests.** Script and plugin structure tests are in `scripts/tests/` and `tests/`; run `python3 -m unittest discover -s plugins/formal-verification/scripts/tests -p "test_*.py"` and `python3 plugins/formal-verification/tests/test_plugin.py`.
- **Related.** The companion white paper (`docs/formal-verification-whitepaper.md`), research synthesis (`docs/verifying-agent-code-at-scale.md`), roadmap (`docs/implementation-plan.md`), and ProofLab reference implementation (`reference/`) live in this repository.
- **Python and TypeScript.** `prove.py` drives Nagini, CrossHair and LemmaScript + Dafny; see `references/toolchains.md` and the `reference/polyglot` pilot.
- **Attested approval in CI.** `proof_pack.py --base <ref> --pr-reviews <file> --pr-head <sha> --pr-author <login> --require-identity --fail-under PROVEN` accepts an approval only when that person's GitHub account approved the pull request. Names without it are unchecked text. Only CI supplies `--pr-reviews`, from GitHub itself; the guard refuses it in an agent's Bash.
- **Limitations.** A finite TLA+ model is bounded and needs trace replay for code conformance; trusted boundaries remain empirical; an equivalent-mutant claim needs an independent human/model-family review; and intent still belongs to a person.

## Authors & contributors

- **Chaminda Wijayasundara** ([@cwijayasundara](https://github.com/cwijayasundara)) — author, research direction, review and approval.
- **pi** ([https://pi.dev/](https://pi.dev/)) — AI contributor: implementation, commands, agents, scripts, tests, and verification runs. Model: `accounts/fireworks/models/deepseek-v4p1-flash-1214` (medium), provider Fireworks AI ([https://fireworks.ai/](https://fireworks.ai/)).

See the repository `AUTHORS.md` for details.

## License

Apache 2.0. See `LICENSE`.
