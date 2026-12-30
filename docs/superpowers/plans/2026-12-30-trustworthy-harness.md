# Trustworthy Harness Implementation Plan (steps 1 to 3)

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. Steps use checkbox syntax.

**Goal:** A person gives Claude Code a feature request; the plugin plans it, builds it, checks it, and says honestly whether to trust it.

**Architecture:** A new path beside the existing formal one. `runners.py` runs known tools and reads their real output. `verify.py` reruns every check in a clean copy and computes the verdict in one process, so no evidence file is trusted. `approve.py` and `guard.py` are hooks: only a command typed by a person approves a plan, and each agent role may write only its own files. `/formalize-build` ties them together.

**Tech Stack:** Python 3 standard library, Claude Code plugin commands, agents and hooks.

**Why:** On 2026-12-30 an independent evaluation got `PROVEN` for code that was plainly wrong, using `capture_evidence.py --kind proof -- true`, a `grep` as the mutation check, a self-recorded approval and two invented reviewers. It also found no step that generates code. Owner-approved plan: harness first, sample apps only to test it.

## Global Constraints

- All work is in `plugins/formal-verification`. Do not touch `reference/` except a file that a changed plugin interface breaks. No new tests for the sample app.
- Standard library only. Python 3.12 or later. No network. No installs.
- `PLAN.json` stays `plan/v1`. New keys are optional and enter `plan_hash` only when present, so existing approvals keep their hash. Every existing plugin test keeps passing unless this plan says the behaviour changes.
- New tests: `plugins/formal-verification/scripts/tests/test_<module>.py`, `unittest`. The full suite is `python3 -m unittest discover -s plugins/formal-verification/scripts/tests -p "test_*.py"` and then `python3 plugins/formal-verification/tests/test_plugin.py`. "Run every plugin test file" means this. (`test_scripts.py` calls `unittest.main()` halfway down, so running it directly misses most of it; Task 1 moves that call to the end.) Tests that need a missing tool use a recorded sample of its real output; never skip.
- Fail closed: anything a script cannot read, recognise or run is a failure with a plain reason, never a pass.
- Messages a person sees are short plain English and say what to do next.
- Never run: `npm test`, `npm run e2e`, `npm run eval`, `verify-ts.sh`, `test-gap.sh`, `eval-layers.py`, `eval-reviewer.py`, `ci-local.sh`. Never open `~/.prooflab`.
- Honest limits: an agent with a shell can forge local files, so documents say the local verdict keeps honest work honest and CI is the real gate.

## Shared vocabulary

- **Evidence kinds:** `example`, `property`, `stateful`, `integration`, `browser`, `model`, `proof`.
- **Requirement ids in tests:** a test covers R1 when its id contains `R1` as a whole token, where letters, digits and nothing else form a token: `test_R1_free_shipping`, `"@R1 free shipping"`. `R1` never matches `R10`.
- **`verification/<name>/checks.json`:** `{"schema":"checks/v1","checks":[{"id":"unit","runner":"pytest","kinds":["example","property"],"paths":["tests/test_pricing.py"]}]}`. No commands or free arguments: the runner builds the command.
- **`verification/<name>/LOCK.json`:** hashes of the test files and `checks.json`, taken when the tests are finished and before the code exists.
- **Local approvals log:** `~/.claude/formal-verification/approvals.jsonl` (`pathlib.Path.home()`; tests set `HOME`).

## Review Focus

- A test run that collects nothing, or only skipped tests, must fail.
- Unicode, spaces and newlines in paths and test names must not break parsing.
- A check that hangs must be stopped with its child processes and count as a failure.
- A repository without git, or with no commits, gets a clear message, not a traceback.
- A plan edited after approval, or tests edited after the lock, must never verify.

---

### Task 1: Runners that read real tool output, and no more fake proofs

**Files:** Create `scripts/runners.py`, `scripts/tests/test_runners.py`. Modify `scripts/capture_evidence.py`, `scripts/proof_pack.py`, `scripts/spec_mutate.py`, `references/` and command text that describes them.

