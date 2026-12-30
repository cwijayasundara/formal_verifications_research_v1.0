# Stronger Empirical Tests Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make every empirical test able to fail for the reason it exists, and measure the gain on defects nobody building it has seen.

**Architecture:** Fix the test inputs (fuzz text, seeds, legacy oracle) first. Then let the approved plan declare input limits, generate one shared case file from them, and run it in Rust, Python and TypeScript. A held-out defect set, written before the work starts and kept outside the repository, gives the before and after score.

**Tech Stack:** Rust (proptest 1.12, Verus-verified `pricing.rs`), Python 3.15 (unittest, Hypothesis), TypeScript on Node 26 (`node --test`, fast-check 5.0.1), plugin scripts in standard-library Python.

**Spec:** `docs/superpowers/specs/2026-12-30-empirical-and-browser-evidence-design.md`, Part 1 and section 3.1. Part 2 (browser) and 3.2 to 3.3 (climbs) get their own plans.

## Global Constraints

- Do not edit `reference/src/pricing.rs`, `reference/src/auth.rs` or `reference/evaluation/defects.json`. The proofs, hashes and old benchmark depend on them.
- Plugin scripts: Python 3.9+ standard library only, deterministic output, no timestamps.
- No skips, sleeps or retries. No new `assume`, `admit`, `external_body` or `unsafe`.
- Every new `// TRUSTED:` item has a `// TRUSTED-TEST:` and waits for the author's sign-off.
- Published figures stay. New ones are added beside them with a date and must match `reference/RESULTS.md`.
- **Reserved for a person:** `npm test`, `npm run e2e`, `npm run eval`, and scripts that wrap full suites or evals (`verify-ts.sh`, `test-gap.sh`, `eval-layers.py`, `ci-local.sh`). Agents run single test files.
- Fix a failing check for at most 3 rounds, then stop and report the command, output and best guess.
- Work on branch `empirical-tests`. Each commit message carries `Verified-By:`. Do not merge.

**Python test command**, from `reference/python`: `../../.tools/py-venv/bin/python -m unittest tests.<module> -v`
**TypeScript test command**, from `reference/ts`: `node --test test/<file>.test.ts`

## Review Focus

1. A subtotal with spaces, a plus sign or a trailing newline: the same answer in all three languages (Task 4).
2. A plan with `min` above `max`, or a threshold outside the range: a clear finding, not an empty case file (Task 5).
3. A nightly job that is re-run: the same seed as the first attempt, so the failure can be reproduced (Task 2).
4. `boundaries.json` left stale after the plan changes: `--check` fails and names the file (Task 5).
5. A baseline measured on different source: refused, not compared (Task 7).

---

### Task 0: Held-out defects

Run this before anything else, by a **fresh agent that is not building the rest**.

**Files:**
- Create, outside the repository: `~/.prooflab/holdout-defects.json`

**Interfaces:**
- Produces: the same shape as `defects.json` (`{"defects": [{id, module, file, find, replace, description, origin}]}`) plus `witness`: one call with its correct and its wrong answer.

- [ ] **Step 1: Give the agent only** `reference/src/pricing.rs`, `reference/src/auth.rs` and the two files in `reference/verification/intent/`. Forbid `reference/tests/`, `reference/evaluation/`, the spec and this plan.
- [ ] **Step 2: Ask for 12 defects,** 6 per module, IDs `H1` to `H12`. Each is one edit, compiles, breaks a stated rule, and is a mistake a developer could plausibly make. `find` must match exactly once.
- [ ] **Step 3: The same agent checks each one** in a scratch copy with `cargo build`, and replaces any that do not compile. It reports only "12 written, 12 compile".

The builder never opens this file. If they do, say so in the results: the score no longer counts as held out.

### Task 1: Fuzz text, and the parser difference it exposes

**Files:**
- Modify: `reference/src/fuzz.rs`, `reference/python/prooflab/fuzz.py`, `reference/ts/src/fuzz.ts`, `reference/python/prooflab/boundary.py`
- Test: `reference/tests/fuzz_boundary.rs`, `reference/python/tests/test_fuzz_boundary.py`, `reference/python/tests/test_boundary.py`, `reference/ts/test/fuzzBoundary.test.ts`

**Interfaces:**
- Produces: `sample_inputs(seed: u64, count: u64) -> Vec<String>` in Rust, `sample_inputs(seed, count) -> list[str]` in Python, `sampleInputs(seed: bigint, count: number): string[]` in TypeScript. Same strings in all three.

