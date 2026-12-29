# Planning Plane: Documentation and Measurement — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tell the planning-plane story in the white paper, the guide and the READMEs with only measured numbers, and measure what the mixed layers each catch.

**Architecture:** Documentation tasks cite `reference/RESULTS.md` numbers produced by the companion code plan (`2026-12-29-planning-plane-code-and-pilot.md`), which must be complete first. Two measurement tasks follow: a deterministic coverage-matrix script, and the paid evaluator re-run the user approved.

**Tech Stack:** Markdown, single-file HTML/SVG (no dependencies), Python 3.10+ standard library.

**Spec:** `docs/superpowers/specs/2026-12-29-planning-plane-design.md` (§7, §8, §9 step 6, §10)

## Global Constraints

- REVIEW.md rule 5: a measurement claim must match `reference/RESULTS.md` or a cited source. No number that was not produced by a command run on this branch.
- No network calls from generated pages; the guide stays a single file with inline CSS and one inline script that passes `node --check`.
- The evaluator re-run calls a paid model; it is not in CI, and its result is recorded with run date and model names or not at all.
- The coverage-matrix task starts only after the user's evaluator work (`reference/scripts/eval-reviewer.py`, its test and `reviewer-raw.json`) is committed; until then the task is blocked and is reported as such.

## Review Focus

1. A README or paper sentence repeats an old test count (9 or 8) after the code plan grew the suites. Expected: every count equals the last run recorded in `reference/RESULTS.md`. Pinned in Task 1.
2. The guide's new exhibit claims 91 is the payable amount. Expected: it shows both readings and names 90 as the decided behaviour. Pinned in Task 3.
3. The paper still says "No independent LLM reviewer or adversary agents were run" while the evaluator arm exists. Expected: the limitation names the evaluator arm and its limits once it is committed. Pinned in Task 1.
4. A figure caption refers to a figure number that does not exist. Expected: `fig-07` exists and is referenced by the paper section. Pinned in Task 2.
5. The coverage matrix counts a defect as caught by a layer whose run failed. Expected: only exit 0 with a `VIOLATION:` line (scenarios) or a graded `important` finding (evaluator) counts. Pinned in Task 4.

---

### Task 1: White paper section and limitations

**Files:**
- Modify: `docs/formal-verification-whitepaper.md`
- Modify: `docs/linkedin-white-paper-draft.md` (short pointer paragraph only)

- [ ] **Step 1: Write the failing check**: a script-free assertion step — search the paper for the strings `The planning plane: making plans binding` and `runs inside Chopin as a planning partner`; both must be absent now. Run `grep -c "The planning plane: making plans binding" docs/formal-verification-whitepaper.md` → `0`.
- [ ] **Step 2: Add the section** after §3 (PDD Kit), numbered so later sections shift: Chopin's four gaps; PDD Kit running inside Chopin as a planning partner (cite the project page, fetched 2026-12-29); the three states `draft`/`ready`/`approved` and "readiness is not permission to prove"; worked examples and refuted twins; the plan gate; the rounding case told as it happened (ambiguous intent text, green proof on the other reading, the author's decision for the current behaviour, corrected wording, the refuted twin); the routing rule table from the design §7 with the Claude Code team and Böckeler practices and Rattle's "run it" rule.
- [ ] **Step 3: Correct two facts**: Spec Kit produces natural-language artifacts and no mathematical specification; PDD Kit's languages now include Go via Gobra (cite the PDD Kit README).
- [ ] **Step 4: Update §6/§7/§8** with numbers only from `reference/RESULTS.md`: the refuted twin result, the new test counts, the plan-gate fixture matrix. In §8, add the async-collaboration limit and the agent-approval limit ("the pilot's approval was recorded by the agent on the author's explicit instruction of 2026-12-29"). If the evaluator arm is committed on this branch, replace the "No independent LLM reviewers" paragraph with its measured result and limits (Review Focus 3); otherwise leave it and note the dependency in the section's last bullet.
- [ ] **Step 5: Check**: `grep -c "The planning plane: making plans binding" docs/formal-verification-whitepaper.md` → `1`; every number added also appears in `reference/RESULTS.md`.
- [ ] **Step 6: Commit**: `git commit -am "docs: add the planning plane section to the white paper"`

---

### Task 2: Figure and guide exhibit

**Files:**
- Create: `docs/figures/fig-07-planning-plane.svg`
- Modify: `docs/interactive-guide.html`
- Modify: `docs/formal-verification-whitepaper.md` (image reference)