**Interfaces, produces:**
- `RUNNERS`: `pytest`, `unittest`, `node-test`, `cargo-test`, `playwright`, `verus`, `tlc`, `prove`.
- `problems(check: dict, root: Path) -> list[str]`: shape of one check. Refuses an unknown runner or kind, an extra key, an empty `paths`, a path that is missing, absolute or leaves the root, and a kind the runner cannot give: `browser` only from `playwright`, `model` only from `tlc`, `proof` only from `verus` or `prove`, and these three runners give only their own kind. A `property` or `stateful` check needs a file in `paths` that uses `hypothesis`, `fast-check`, `proptest` or a seeded `random.Random(`.
- `command(check: dict, root: Path) -> list[str]`: Python runs as `.venv/bin/python` when `root/.venv` exists, otherwise `python3`.
- `run(check: dict, root: Path, timeout: float = 300) -> dict`: `{"id","runner","kinds","command","ok","problems":[str],"tests":[{"id","outcome","requirements":[str]}],"counts":{"passed","failed","skipped"},"duration_sec","output_tail"}`; outcome is `passed`, `failed` or `skipped`. `ok` needs exit 0, at least one passed test, no failed and no skipped test. For `verus` and `tlc` the count is functions verified and distinct states, and each must be above 0.
- `recognise(command: list[str], output: str, exit_code: int) -> dict`: `{"tool": str|None, "passed": int, "failed": int, "skipped": int, "problem": str}` for output of commands someone else built. A shell wrapper (`sh -c`, `true`, `echo`, `cat`, `grep`) is never recognised, whatever it prints.
- `requirement_ids(text: str) -> list[str]`.

**How each runner is read:** pytest `--junitxml` with `-o addopts= -p no:cacheprovider`; unittest through a small driver that writes JSON; node `--test --test-reporter=junit`; cargo `test NAME ... ok|FAILED|ignored` lines; playwright `--reporter=json --retries=0 --forbid-only`; Verus `verification results:: N verified, M errors`; TLC `Model checking completed. No error has been found.` with its distinct-state count; prove runs `prove.py` after deleting old `proof.*.json`. A Playwright test with status `flaky` counts as failed.

- [ ] Write one failing test per trick from the evaluation: `-- true` as proof; an oracle run with no tests; an oracle run where all tests are skipped; `echo "verification results:: 3 verified, 0 errors"`; a `grep` as the spec-mutation command. Each must end `NOT PROVEN` with a reason naming the trick.
- [ ] Write runner tests with real small projects for `unittest` and `node-test`, and recorded output for the rest, covering pass, fail, skip, empty, hang and garbled output.
- [ ] Implement. `capture_evidence.py` stores `tool` and `counts` from `recognise`; `proof_pack.py` fails evidence of kind proof, model_check, trace_replay or oracles that has no recognised tool or a zero count. Evidence written by `prove.py` keeps working. `trace_replay` accepts any recognised test runner. Evidence captured by older versions fails with "captured by an older version; run it again".
- [ ] Spec mutation: record the tool of the mutation command the same way; an unrecognised command proves nothing.
- [ ] Run every plugin test file; commit.

### Task 2: Approval only a person can give, and agents that stay in their role

**Files:** Create `scripts/approve.py`, `scripts/guard.py`, `commands/formalize-approve.md`, `scripts/tests/test_approve.py`, `scripts/tests/test_guard.py`. Modify `hooks/hooks.json`, `scripts/plan.py`, `scripts/proof_pack.py`.

**Interfaces, produces:**
- `approve.py hook`: reads a `UserPromptExpansion` event (fields `command_name`, `command_args`, `command_source`, `cwd`, `session_id`). Acts only on `formal-verification:formalize-approve` with `command_source` `plugin`. Arguments: `<name> <code>`. `code` is the first 8 characters of `plan_hash`, shown on the brief, so a person approves the version they read. On success it adds `ready` when needed and `approved` to `PLAN.json`, each with `"via":"typed"`, by `git config user.name`, and appends `{"plan_sha256","name","root","by","at","session_id"}` to the local log. On any problem it returns `{"decision":"block","reason":...}`: no such plan, findings, open decisions, wrong or missing code.
- `approve.is_typed(plan: dict) -> bool`: the last approval has `via` `typed` and the log holds its hash.
- `commands/formalize-approve.md` has `disable-model-invocation: true` in its frontmatter and tells Claude the approval was recorded and what comes next.
- `guard.py hook`: a `PreToolUse` and `PostToolUse` hook on `Write|Edit|NotebookEdit|Bash`, plus `PreToolUse` on `CronCreate`. Role is `agent_type` after the last `:`.

