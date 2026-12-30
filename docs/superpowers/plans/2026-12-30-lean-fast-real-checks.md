# Lean, fast and real checks: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the plugin sets up and really runs every kind of check it promises, measures browser tests too, stays quick while coding, and never loses a catch when tests change.

**Architecture:** `verify.py` stays the only place that decides a verdict. A new `page_strength.py` makes changes to pages. A new `setup_checks.py` lists and installs pinned tools after a person agrees. Task 5 runs everything on one small example with real tools.

**Tech Stack:** Python 3.11+ standard library for the plugin. Example project: FastAPI, Hypothesis, Playwright 1.66.0, TLC 1.8.0.

**Spec:** step 4 of the plan the owner approved on 2026-12-30:
- Lean: every test traces to a requirement, and none is removed if a catch would be lost.
- Fast: a quick check in under a minute while coding, and the full set before merging.
- Real: the plugin sets up and runs property, stateful, integration and Playwright tests, and TLC for models. No retries or skipped tests.

## Global Constraints

- All work goes into `plugins/formal-verification`. Nothing in `reference/` changes.
- The plugin itself needs only Python's standard library.
- Nothing is downloaded without a person's yes. Print name, version, source and size first.
- Every version is pinned. Tools go into the project (`.venv`, `node_modules`, `.tools`), never system-wide.
- No retries, no skips, no fixed waits.
- A failure to measure is never a pass: it is a failure or "not certain".
- Messages are plain English and say what to do next.
- The example is not seat booking. Step 5 uses that, and it must stay unseen.
- Existing tests keep passing: `python3 -m unittest discover -s plugins/formal-verification/scripts/tests -p "test_*.py"` and `python3 plugins/formal-verification/tests/test_plugin.py`.

## Review Focus

- A page test that only checks that the page loads: must not reach VERIFIED.
- A page built by Python or TypeScript text, with no `.html` file: must be measured or stay capped.
- A browser test that fails because the server did not start: must not count as a catch.
- Tests locked again with an assertion removed: the lost catch must be named.
- No network, or a person who says no to a download: a clear message and nothing half installed.

---

### Task 1: Would the browser tests notice a broken page?

**Files:**
- Create: `scripts/page_strength.py`, `scripts/tests/test_page_strength.py`
- Modify: `scripts/verify.py` (`Strength`, `judge`), `scripts/plan_build.py` (`capped`, `MEASURED` use), `references/build.md`, `agents/plan-test-writer.md`

**Interfaces:**
- Produces: `page_strength.changes(text: str, rel: str, limit: int) -> list[tuple[int, int, str, str, int]]`, the same tuple as `test_gap.changes` (start, end, new text, label, line).
- Produces: `page_strength.PAGE_LIMIT = 12`, the most changes tried in one page file.
- Consumes: `verify.run_check`, `verify.tests_of`.

Page changes, in `.html` and in HTML held in strings of `.py`, `.ts` and `.js` files:
- take out one `button`, `input`, `select`, `textarea`, `form` or `a` element
- take out one `disabled`, `required`, `hidden` or `aria-*` attribute
- empty the text of one element that has an `id` or a `role`
- take out one `script` element or one `addEventListener(...)` statement

`.js` files also get the number and comparison changes that `.ts` files get.

- [ ] **Step 1: Write failing tests for `changes`:** `test_takes_out_each_button`, `test_takes_out_disabled`, `test_empties_text_with_an_id`, `test_finds_html_in_a_python_string`, `test_no_html_gives_nothing`, `test_limit_spreads_over_the_file`. For `<button id="a">Go</button><button>No</button>` assert exactly two "take out button" changes, and that applying each leaves the other button.
- [ ] **Step 2: Run them.** Expected: FAIL, no module `page_strength`.
- [ ] **Step 3: Implement with `html.parser.HTMLParser` offsets.**
- [ ] **Step 4: Write failing tests in `test_verify.py`** with a stand-in `npx` that prints a Playwright JSON report, as the present Playwright tests do:
  - `test_page_tests_that_notice_changes_can_be_verified`: verdict VERIFIED
  - `test_page_test_that_only_loads_the_page_is_not_verified`: NOT VERIFIED, message has `R3: its browser tests still pass when the page is changed`
  - `test_server_that_does_not_start_is_no_catch`: the change counts as `stopped`
  - `test_page_that_cannot_be_measured_stays_partly`