- [ ] **Step 1: Write the failing check** as part of the README §4 docs check: it must assert `pathlib.Path("docs/figures/fig-07-planning-plane.svg").exists()` and that the paper links `./figures/fig-07-planning-plane.svg`. Add both assertions to the block in `README.md` §4 and in the docs-check script the repo runs; expected FAIL now (Review Focus 4).
- [ ] **Step 2: Draw `fig-07-planning-plane.svg`** by hand as static SVG in the style of `fig-06-five-planes.svg` (read it first): a left-to-right flow `intent → decisions (person settles) → worked examples → SPOTs and refuted twins → approved plan → plan gate → verdict`, with the three states marked and a caption line stating that only a person settles, approves, or converts to draft.
- [ ] **Step 3: Add the guide exhibit** following the existing exhibit markup: two option cards for `DC-PRICING-2` (round the discount down → pay 91; floor the discounted total → pay 90) with the worked example `subtotal 101, 10%`, a line naming 90 as the decided behaviour, and the refuted-twin sentence. Add it to the guide's table of contents.
- [ ] **Step 4: Check**: run the README §4 block → `docs check: ok`; open `docs/interactive-guide.html` and confirm the exhibit renders offline and the paper shows the figure.
- [ ] **Step 5: Commit**: `git commit -am "docs: add the planning plane figure and the rounding exhibit"`

---

### Task 3: READMEs, methodology, CHANGELOG pointers

**Files:**
- Modify: `README.md`, `plugins/formal-verification/README.md`, `plugins/formal-verification/CHANGELOG.md` (only if Task 6 of the code plan left it incomplete), `reference/README.md`

- [ ] **Step 1: Update measured-results blocks** in `README.md` and `plugins/formal-verification/README.md` with the numbers recorded in `reference/RESULTS.md` (Review Focus 1): script tests, plugin tests, pilot plan tests, refuted twin, and the gate fixture matrix count.
- [ ] **Step 2: Update the "How to test" section** in `README.md`: `python3 reference/scripts/plan-pilot.test.py`, `python3 reference/scripts/refute-spot.py`, and the plan commands one-liners.
- [ ] **Step 3: Update `reference/README.md`** with the `verification/plan/` directory and `PLAN.html` for pricing and auth.
- [ ] **Step 4: Check**: README §4 docs check → `docs check: ok`; every number in both READMEs appears in `reference/RESULTS.md`.
- [ ] **Step 5: Commit**: `git commit -am "docs: publish planning plane results in the READMEs"`

---

### Task 4: Coverage matrix (blocked until the evaluator work is committed)

**Files:**
- Create: `reference/scripts/coverage-matrix.py`, `reference/scripts/coverage-matrix.test.py`
- Modify: `reference/evaluation/README.md`

**Interfaces:**
- Consumes: `reference/evaluation/layer-results.json` (`defects[].{id, v1_detected, formal_detected, v2_detected}`), `reference/scenarios/order_payment/results.json` (read its shape first and name the fields in the script docstring), the evaluator grading produced by `reference/scripts/eval-reviewer.py` (read its output path; if it writes only raw reviews, grade with its own grading function by importing it, not by re-implementing).
- Produces: `coverage_matrix(results: dict) -> dict` with `{"rows": [{id, module, layers: {local, property, formal, simulation, evaluator}, unique_layer: str | null}], "summary": {defects, single_layer_catchers}}`; CLI `coverage-matrix.py [--md]` prints JSON or a Markdown table; a layer counts a defect only on its own success criterion (Review Focus 5).

- [ ] **Step 1: Precondition**: `git log --oneline -- reference/scripts/eval-reviewer.py` shows a commit on this branch. If not, stop and report the task as blocked.
- [ ] **Step 2: Write the failing test** with a three-defect fixture where one defect is caught only by `formal` → `unique_layer == "formal"`, one by all layers → `null`, and one by none → listed in `summary.uncaught`.
- [ ] **Step 3: Run and verify it fails**, implement, run and verify it passes.
- [ ] **Step 4: Run on the real data**: `python3 reference/scripts/coverage-matrix.py --md` and paste the table into `reference/evaluation/README.md` with the run date and the source files used.
- [ ] **Step 5: Commit**: `git add reference/scripts/coverage-matrix.py reference/scripts/coverage-matrix.test.py reference/evaluation/README.md && git commit -m "feat(reference): add the defect-by-layer coverage matrix"`

---

### Task 5: Evaluator re-run with worked-example intent

**Files:**
- Modify: `reference/evaluation/README.md`, `reference/RESULTS.md`

- [ ] **Step 1: Precondition**: Task 4's precondition (the evaluator script is committed) and the user's approval, given 2026-12-29. Record the model names and the date before running.
- [ ] **Step 2: Run**: `python3 reference/scripts/eval-reviewer.py` once with the corrected intent (the pricing plan's intent text). Do not retry a failed run; report the failure.
- [ ] **Step 3: Record** in both files: runs, models, defects caught by name, clean-module outcomes, and whether P3 and the clean-pricing objection changed. State that the run is not deterministic and is not in CI.
- [ ] **Step 4: Commit**: `git commit -am "docs: record the evaluator re-run on the corrected intent"`

---

### Task 6: Final verification

- [ ] `bash reference/scripts/ci-local.sh` → `ci-local: ok`
- [ ] README §4 docs check → `docs check: ok`
- [ ] `python3 -m unittest discover -s plugins/formal-verification/scripts/tests` and `python3 plugins/formal-verification/tests/test_plugin.py` → OK
- [ ] Reconcile every number in the paper, guide and READMEs with `reference/RESULTS.md` and `prover/RESULTS.md`; commit `git commit -am "docs: reconcile planning plane numbers with results"`.