| Who | May not |
| --- | --- |
| anyone | write the approvals log or anything under `~/.claude/formal-verification`; run `plan.py ... approve` or `mark-ready` in Bash; schedule `formalize-approve`; edit a file listed in a `LOCK.json`, or the lock, unless it is `plan-test-writer` |
| `plan-test-writer` | write outside test files and `verification/<name>/checks.json` |
| `plan-coder` | write test files or anything under `verification/` |
| `app-tester` | write outside `verification/<name>/app-test/` |

A test file is one with a `test`, `tests`, `e2e` or `spec` directory in its path, or named `test_*`, `*_test.*`, `*.test.*`, `*.spec.*` or `conftest.py`. Paths are resolved first, so `..` and symlinks do not get round it. Bash cannot be read fully, so after each Bash call `PostToolUse` compares locked files with the lock and returns a `block` decision naming the changed file. A denial says who owns the file and what to do. A guard error never stops other work: exit 1 with a message; `verify.py` still catches the change.

- [ ] Failing tests: an agent runs `plan.py approve` (denied); Claude's own Skill call cannot start the command (frontmatter test); stale code; plan edited after approval; two invented reviewers and a CLI approval cannot reach `PROVEN`; every row of the table, with relative, `..` and symlinked paths.
- [ ] `proof_pack.py`: an approval that is not `is_typed` and not attested by a GitHub review caps the verdict at `PARTLY PROVEN`. A review recorded with `record-review` is only typed text, so it is shown as "claimed" and does not count as independent: the two-family condition is then unmet and caps the verdict at `PARTLY PROVEN`. A GitHub review that attests the approver (`review_identity`) meets it.
- [ ] Update existing tests that relied on a plain CLI approval to write the log in a temporary `HOME`.
- [ ] Run every plugin test file; commit.

### Task 3: A plan that can drive a build

**Files:** Create `scripts/plan_build.py`, `scripts/tests/test_plan_build.py`. Modify `scripts/plan.py`, `scripts/plan_html.py`.

**Interfaces, produces:** a plan with `"profile":"build"` has the rules below. Other plans are unchanged.
- Requirement keys: `risk` (`low`, `medium`, `high`); `checks` (evidence kinds, at least one); `examples` (at least one `{"given","when","then"}`, all text); optional `stateful` `{"actors":[..],"actions":[..],"invariants":[..],"bounds":str}`; optional `ui`: true; optional `existing`: true (the behaviour is already there, so its tests may pass before the build). `disposition` stays: `prove` when `checks` has `proof`, otherwise `test`.
- `request` at the top level: the person's words, unchanged.
- `findings(plan) -> list[str]`: missing or invalid keys; high risk without at least one of `property`, `stateful`, `model`, `proof`; `stateful` without `stateful` or `model` in `checks`, or with fewer than two actors unless `bounds` says why one is enough; `ui` without `browser`; integer `inputs` without `property` or `example`.
- `blocking(plan) -> list[str]`: every open or reopened decision, whether or not a requirement cites it.
- `brief(plan) -> str` and `plan.py brief`: one page of Markdown: the request, each requirement with its example, risk and checks, the decisions with the chosen answer, limits, what is out of scope, and the exact approval command with its code. It says "not ready" and why instead of the command while anything blocks.
- All new keys enter `plan_hash`. `PLAN.html` shows them, escaped.

Also fix the `PLAN.html` bug: after answers are applied, the page offers them again, and applying twice records them twice. Each exported answer gets an `id` (random, made in the page); `apply_responses` keeps applied ids in the plan under `applied_responses` (outside the hash) and refuses a file whose ids were all applied, and skips ids already applied. The page drops saved answers whose ids the plan lists.

- [ ] Failing tests for each rule, for HTML escaping, for hash stability of plans without the keys, and for applying the same answers twice.
- [ ] Implement; run every plugin test file; commit.

### Task 4: One command that rechecks everything

**Files:** Create `scripts/verify.py`, `scripts/tests/test_verify.py`.

**Interfaces, consumes:** `runners.run/problems/command/requirement_ids`, `approve.is_typed`, `plan_build.findings/blocking`, `plan.load_plan/validate/effective_state/plan_hash/unplanned_changes/review_identity`, `common.workspace_copy`, `test_gap.measure`.