- [ ] **Step 1: Write the failing newline test (Python)**

```python
def test_a_trailing_newline_is_refused_like_in_rust(self):
    self.assertIsNone(parse_u64("5\n"))
    self.assertIsNone(decode_rule("1:2\n"))
```

- [ ] **Step 2: Run it.** `tests.test_boundary`. Expected: FAIL, `5 is not None`. Python's `$` matches before a final newline.
- [ ] **Step 3: Fix it.** Use `fullmatch` in `parse_u64`. Run again. Expected: PASS.
- [ ] **Step 4: Write the failing input tests** in all three languages:

```python
def test_inputs_reach_every_branch_of_the_normalizer(self):
    inputs = sample_inputs(1, 2000)
    self.assertTrue(any("a" in s for s in inputs) and any("z" in s for s in inputs))
    self.assertTrue(any(s != s.strip() for s in inputs))
    self.assertTrue(any(s.endswith("\n") for s in inputs))
    self.assertTrue(any(not s.isascii() for s in inputs))

def test_inputs_are_the_same_in_every_language(self):
    text = "\x00".join(sample_inputs(1, 2000))
    self.assertEqual(fnv1a_64(text.encode()), EXPECTED_DIGEST)
```

`fnv1a_64` is a small helper in each test file (64-bit FNV-1a over the UTF-8 bytes), so Rust needs no hashing dependency. Take `EXPECTED_DIGEST` from the Rust output, then assert the same constant everywhere.

- [ ] **Step 5: Run them.** Expected: FAIL, `sample_inputs` is not defined.
- [ ] **Step 6: Implement.** Draw the mode from `below(12)`. Modes 0 to 9 stay as they are. Modes 10 and 11 build a string of `below(25)` characters from `TEXT_ALPHABET` = `a z m A Z M 0 9 - _ %`, space, tab, newline, `é`, `ß`, in that order.
- [ ] **Step 7: Run the fuzz tests in each language.** Expected: PASS, 0 failures, same digest.
- [ ] **Step 8: Prove the tests can fail.** In a scratch copy, remove the upper-casing, then separately the trim, in each language. The bounded fuzz test must fail all six times. Record this in the commit message.
- [ ] **Step 9: Commit** `fix: fuzz letters and whitespace; refuse a trailing newline in Python`

### Task 2: Seeds that vary at night and hold still on pull requests

**Files:**
- Modify: `reference/tests/property.rs`, `reference/python/tests/{test_pricing_properties,test_fuzz_boundary,test_dst}.py`, `reference/ts/test/{pricing.property,fuzzBoundary,dst}.test.ts`, `.github/workflows/phase3-nightly.yml`
- Create: `reference/python/tests/seeds.py`

**Interfaces:**
- Produces: environment variables, the same in all languages: `PROP_SEED` (default 42), `FUZZ_SEED` (default 1), `DST_START` (default 0), and `PROP_CASES` for Rust (default 256).
- Produces: `seeds.fixed(test)` in Python, a decorator that applies `hypothesis.seed(PROP_SEED)` with `database=None` and `max_examples=200`. It replaces `derandomize=True`.

- [ ] **Step 1: Write a failing test per language** that a changed variable changes the inputs. Python, for example:

```python
def test_seed_comes_from_the_environment(self):
    with mock.patch.dict(os.environ, {"FUZZ_SEED": "9"}):
        self.assertEqual(seeds.fuzz_seed(), 9)
    self.assertEqual(seeds.fuzz_seed(), 1)
```

- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** In Rust, set `rng_seed: RngSeed::Fixed(n)` in `proptest_config` from a helper that reads `PROP_SEED`. Print each seed that is used.
- [ ] **Step 4: Update the nightly workflow.** The first step sets every seed variable for the job from `GITHUB_RUN_ID`, which stays the same when a run is repeated, and prints the exact local replay command. Pass the seeds to `dst-replay.sh --sweep "$DST_START" 2000` and `fuzz-boundary.sh --seed "$FUZZ_SEED"`. Add `cargo test --test property` with `PROP_CASES=20000`.
- [ ] **Step 5: Run the changed test files twice with the defaults and once with other seeds.** Expected: identical seeds printed twice, different ones the third time, all passing.
- [ ] **Step 6: Commit** `test: new seeds each night, fixed seeds on pull requests`

### Task 3: A legacy oracle that stands alone

**Files:**
- Modify: `reference/src/pricing_legacy.rs`, `reference/python/prooflab/pricing_legacy.py`, `reference/ts/src/pricingLegacy.ts`, `reference/verification/quality.json`
- Test: `reference/tests/differential.rs`