- [ ] **Step 5: Implement.** For each requirement with `ui: true`, try the page changes in its files and run only its browser checks. At least one change must be caught by a failed `expect` in a test that names it, and the share caught must reach `ENOUGH` (0.8) for each file. Unnoticed changes are listed as for code. Remove the fixed cap for `ui` in `capped`. Keep the cap for a `ui` requirement with no page content that can be changed, and for `.css`, `.vue` and `.svelte`.
- [ ] **Step 6: Run the suite.** Expected: OK.
- [ ] **Step 7: Update `build.md` and `plan-test-writer.md`** (what a browser test must check; at most 12 changes for each page file), then commit.

### Task 2: No catch is lost when tests change

**Files:**
- Create: `scripts/lean.py`, `scripts/tests/test_lean.py`
- Modify: `scripts/verify.py` (`lock`, `relocks`, `judge`, `summary`), `references/build.md`

**Interfaces:**
- Produces: `lean.untraced(plan: dict, results: list[dict]) -> list[str]`, tests that name no requirement of the plan.
- Produces: `lean.lost(old: list[dict], new: list[dict]) -> list[dict]`, changes the old tests noticed and the new ones do not. Each item has `file`, `line`, `change`.

- [ ] **Step 1: Write failing tests:**
  - `test_test_without_a_requirement_is_named`: the result has a note with the test's name
  - `test_relock_that_drops_a_catch_is_not_verified`: lock a test of 4999 and 5000, build, lock again without 5000, run. NOT VERIFIED, and the message names the change that is no longer noticed
  - `test_relock_that_keeps_every_catch_is_verified`: a duplicate test is removed, verdict stays VERIFIED
  - `test_relock_after_a_new_plan_is_not_compared`: another `plan_sha256`, only a note says so
  - `test_old_tests_that_fail_on_the_code_are_not_compared`: the old test contradicted the plan. "Not certain" says a person must read the reason
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** For the newest earlier lock with the same `plan_sha256` and other test files, take those test files from its git commit, run them against today's code in a copy, and try the same changes with both sets. Any lost catch is a failure. Skip this when the test files did not change.
- [ ] **Step 4: Run the suite, update `build.md` ("Removing a test"), commit.**

### Task 3: Fast while coding, complete before merging

**Files:**
- Modify: `scripts/verify.py` (`quick`, `Strength`, `summary`), `scripts/runners.py` (test durations), `agents/plan-coder.md`, `references/build.md`
- Test: `scripts/tests/test_verify.py`, `scripts/tests/test_runners.py`

**Interfaces:**
- Produces: `verify.QUICK_BUDGET = 60` seconds for the whole quick check.
- Produces: `run --quick --only R2`, which runs the checks with files that name R2.
- Produces: `RESULT.json` key `seconds`: `{"checks": {id: n}, "strength": n, "total": n}`.

- [ ] **Step 1: Write failing tests:**
  - `test_quick_over_budget_says_which_check_is_slow`: with the budget patched to 0.1, the output has `took` and the check's id, and the exit code is still 3
  - `test_quick_only_runs_the_named_requirement`, and `test_quick_only_unknown_requirement_exits_1`
  - `test_result_records_seconds`
  - `test_changes_run_side_by_side_give_the_same_result`: rows equal with 1 and 4 workers
  - `test_checks_with_a_server_run_one_at_a_time`: `integration` and `browser` checks never overlap
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Try up to 4 changes at once for `example`, `property` and `stateful` checks. `integration` and `browser` stay one at a time, because two runs could fight over a port. Counts are added up in the order of the changes, so results do not depend on timing.
- [ ] **Step 4: Run the suite, update the two documents, commit.**

### Task 4: The plugin sets up its tools

**Files:**
- Create: `scripts/setup_checks.py`, `scripts/tests/test_setup_checks.py`
- Modify: `commands/formalize-build.md` (step 2), `references/build.md`, `README.md`, `CHANGELOG.md`, `plugin.json` (2.1.0), `scripts/guard.py` (the three role agents may not run it)