**Produces:**
- `verify.py lock --root R --name N [--reason TEXT]`: needs an approved plan; every planned kind of every requirement must have a check giving that kind whose files name the requirement; then runs the checks in a copy. The run must fail for every requirement, because the code does not exist yet: a requirement whose tests all pass is refused as "passes before the code exists". A requirement that passes because it already worked needs `"existing": true` in the plan. Writes `LOCK.json`: `{"schema":"lock/v1","plan_sha256","files":{path:sha256},"red":{...},"locks":[{"at","reason"}]}`, where `files` covers check paths, `conftest.py` files, runner configuration (`pytest.ini`, `playwright.config.*`) and `checks.json`. A second lock needs `--reason`.
- `verify.py run --root R --name N [--quick] [--ci --pr-reviews F --pr-head S --pr-author L]`: exit 0 only for `VERIFIED`. `--quick` runs the checks without `browser`, `model`, `proof` and mutation, prints pass or fail per requirement and never writes or prints a verdict.
- Writes `RESULT.json` and `RESULT.md`, both with the plan hash and a hash of the checked files, and prints the same summary.

**Verdict:** computed from this run only; no evidence file is read.
- `NOT VERIFIED`: plan missing, has findings, blocked or not approved; lock missing, for another plan version, or a locked file changed; any check not `ok`; a planned kind of a requirement with no passing test that names it; a changed code file that no requirement lists; test strength below 0.8 in any listed Python or TypeScript file, or no change tried there.
- `PARTLY VERIFIED`: no failure, but the approval is not typed (or, with `--ci`, not attested by a GitHub review), or test strength could not be measured for the language.
- `VERIFIED`: neither. `RESULT.md` lists per requirement which kinds ran, the test count, unnoticed changes with file and line, how many times the tests were relocked and why, and says that "proof" covers only requirements with a `proof` check.

Test strength is caught changes divided by viable changes from `test_gap.measure`, using the checks of kind `example`, `property`, `stateful` and `integration`.

- [ ] Failing tests, each a small real `unittest` project: correct code verifies; the wrong `shipping_fee` from the evaluation does not; weak tests that never look at the result do not; an edited test, an edited plan, a hand-written `RESULT.json`, a skipped test, an unplanned file, a missing kind, and an agent-recorded approval do not; tests that pass before the code exists cannot be locked; no git and no commits give a clear message.
- [ ] Implement; run every plugin test file; commit.

### Task 5: The build path

**Files:** Create `commands/formalize-build.md`, `agents/plan-test-writer.md`, `agents/plan-coder.md`, `agents/app-tester.md`, `references/build.md` (plan and `checks.json` examples). Modify `commands/formalize.md` (an empty workspace or a feature request goes to build), `commands/formalize-status.md`, `README.md`, `CHANGELOG.md`, `.claude-plugin/plugin.json` (2.0.0), `tests/test_plugin.py`.

**`/formalize-build <name> <request>`:**
1. If a build is under way, say where it stands and continue from there.
2. Write the plan. Ask about every ambiguity that changes behaviour, at most four questions at a time; record each as a decision with worked examples. Never invent an answer. Where questions cannot be asked, leave decisions open, print them and stop.
3. Show `plan.py brief` and stop until the person types the approval command.
4. `plan-test-writer` gets the plan only, writes the tests and `checks.json`. Run `verify.py lock`. Commit the tests and the lock.
5. `plan-coder` gets the plan and may read the tests. It works one requirement at a time, running `verify.py run --quick` after each.
6. `verify.py run`. On failure send the exact reasons to the coder. If a test contradicts the plan, only `plan-test-writer` may change it, and the reason goes into the lock. At most 3 rounds, then stop and show the person the command, the output and a best guess.
7. `app-tester` sees the plan and the running app, not the code or tests. It uses the app the way a person would and writes `verification/<name>/app-test/REPORT.md` with steps, expected and actual results, and screenshots when there is a page. A confirmed problem goes back to step 4 as a new test. Its report never makes a verdict better.
8. Report the verdict in plain words with what was not checked. Never say verified unless `verify.py` printed `VERIFIED` on the current files.

Agents have `tools` limited to what they need. The coder and the tester are told what they may not touch and that the guard enforces it.

- [ ] Tests in `test_plugin.py`: every new file has valid frontmatter; every script and flag named in the Markdown exists; the approval command cannot be started by Claude.
- [ ] Write the files; run every plugin test file; commit.

### Task 6: See it work on one tiny feature

Run by the controller, not a subagent. In a new temporary repository, with no code: "Charge 5.99 for shipping, free from 50 dollars after the coupon." Use the real plugin through `claude -p --plugin-dir`, with a spending cap, and a person's approval step played by a separate process that types the approval command. Then check the result with a small hand-written acceptance test that the run never saw. Record cost, time, verdict and every place the path broke. Fix what broke, then stop and show the owner.