**Interfaces:**
- Unchanged: `legacy_order_total` and `is_allowlisted_difference`, and their TypeScript names.

- [ ] **Step 1: Write the failing checks.** In `quality.json` add the layer `legacy-stands-alone`: from the two legacy files, forbid `python/prooflab/pricing.py` and `ts/src/pricing.ts`, why: "An oracle that calls the code it checks cannot see its defects." In Rust:

```rust
#[test]
fn legacy_oracle_does_not_use_the_new_pricing_code() {
    assert!(!include_str!("../src/pricing_legacy.rs").contains("crate::pricing::"));
}
```

- [ ] **Step 2: Run** `python3 reference/scripts/sensors.py run` and the differential test. Expected: both FAIL.
- [ ] **Step 3: Implement.** Give each legacy file its own constants (5000 and 500) and its own arithmetic. Keep the same input checks in Python and TypeScript.
- [ ] **Step 4: Run the differential tests in all three languages, and the sensors.** Expected: PASS. The Rust line still reads `samples=5000 matches=4943 allowlisted=57 mismatches=0`.
- [ ] **Step 5: Prove it.** In a scratch copy, apply P1 (`>=` becomes `>` in `shipping_fee`). `cargo test --test differential` must fail.
- [ ] **Step 6: Commit** `test: legacy pricing oracle no longer calls the code it checks`

### Task 4: Refuse too-large subtotals at the boundary (R4)

**Files:**
- Modify: `reference/src/boundary.rs`, `reference/python/prooflab/boundary.py`, `reference/ts/src/boundary.ts`, the three fuzzers, `reference/PR_RECEIPT.md`, `reference/verification/tcb-report.json`
- Test: `reference/tests/trusted_boundary.rs`, `reference/python/tests/test_boundary.py`, `reference/ts/test/boundary.test.ts`

**Interfaces:**
- Produces: `parse_subtotal_cents(raw: &str) -> Option<u64>`, `parse_subtotal_cents(raw: str) -> int | None`, `parseSubtotalCents(raw: string): bigint | null`. Trims, parses like `parse_u64`, refuses anything above `MAX_SUBTOTAL_CENTS`.

- [ ] **Step 1: Write the failing test** `parse_subtotal_cents_accepts_only_the_supported_range` in each language, with these cases:

```text
"0" -> 0            "100000000000" -> 100000000000      " 5000\n" -> 5000    "+5" -> 5
"100000000001", "-1", "", " ", "1.5", "1_000", "abc", "18446744073709551616" -> refused
```

- [ ] **Step 2: Run them.** Expected: FAIL, not defined.
- [ ] **Step 3: Implement,** with `TRUSTED` text "subtotal arrives as untrusted text; the boundary refuses values above the supported maximum before the verified core runs" and a matching `TRUSTED-TEST` line. Add the function to each fuzzer's checks.
- [ ] **Step 4: Update the records.** `node reference/scripts/tcb-audit.mjs --write`. In the receipt, new trusted assumptions become 3.
- [ ] **Step 5: Run** the three test files, `node reference/scripts/trust-gate.mjs` (expected: `1 verified sources, 3 trusted boundaries, 0 escapes`), `tcb-audit.mjs --check` and `check-receipt.mjs reference/PR_RECEIPT.md`.
- [ ] **Step 6: Commit** `feat: refuse too-large subtotals at the boundary, as plan R4 says`. Say in the message that the author's sign-off is still open.

### Task 5: Input limits in the plan, and the cases they produce

**Files:**
- Create: `plugins/formal-verification/scripts/plan_inputs.py`, `plugins/formal-verification/scripts/tests/test_plan_inputs.py`
- Modify: `plugins/formal-verification/scripts/plan.py`, `commands/formalize-intent.md`, `references/templates.md`

**Interfaces:**
- Consumes: optional requirement key `inputs`: `{"<name>": {"min": int?, "max": int?, "at": [int]?}}`. It is inside `requirements`, so it is already part of the plan hash.
- Produces: `findings(plan: dict) -> list[str]`, `warnings(plan: dict) -> list[str]` and `cases(plan: dict) -> dict` in `plan_inputs.py`. `plan.py boundaries [--check]` writes or compares `boundaries.json` beside `PLAN.json`:

```json
{"schema": "boundaries/v1", "plan": "pricing", "requirements": [
  {"id": "R2", "symbol": "shipping_fee",
   "accept": [{"total_after_discount_cents": 0}], "refuse": [{"total_after_discount_cents": -1}]}]}
```