**Interfaces:**
- Produces: `setup_checks.py --root . --name <name>` prints what the plan's checks need, what is there, and what is missing with version, source and size. It downloads nothing and exits 0 when all is there, 3 when something is missing.
- Produces: `--yes` installs exactly what was printed.

| Check | Needs | Pin |
| --- | --- | --- |
| property, stateful in Python | Hypothesis in `.venv` | 6.179.0 |
| property, stateful in TypeScript | fast-check in `node_modules` | the version npm shows on the day this is built, then fixed |
| browser | `@playwright/test`, and the Chromium that belongs to it | 1.66.0, Chromium 1259 |
| model | Java 11 or newer, `tla2tools.jar` | 1.8.0, checked with a SHA-256 |

Java is never installed: the script prints the command and leaves it to the person.

- [ ] **Step 1: Write failing tests** with stand-in `uv`, `npm` and `npx`: `test_lists_only_what_the_plan_needs`, `test_without_yes_runs_no_installer`, `test_browser_already_there_is_not_downloaded`, `test_wrong_jar_checksum_is_deleted_and_fails`, `test_failed_install_says_what_is_missing`, `test_missing_java_prints_the_command`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement**, following `fetch_provers.py`. The jar already in `.tools` gives the SHA-256.
- [ ] **Step 4: Step 2 of the build command** runs the list, shows it word for word, waits for a yes, then runs `--yes`. Run the suite and commit.

### Task 5: Run every kind of check for real

**Files:**
- Create: `examples/last-coupon/`: `verification/coupon/PLAN.json`, `src/coupons.py`, `src/app.py`, `src/page.html`, `tests/`, `playwright.config.ts`, `package.json`, `README.md`
- Create: `scripts/tests/real_run.py` (run by hand and in CI, not part of the normal suite)

**The example:** 3 coupons are left and several visitors claim them from a small page.
- R1: a visitor gets at most one coupon; asking again returns the same code (`example`, `property`)
- R2: never more than 3 coupons go out, whatever the order (`stateful`, `model`; 2 visitors and more, bounds in the plan)
- R3: `POST /claim` answers 201 the first time, 200 for the same visitor, 409 when none are left (`integration`)
- R4: the page shows how many are left and disables the button at 0 (`browser`, `integration`, `ui: true`)

**Agreed by the owner on 2026-12-30 and installed:** 24 Python packages and Playwright 1.66.0.

- [ ] **Step 1: Set up the tools with `setup_checks.py --yes`.** Expected: exit 0 on the next plain run.
- [ ] **Step 2: Write `real_run.py`.** It copies the example to a temporary git repository, has a scripted owner approve with a temporary home folder (never the real approval log), locks the tests, adds the code and runs the check.
- [ ] **Step 3: Run it.** Expected: all six kinds ran with real tools; the verdict and the seconds are printed.
- [ ] **Step 4: Break it on purpose, one at a time.** Each must give NOT VERIFIED and name the right requirement: allow a fourth coupon; forget the visitor's first code; answer 200 instead of 409; leave the button enabled at 0; remove the limit from the TLA+ model.
- [ ] **Step 5: Fix what the real tools show in the plugin,** each with a test in the normal suite.
- [ ] **Step 6: Record in the README** what ran, the versions, the seconds and what is still open. Commit.

The plugin's CI workflow is not tried on GitHub: the owner decided on 2026-12-30 that the checks run through the harness and Claude Code. The README says it has never run there.

### Task 6: Mutation testing as wide as Stryker's

Built after Task 3 and before Tasks 4 and 5. Today test strength changes only comparisons, arithmetic, `and`/`or` and whole numbers. A forgotten save or a wrong `True` is never tried.

**Files:**
- Create: `scripts/code_changes.py`, `scripts/tests/test_code_changes.py`
- Modify: `scripts/test_gap.py` (`changes`, `viable`), `references/build.md`, `references/toolchains.md`, `README.md`
- Unchanged: the changes `prove.py` makes for proofs

