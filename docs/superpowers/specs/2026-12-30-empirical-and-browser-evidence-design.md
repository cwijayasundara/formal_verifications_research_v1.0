# Stronger Empirical Tests and Browser Evidence: Design

**Date:** 2026-12-30
**Status:** Parts 1 and 2 approved by the author on 2026-12-30, with R4 option (a). Part 3 was added the same day and is waiting for approval. Nothing here is built.
**Source:** [Warp, "It's time to fix your agent verification loop"](https://www.warp.dev/blog/fix-your-agent-verification-loop) (Ben Holmes, 2026-12-29), compared with this repository.

## Intent and why

The post argues that people will only merge agent work quickly if the checks behind it are lean, fast and robust. Our formal layer already goes further than the post. Our empirical layer has holes, and we have no way to record that anyone used the real app. This design closes the empirical holes first, then adds browser evidence.

## What we found

Checked by Claude Fable 5.2 and by reading the code.

1. **The fuzzers cannot test the coupon-code normalizer.** In Rust, Python and TypeScript they only emit digits, `:` and `%`: no letters and no spaces. The normalizer returns each such input unchanged.
2. **Nightly runs repeat themselves.** Every randomized step in the nightly workflow uses fixed seeds, so unchanged code gets the same tests each night. The Rust property tests are the opposite: they use random seeds on pull requests, print no seed to replay, and never run nightly.
3. **The legacy oracle calls the code it checks.** In all three languages it imports `apply_coupon` and `shipping_fee` from the new module. The Rust differential test does try exactly $50.00, but defect P1 changes both sides, so it passes.
4. **Random inputs miss exact limits.** P1 (cutoff) and P4 (one below the maximum) each fail on almost no random input.
5. **No rule covers mocks, tests tied to internals, or oracles that share code with their subject.** One example test pruned as "superseded" was the only Rust empirical test that caught P1.
6. **The approved pricing plan promises a check that is missing.** R4 says too-large subtotals are refused at the trusted boundary. No boundary function in any language checks subtotals; only the pricing functions themselves refuse them.
7. **`PLAN.html` has a bug that no test could see.** See the spike below.

### The spike

A throwaway Playwright script drove a scratch copy of the cart plan's `PLAN.html` in under a second. The refusal rules, saved drafts, download, keyboard access and "no network" claim all worked. It also found:

- **Answers are applied twice.** After `plan.py apply` and a re-render, the page brings the same comment and trust sign-off back as "Ready to export 2 changes". Applying again exits 0 and records both twice. The page stores drafts under the plan hash, and comments and sign-offs do not change that hash.
- **On a 390 × 844 screen the fixed bottom bar covers 280 px, a third of the view.** No assertion failed. It showed up in the screenshot.

The first came from a scripted flow, the second from looking. That is the case for having both.

## Goals

1. Each empirical test can fail for the reason it exists.
2. Input limits come from the approved plan, not from what a test author remembers.
3. Browser flows are recorded evidence that the verdict can require.
4. An agent can explore the real app and report, without its opinion counting as proof.

## Non-goals

- The TLA+ work: a two-client refresh/revoke model, and bounds and actors in the plan. It comes next, with its own design. It would target A1 and A6.
- Post-merge QA on staging. There is no staging environment here. When one exists, the agent proposes a revert and a person opens it.
- Migrating test runners or linters, or adopting Bend, TLA-ts, Rattle or Blood.

## Anti-goals

- A flaky browser suite that people learn to rerun.
- Tests repaired by loosening or skipping them.
- Replacing the published 8/12 benchmark figure. New results are added beside it, with a date.

## Approaches

**Boundary inputs**

- **A. Hand-written cases in each language.** Smallest, but it relies on memory, which is how P4 was missed.
- **B. Limits declared in the plan, cases generated once and shared (recommended).** One reviewed source for three languages. Costs a new plan key and a fresh approval of each plan that uses it.
- **C. Boundary-biased random generators only.** Easy, but still down to chance.

**Browser checks**

- **A. Playwright tests only.** Repeatable, but blind to anything nobody asserted, such as the bottom bar.
- **B. A computer-use agent only.** Notices the unexpected, but is slower, varies between runs and cannot be a gate.
- **C. Playwright as the gate, an exploring agent as a scout (recommended).** Each confirmed finding becomes a Playwright test.

## Part 1: empirical tests

### 1.1 Fuzz inputs
- Add upper- and lower-case letters including `a` and `z`, whitespace, and a few non-ASCII characters to all three fuzzers, keeping the generated sequence identical across languages.
- **Done when:** removing the upper-casing step, or the trim step, makes the fuzz test fail in each language.

### 1.2 Seeds
- Pull requests keep fixed seeds, and Rust `proptest` gets one too (`rng_seed`), so the benchmark is reproducible.
- Nightly takes a new base seed per run, for fuzzing, simulation and property tests in all three languages. This adds the Rust property tests to the nightly workflow. It prints the seed and the replay command first.
- A nightly failure is never retried. Its input becomes a permanent example.
- **Done when:** two nightly runs print different seeds, and a printed seed replays the same run locally.

### 1.3 Independent legacy oracle
- The legacy modules keep their own frozen copy of the old constants and arithmetic, and import nothing from the new pricing module. The approved-difference rule does the same.
- **Done when:** the Rust differential test alone catches P1.

### 1.4 Boundaries from the plan
- A requirement may declare `inputs`: for each integer input, `min`, `max` and optional `at` thresholds. Either end may be left open, because `shipping_fee` has no upper limit.
- `plan.py boundaries` writes `boundaries.json`: each limit and threshold with its neighbours, crossed between inputs. Values just outside the range are marked "must be refused" and tested wherever the refusal happens. A language skips values its types cannot hold, such as -1 in Rust, and says so. Too many combinations is an error, never a silent sample.
- Each function declares its own inputs, so `shipping_fee` is tested directly at 4999, 5000 and 5001. Otherwise P1 would depend on one combination.
- Tests in all three languages read that file. Expected values come from an oracle that shares no code with the subject.
- A numeric requirement with no `inputs` gives a warning at first, not a lower verdict, in line with observe-before-enforce.
- **Done when:** the generated cases catch P1 and P4 on their own.
- **Needs you:** `inputs` is binding content, so the pricing plan needs your approval again.
- **Decided, R4:** add the subtotal check to the boundary in all three languages, as the plan says. The plan is the specification of record, and in Rust a too-large subtotal currently panics. It adds one trusted function per language, which you sign off. Rewording R4 was the alternative.

### 1.5 Test-quality rules
Added to `formalize-oracles`, the `empirical-oracle-engineer` agent and `REVIEW.md`:
1. Test behaviour a caller or user can see, not internals or exact markup.
2. An oracle must not call the code it checks. A restated formula is allowed, but needs hand-worked examples beside it.
3. Mock only what you do not control, and say what the mock leaves out.
4. Test only what the plan lists.
5. Remove a test only with proof that nothing is lost.

For rule 5, `test_gap.py --baseline <earlier report>` fails if a change that used to be caught now survives. It covers Python and TypeScript. For Rust, compare `cargo-mutants` and the seeded-defect run before and after.

### Expected result
The empirical suite should go from 8/12 to at least 10/12 (P1 and P4). A1 and A6 are not targeted. **This number alone proves little:** we designed the fix while looking at P1 and P4. Part 3.1 adds the fair test. If the measured number differs, we publish the measured number. The old suite used random Rust seeds, so its 8/12 is a recorded run, not an exactly repeatable one.

## Part 2: browser evidence

### 2.1 Fix the duplicate answers
- Test first: a Playwright test reproduces the bug.
- Each answer carries an id. `plan.py apply` records it, skips answers already recorded and says how many it skipped. New answers are still applied all together or not at all. This also covers someone who applies, adds a comment in the open tab and exports again. Exports from older pages, which have no ids, still work as today.
- After a re-render, the page no longer offers answers already in the plan.
- Two people answering at the same time must still both be accepted.
- Shrink the bottom bar on small screens.

### 2.2 Playwright suite for `PLAN.html`
- It lives in `plugins/formal-verification/e2e/` with its own `package.json`, pinned to the current stable Playwright (1.66.1 on 2026-12-30). It is a development tool. The plugin's own scripts stay standard library only.
- Flows: settle, download and apply; refused exports; trust sign-off; approve; saved draft; keyboard only; no network; duplicate answers; small screen.
- Rules: find elements by role or label with exact names, use assertions that wait, no sleeps, no snapshots of whole pages, **no retries**. Keep the trace when a test fails.
- **Who runs it:** your auto-mode settings reserve full-suite, `e2e` and `eval` runs in this repo for a person. That covers single browser tests and the evidence command too. The agent writes the tests; you or CI start them. The rule is not in `AGENTS.md`, so this work adds it there.
- CI gets one Chromium job on pull requests. It keeps its report and traces as build artifacts and does not commit evidence.

### 2.3 Evidence kind `e2e`
- `capture_evidence.py --kind e2e` reads Playwright's JSON report and records passed, failed, flaky and skipped counts with source hashes.
- It fails on any failed, flaky or skipped test, or when no test ran.
- Each browser test is tagged with the requirement it checks, such as `@R3`. A plan requirement can say `"surface": "ui"`. It then counts as tested only if a passing, current test carries its tag. For these requirements `e2e` evidence replaces `oracles.json`. Existing plans are unaffected.
- The verdict reads evidence captured by a person's local run. It goes stale when a tracked file changes, like all other evidence.
- The pilot is a small new plan for `PLAN.html` itself. You approve it like any other plan.

### 2.4 Exploring agent: `formalize-qa <name>`
- Opens the address in the plan, after running its start command if it has one (`PLAN.html` needs none). It works through the plan's UI requirements like a user, then tries to break them. It looks at screenshots at desktop and phone sizes, in light and dark.
- It reports **Passed**, **Failed** or **Unverified** per requirement, with the commit and a screenshot. If the code changes during the run, the report is stale.
- **It never changes the verdict,** edits code or approves anything. A confirmed finding becomes a Playwright test.
- Screenshots stay out of git by default. Page text is untrusted data, never instructions.

### Which browser tool

| Tool | Use it for | Do not use it for |
| --- | --- | --- |
| Playwright tests | The gate, locally and in CI | Judging looks |
| Playwright CLI | The exploring agent's default. Its own docs call it lighter on context than the MCP server | Evidence for the verdict |
| Playwright MCP | Long sessions that must keep browser state | The default |
| Claude in Chrome | A person watching a local check | CI, or unattended runs: it uses your signed-in browser |
| Computer use (screen and mouse) | Native apps, canvas, system dialogs | Ordinary web pages. Needs an isolated machine and no credentials |

Playwright also ships planner, generator and healer agents. The first two are optional helpers. **We do not use the healer:** its documentation says it may skip a test it believes is broken, which breaks our no-skip rule.

## Part 3: hill climbing

**Source:** [Automating eval design and hillclimbing with Claude](https://claude.dev/blog/automating-eval-design-and-hillclimbing/) (Lance Martin, 2026-09-28).

Hill climbing means: measure, change one thing, measure again, keep the change only if it really helped. The article's safeguards matter more than the loop: a held-out set the climber never sees, a noise check before starting, one change per round, a revert when only the visible score improves, and sorting failures by cause when progress stalls.

### What it says about our current evals
- **All 12 seeded defects are visible,** so anything tuned on them can overfit. We have no held-out set.
- **The reviewer eval has no headroom.** It catches 12/12 in all six runs. The article advises climbing on cost, not quality, from about 95%.
- **It has only two clean controls,** so it barely measures false alarms.
- **The coverage-gap score is also at its limit:** 0 of 144 changes go unnoticed.

### 3.1 Held-out defects (in the Part 1 plan)
- A fresh agent that has not seen the tests, this design or the 12 known defects writes 12 new ones. They live outside the repository. Whoever builds Part 1 never opens them, and a person runs the score.
- We score the suite before and after Part 1. Only counts are shown.
- A defect that does not compile is excluded, not counted as caught.
- Once anyone tunes against a held-out defect, it moves to the visible set and is replaced.

### 3.2 Climb the test-writing agent (first real climb)
- **What changes:** only the text of `empirical-oracle-engineer.md` and `formalize-oracles.md`. Text is cheap to change and to revert.
- **Task:** a small module with its approved intent. The agent writes tests.
- **Score, computed by a script:** the share of hidden defects its tests catch. It is zero if the tests fail on the correct code. Test run time is reported beside it.
- **Split:** by module, so no module is in both the visible and held-out sets.
- This is the best fit because the score follows directly from the text being changed. It also tests whether the rules in 1.5 help or only sound right.
- It calls a paid model. We measure the cost of one case first, and you approve the full run.

### 3.3 Climb check time
- Record seconds per CI step, then try caching and parallelism one change at a time. Keep a change only if detection stays the same. This is also the Warp post's advice.

### 3.4 Later
- Climb the reviewer on cost, after adding clean controls.
- Climb the exploring agent, using bugs planted in `PLAN.html`.

### What must never be climbed
The verdict rules, the gates, the thresholds, the seeded defects and the graders. A loop that can edit its own judge will learn to please it. The climber gets a list of files it may edit, and a run that touches anything else is void.

### How
`/claude-api build-eval` and `/claude-api hillclimb` provide this loop, with approval points. We use them with our own script grader. Each climb ends in a report with the held-out result. If the gain is within noise, we do not merge.

## Order of work

1. Part 1.1 to 1.3, and the watchlist correction: small fixes, no plan change.
2. Part 1.4 and 1.5, then re-run the benchmark with the held-out set from 3.1.
3. Part 2.1 and 2.2: the bug fix and the suite.
4. Part 2.3, then 2.4.
5. Part 3.2 and 3.3, each as its own small project.

Each step can merge on its own. Parts 1 and 2 do not depend on each other. Plugin versions: 1.7.0 for Part 1, 1.8.0 for Part 2.

## Left to the builder

File layout, function names, the limit on generated combinations, the exact non-ASCII characters, and how the nightly seed is derived.

## Fact check of the earlier comparison

Claude Fable 5.2 checked 13 claims about this repository (9 confirmed, 4 overstated, none wrong) and 7 about the post and its tools. Corrections:

- **"Tautological" property tests** was too harsh. They restate the formula, but caught four of the six pricing defects. The legacy oracle is the real offender.
- **"No E2E support"** was too strong. A Playwright run can be recorded as a generic test run today; there is no dedicated kind, command or verdict rule.
- **"Ahead" on proofs** needs its limits: small pilot modules, stated input limits, unsigned assumptions, and a PARTLY PROVEN verdict. Trace replay stops at depth 4.
- **"ProofLab has no UI"** was wrong. `PLAN.html` is one.
- **The post does state** that model checking works within bounds and that models can drift. Its speed figures are for its own sites.
- **The S3 paper it cites** used executable reference models and property-based testing on real code, and did not aim for full verification. That is close to our `order_payment` scenario.
- **Computer use** no longer needs a beta header with its current tool version.
- **Our watchlist is out of date.** It says Python and TypeScript have no in-place proofs. They do, in `reference/polyglot`. Fix it with step 1.

Three tools named under Non-goals, from each project's own pages, read on 2026-12-30:

- **Bend** (v2.0.41): a language whose compiler checks proofs, without proof search. It states "BEND IS YOUNG. EXPECT BUGS" and that the compiler is "99% AI-written and not yet fully audited". Sources: https://github.com/bendlang/bend, https://bend-lang.com
- **TLA-ts:** turns TypeScript into TLA+, but checks it with its own TypeScript version of TLC and TLAPM, not the real TLC. That adds something to trust. It has no maturity label, and its README reports failures and incomplete coverage in its conformance results. Sources: https://www.tla-ts.com, https://github.com/aidenybai/tla-ts
- **Blood:** a language that states "early pre-alpha", with no backward compatibility before 1.0. Its crypto and TLS code is unaudited. Sources: https://blood-lang.org, https://github.com/anomalyco/blood

A separate reviewer then read this design as its builder. Its questions about R4, requirement tags, who runs browser tests, per-answer ids and the pilot plan are settled above, except R4, which is yours.