- [ ] **Step 1: Write the failing tests**

```python
def test_values_are_limits_thresholds_and_neighbours(self):
    got = cases(plan(total={"min": 0, "at": [5000]}))["requirements"][0]
    self.assertEqual([c["total"] for c in got["accept"]], [0, 1, 4999, 5000, 5001])
    self.assertEqual(got["refuse"], [{"total": -1}])          # no max, so nothing above is refused

def test_inputs_are_crossed(self):
    got = cases(plan(a={"min": 0, "max": 9}, b={"min": 0, "max": 1}))["requirements"][0]
    self.assertEqual(len(got["accept"]), 4 * 2)                # 0,1,8,9 by 0,1

def test_bad_limits_are_findings(self):
    self.assertIn("R1: input a has min above max", findings(plan(a={"min": 5, "max": 1})))
    self.assertIn("R1: input a has a threshold outside its range", findings(plan(a={"min": 0, "max": 9, "at": [10]})))
    self.assertIn("R1: more than 1000 boundary cases", findings(plan(**{k: {"min": 0, "max": 9} for k in "abcdef"})))

def test_a_stale_file_fails_the_check(self):          # change PLAN.json after writing
    self.assertEqual(run("boundaries", "--check").returncode, 1)
```

Also: a plan without `inputs` keeps its old hash and validates as before; output is identical across two runs; a `prove` requirement with no `inputs` appears in `warnings`, and the exit code stays 0.

- [ ] **Step 2: Run them.** `python3 -m unittest discover -s plugins/formal-verification/scripts/tests -p test_plan_inputs.py`. Expected: FAIL, no module.
- [ ] **Step 3: Implement.** A refused case puts one input just outside its range and the others at their lowest allowed value. `validate` in `plan.py` adds `findings`; its JSON output gains `warnings`.
- [ ] **Step 4: Run the new tests and the existing plugin tests.** Expected: PASS.
- [ ] **Step 5: Document** `inputs` in the two Markdown files: declare them per function, include thresholds the function compares against.
- [ ] **Step 6: Commit** `feat(plugin): input limits in the plan generate shared boundary cases`

### Task 6: Use the limits for pricing

**Files:**
- Modify: `reference/verification/plan/pricing/PLAN.json` and its generated views, `reference/Cargo.toml` and lock (`serde_json = "1"`, tests only), `reference/scripts/ci-local.sh`, `.github/workflows/verification.yml`
- Create: `reference/verification/plan/pricing/boundaries.json` (generated), `reference/tests/boundaries.rs`, `reference/python/tests/test_boundaries.py`, `reference/ts/test/boundaries.test.ts`

**Interfaces:**
- Consumes: `boundaries.json` from Task 5.

- [ ] **Step 1: Declare the inputs.** R1 `apply_coupon`: `subtotal_cents` 0 to 100000000000, `percent` 0 to 100. R2 `shipping_fee`: `total_after_discount_cents` from 0, no maximum, at 5000. R3 `order_total`: as R1, with `subtotal_cents` at 5000. Generate the file and the views.
- [ ] **Step 2: Write the three tests.** For every accepted case, compare with a formula written out in the test with its own 5000 and 500, in `u128`, `int` and `BigInt`. Every refused case must panic, raise `ValueError` or throw `RangeError`. Rust skips negative values and prints how many. Fail if the file holds no cases. Beside the formula, assert these worked by hand:

```text
apply_coupon(101, 10) = 90                      shipping_fee(4999) = 500    shipping_fee(5000) = 0
order_total(5000, 0) = 5000                     order_total(5000, 1) = 5450
apply_coupon(99999999999, 1) = 98999999999
```

- [ ] **Step 3: Run them.** Expected: PASS on the current code.
- [ ] **Step 4: Prove they can fail.** In scratch copies apply P1, then P4. `cargo test --test boundaries` must fail for each.
- [ ] **Step 5: Add** `plan.py --dir reference/verification/plan/pricing boundaries --check` to CI and `ci-local.sh`.
- [ ] **Step 6: Stop for the author.** The plan is now a draft again, so `plan-pilot.test.py` fails until they review the diff and run `mark-ready` and `approve` themselves, or tell the agent to run them in their name. Never approve on their behalf unasked.
- [ ] **Step 7: Commit after approval** `test: pricing boundaries come from the approved plan`

### Task 7: Prune only when nothing is lost

**Files:**
- Modify: `plugins/formal-verification/scripts/test_gap.py`
- Test: `plugins/formal-verification/scripts/tests/test_gap_and_skill.py`