**Interfaces:**
- Produces: `code_changes.changes(text: str, rel: str) -> list[tuple[int, int, str, str, int]]`, the same tuple as `test_gap.changes`, for `.py`, `.ts` and `.js`. `test_gap.changes` adds these to its own.

New changes, each in Python and TypeScript:

| Kind | Example |
| --- | --- |
| true and false | `True` becomes `False` |
| not | `not paid` becomes `paid` |
| condition | `if held:` becomes `if True:` and `if False:` |
| call on its own line | `db.commit()` is taken out |
| assignment to a field or an item | `self.owner = user` is taken out |
| returned value | `return total` becomes `return None` (`undefined`) |
| text | `"sold"` becomes `""`, not for documentation, log calls or error messages |
| membership and identity | `in` becomes `not in`, `is` becomes `is not` |
| min and max | `min(a, b)` becomes `max(a, b)` |
| decimal number | `0.5` becomes `1.5` |

- [ ] **Step 1: Write a failing test for each row and language,** with the exact text before and after, and one test for each exception (documentation, logs, error messages, proof contracts).
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Python from the syntax tree. TypeScript with `ts_scan` and `prove.code_mask`.
- [ ] **Step 4: Share the limit of 40 fairly:** `test_limit_keeps_every_kind`. When there are more changes than the limit, take them in turn from each kind.
- [ ] **Step 5: Test the reason for this task:** `test_forgotten_save_is_noticed_as_missing_test`. Code calls `save()`, no test looks at what was saved, and the change is listed as not noticed.
- [ ] **Step 6: Check for false alarms** on the demo function and the example: list each unnoticed change and say whether a test could notice it. Leave out a kind that mostly makes changes no test can notice.
- [ ] **Step 7: Run the suite, update the documents, commit.**

### Task 7: Stryker for TypeScript and JavaScript

The owner asked for Stryker on 2026-12-30. Built after Tasks 4 and 6. Stryker has no Python, so Task 6 stays the engine there, and also for projects without Stryker.

What its documentation says, and what follows:
- With Node's test runner it reports the test *file* that noticed a change, not the test. So Stryker finds and tries the changes, and `verify.py` repeats some caught ones itself to see which requirement's test noticed.
- It does not change numbers. Our own number changes stay on for TypeScript.
- Runtime and compile errors are left out of its score. A timeout counts as caught; here it is reported apart and is not a catch.
- A comment in the code can switch changes off. Such a comment in a planned file is named as a failure.
- A config file in the project could weaken it. The plugin writes its own outside the project and passes it by path.

**Files:**
- Create: `scripts/stryker.py`, `scripts/tests/test_stryker.py`, `examples/delivery-fee/` (a small TypeScript function with its plan and tests)
- Modify: `scripts/verify.py` (`Strength`), `scripts/setup_checks.py` (pin 10.3.0 for core and tap-runner), `references/build.md`, `references/toolchains.md`, `README.md`

**Interfaces:**
- Produces: `stryker.available(root) -> str`, why it cannot be used, empty when it can.
- Produces: `stryker.measure(root, files, tests, timeout) -> dict`, for each file the changes with state, place and new text.

- [ ] **Step 1: Read the pages on disable comments and the dashboard,** then write failing tests with a saved real report: `test_survivor_is_listed`, `test_timeout_is_no_catch`, `test_disable_comment_is_a_failure`, `test_project_config_is_not_used`, `test_nothing_is_sent_to_the_dashboard`, `test_failed_stryker_is_never_a_pass`, `test_each_requirement_still_needs_its_own_catch`.
- [ ] **Step 2: Implement.** Reporters: only `json`. `tap.forceBail` false. Files are given one by one, never as a pattern that could match something else.
- [ ] **Step 3: Run it for real** on `examples/delivery-fee`. List what Stryker finds and our own mutator does not, and the other way round. Fix ours where a missed change is a real mistake.
- [ ] **Step 4: Run the suite, update the documents, commit.**

**Needs the owner's yes first:** `@stryker-mutator/core` and `@stryker-mutator/tap-runner` 10.3.0 from npm, 205 packages with everything they need, about 43 MB unpacked, no install scripts.