**Interfaces:**
- Produces: `losses(before: dict, after: dict) -> list[dict]`: survivors in `after` that are not in `before`, matched on file, line and change. CLI: `--baseline REPORT`. Exit 1 with one `LOST` line each; exit 2 if source hashes or `max_mutants_per_file` differ.

- [ ] **Step 1: Write the failing tests,** using the `STRONG` and `WEAK` suites already in that file: strong then weak gives a loss at the `>= 5000` line and exit 1; strong then strong gives exit 0; changed source gives exit 2 and "measure the baseline again".
- [ ] **Step 2: Run them.** Expected: FAIL, unknown argument.
- [ ] **Step 3: Implement, then run again.** Expected: PASS.
- [ ] **Step 4: Commit** `feat(plugin): test_gap --baseline refuses a prune that loses a catch`

### Task 8: Test-quality rules

**Files:**
- Modify: `plugins/formal-verification/commands/formalize-oracles.md`, `agents/empirical-oracle-engineer.md`, `references/methodology.md`, `REVIEW.md`, `reference/evaluation/checklist.json`
- Test: `plugins/formal-verification/tests/test_plugin.py`

- [ ] **Step 1: Write a failing test** that both plugin files contain the heading `Test-quality rules` and all five rules.
- [ ] **Step 2: Add the five rules from spec 1.5, word for word,** to both files. Under rule 2, give the legacy oracle as the example. Under rule 5, name `test_gap.py --baseline`. In `formalize-oracles`, property class 4 (equivalence) now says the reference must share no code with the subject.
- [ ] **Step 3: Add `TEST-2`** to `REVIEW.md` and `checklist.json`. Trigger: test files and `**/*legacy*`. Check: "Does each oracle share no code with its subject, does each mock say what it leaves out, and does each removed test show that no catch was lost?"
- [ ] **Step 4: Run** `test_plugin.py` and `node --test reference/scripts/diff-checklist.test.mjs`. Expected: PASS.
- [ ] **Step 5: Commit** `docs(plugin): five test-quality rules`

### Task 9: Measure, record, release

**Files:**
- Modify: `reference/scripts/eval-layers.py` and its test, `reference/scripts/ci-local.sh`, `reference/RESULTS.md`, `reference/evaluation/README.md`, `README.md`, `docs/phase3-rd-watchlist.md`, plugin `plugin.json` and `CHANGELOG.md`

**Interfaces:**
- Produces: `eval-layers.py --defects PATH --crate DIR --counts-only`. Each result gains `viable` and `boundaries_detected` (`false` when the crate has no `boundaries.rs`). The summary gains `viable`, `boundaries` and `empirical` (v1 or boundaries). `v1` keeps its meaning.

- [ ] **Step 1: Write the failing tests:** a defect that does not compile is `viable: false` and counts in no total; `empirical` is v1 or boundaries; `--counts-only` prints no IDs or descriptions and writes no results file.
- [ ] **Step 2: Implement.** Run `cargo build` on each defect first. `ci-local.sh` prints the seconds each step took, and a sorted list at the end.
- [ ] **Step 3: Run** `python3 reference/scripts/eval-layers.test.py`. Expected: PASS.
- [ ] **Step 4: Ask the author to run,** after `git worktree add ../prooflab-before main`:

```bash
python3 reference/scripts/eval-layers.py --stage v1 --counts-only --defects ~/.prooflab/holdout-defects.json --crate ../prooflab-before/reference
python3 reference/scripts/eval-layers.py --stage v1 --counts-only --defects ~/.prooflab/holdout-defects.json
bash reference/scripts/test-gap.sh
bash reference/scripts/ci-local.sh
```

- [ ] **Step 5: Record what came out,** dated, beside the old figures: known defects (labelled "used to design the fix"), held-out before and after as counts out of the viable total, and step times. If the held-out score did not move, say so plainly. With 12 defects, a difference of one or two is weak evidence; say that too.
- [ ] **Step 6: Correct the watchlist:** in-place proofs for Python and TypeScript exist in `reference/polyglot`. Add Bend, TLA-ts and Blood as **Watch**, with the maturity each project states.
- [ ] **Step 7: Set the plugin version to 1.7.0** with a changelog entry, run `test_plugin.py`, and commit `docs: record the empirical results; plugin 1.7.0`

## What needs you

1. Approve the pricing plan again (Task 6).
2. Review the new trusted subtotal check (Task 4).
3. Start the reserved runs (Task 9, step 4).
