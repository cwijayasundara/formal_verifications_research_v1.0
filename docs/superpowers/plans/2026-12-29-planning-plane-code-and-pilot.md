# Planning Plane: Code and ProofLab Pilot — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the formal-verification plugin a structured, person-approved plan that a script validates, renders, and gates every verdict against, and demonstrate it on ProofLab with the rounding decision.

**Architecture:** `PLAN.json` under `verification/<name>/` is the source of truth for intent, requirements, decisions, flow and approvals. A new stdlib-only script `plan.py` validates it, records person-only state transitions, renders three views, and computes a plan gate that `proof_pack.py` adds to its verdict rules. No production code changes; the pilot adds one refuted twin to ProofLab and corrects the intent wording.

**Tech Stack:** Python 3.9+ standard library (plugin scripts), unittest, Rust/Verus (one refuted twin), shell (existing ProofLab scripts).

**Spec:** `docs/superpowers/specs/2026-12-29-planning-plane-design.md`

## Global Constraints

- Plugin scripts use the Python 3.9+ standard library only; output is deterministic; no network calls.
- Generated HTML escapes every plan string; no plan string is emitted as markup.
- Only a person settles, approves, marks ready, or converts to draft. A recorded role of `agent` for those actions is invalid and must fail.
- No production source, Verus contract, or existing SPOT changes. No new `assume`, `admit`, `sorry`, `external_body`, or `// TRUSTED:` anywhere.
- No number is written into any document unless the command that produced it was run in this branch; numbers go to `reference/RESULTS.md` first (REVIEW.md rule 5).
- Never skip, sleep-pad, or blind-retry a test. Fix the cause or stop after 3 rounds and escalate.
- Work on the `planning-plane` branch. Commit only the files each task names.
- Baseline before this plan: `python3 -m unittest discover -s plugins/formal-verification/scripts/tests` → `Ran 9 tests ... OK`; `python3 plugins/formal-verification/tests/test_plugin.py` → `Ran 8 tests ... OK`.

## Review Focus

1. A plan is approved, then a teammate adds a take. Expected: still `approved`, because takes are outside the plan hash. Pinned in Task 2.
2. A plan is approved, then a decision is settled. Expected: back to `draft` until a person approves again. Pinned in Task 2.
3. A decision's question contains `<script>alert(1)</script>`. Expected: `PLAN.html` shows it as text and contains no executable script. Pinned in Task 3.
4. An evidence requirement names an ID the plan does not have. Expected: NOT PROVEN, with the unplanned ID in the reason. Pinned in Task 5.
5. A plan with an option that has no worked example. Expected: `validate` reports a finding and `approve` refuses. Pinned in Task 1 and Task 2.

---

### Task 1: `plan.py` — load, hash, validate, state, gate

**Files:**
- Create: `plugins/formal-verification/scripts/plan.py`
- Modify: `plugins/formal-verification/scripts/tests/test_scripts.py`
- Modify: `plugins/formal-verification/tests/test_plugin.py` (add `plan.py` to the `SCRIPTS` list)

**Interfaces:**
- Produces (module-level, importable as `import plan` after `sys.path.insert` on the scripts directory):
  - `PlanError(Exception)`
  - `load_plan(plan_dir: pathlib.Path) -> dict` — reads `plan_dir / "PLAN.json"`; raises `PlanError` when missing or not a JSON object with `"schema": "plan/v1"`.
  - `save_plan(plan_dir: pathlib.Path, plan: dict) -> None` — writes `json.dumps(plan, indent=2, ensure_ascii=False) + "\n"`.
  - `plan_hash(plan: dict) -> str` — SHA-256 hex of `json.dumps(hashed, sort_keys=True, separators=(",", ":"))` where `hashed` is `{"intent", "requirements", "flow", "out_of_scope", "trusted_inputs", "decisions": [{id, question, options, anchor, status, settled} ...]}` with missing keys read as `None`/`[]`.
  - `validate(plan: dict) -> list[str]` — the findings in the spec §1, each a string starting with the ID it concerns.
  - `effective_state(plan: dict) -> str` — `"draft"`, `"ready"`, or `"approved"`; rules below.
  - `plan_gate(plan: dict | None, findings: list[str], requirements: list[dict], passing_formal: list[dict], root: pathlib.Path, head: str | None) -> dict` — returns `{"failures": [...], "partial": [...], "summary": {...}}` per spec §5.
  - CLI: `plan.py --dir DIR validate` and `plan.py --dir DIR gate --root DIR --evidence DIR [--head SHA]`; both print JSON `{"ok": bool, "findings": [...], ...}`; exit 0 iff `ok`.

- [ ] **Step 1: Write the failing tests** in `test_scripts.py`, class `PlanValidateTests` (own `TemporaryDirectory`, helper `write_plan(root, **overrides) -> pathlib.Path` that writes a minimal valid plan with one requirement `R1`, one settled decision `DC-1` with two options each having one example, one flow node and the decision anchored to it, and an `approvals` list holding one `{"event": "approved", "by": "Ana", "role": "author", "on": "2026-12-29", "plan_sha256": <hash of the written content>}`):

```python
def test_validate_accepts_minimal_plan(self):
    plan_dir = write_plan(self.root)
    self.assertEqual(plan.validate(plan.load_plan(plan_dir)), [])

def test_validate_reports_missing_examples_agent_settle_and_indistinguishable_options(self):
    # (a) option without "examples" -> finding starts "DC-1"
    # (b) settled.role == "agent" -> finding mentions "agent"
    # (c) both options' examples equal for the same input -> finding mentions "indistinguishable"
    ...

def test_plan_hash_ignores_takes_history_and_readiness(self):
    plan_dir = write_plan(self.root)
    before = plan.plan_hash(plan.load_plan(plan_dir))
    p = plan.load_plan(plan_dir)
    p["decisions"][0]["takes"].append({"by": "Bo", "stance": "supports", "note": "ok"})
    p["decisions"][0]["history"].append({"event": "take", "by": "Bo"})
    p["readiness"]["reviews"].append({"reviewer": "r", "model_family": "f", "verdict": "approve"})
    self.assertEqual(plan.plan_hash(p), before)

def test_effective_state_draft_ready_approved_and_revert_on_edit(self):
    pdir = write_plan(self.root, approvals=[])
    p = plan.load_plan(pdir)
    self.assertEqual(plan.effective_state(p), "draft")
    p["approvals"].append({"event": "ready", "by": "Ana", "role": "author", "on": "2026-12-29", "plan_sha256": plan.plan_hash(p)})
    self.assertEqual(plan.effective_state(p), "ready")
    p["approvals"].append({"event": "approved", "by": "Ana", "role": "author", "on": "2026-12-29", "plan_sha256": plan.plan_hash(p)})
    self.assertEqual(plan.effective_state(p), "approved")
    p["intent"] = "changed after approval"
    self.assertEqual(plan.effective_state(p), "draft")
```

- [ ] **Step 2: Run the tests and verify they fail**

Run: `cd plugins/formal-verification && python3 -m unittest scripts.tests.test_scripts.PlanValidateTests`
Expected: `ImportError`/`AttributeError` for `plan`.

- [ ] **Step 3: Implement** `load_plan`, `save_plan`, `plan_hash`, `validate`, `effective_state`, `plan_gate`, and the two subcommands in `plan.py`. `effective_state`: `draft` when no approval event exists, the latest event is `draft`, the latest event is `ready`, or the latest event's `plan_sha256` differs from `plan_hash(plan)`; otherwise the latest event's event name. `plan_gate` failures and partials are exactly the spec §5 lists; `summary` has `state`, `approver`, `approved_on`, `open_decisions` (IDs with status `open` or `reopened`), `review_families` (sorted distinct approving `model_family`), `requirements`, `traced`.

- [ ] **Step 4: Run the tests and verify they pass**

Run: `cd plugins/formal-verification && python3 -m unittest scripts.tests.test_scripts.PlanValidateTests`
Expected: `OK`

- [ ] **Step 5: Commit**

```bash
git add plugins/formal-verification/scripts/plan.py plugins/formal-verification/scripts/tests/test_scripts.py plugins/formal-verification/tests/test_plugin.py
git commit -m "feat(plugin): add plan.py with validate, hash, state and gate"
```

---

### Task 2: `plan.py` — person-only state transitions

**Files:**
- Modify: `plugins/formal-verification/scripts/plan.py`
- Modify: `plugins/formal-verification/scripts/tests/test_scripts.py`

**Interfaces:**
- Consumes: Task 1's `load_plan`, `save_plan`, `plan_hash`, `validate`, `effective_state`.
- Produces: `apply_event(plan: dict, args: dict) -> list[str]` returning refusals (empty when applied), plus CLI subcommands `settle`, `reopen`, `discard`, `take`, `mark-ready`, `approve`, `convert-to-draft`, `record-review`, all taking `--dir DIR --by NAME --role ROLE [--on DATE]`. `--on` defaults to today's local ISO date. Each appends to `history` with `event`, `by`, `role`, `on`.
  - `settle --decision ID --option ID --why TEXT [--marks JSON]`
  - `reopen --decision ID`, `discard --decision ID`
  - `take --decision ID --stance supports|objects --note TEXT`
  - `mark-ready`, `approve`, `convert-to-draft`
  - `record-review --reviewer NAME --model-family NAME --verdict approve|findings [--note TEXT]`
- Refusals (each a string): role `agent` for any subcommand except `take`; decision not found; decision not `open` for `settle`; `why` longer than 300 characters or empty; `validate` findings for `mark-ready` and `approve`; effective state not `ready` for `approve`; state not `approved` for `convert-to-draft`.

- [ ] **Step 1: Write the failing tests** in class `PlanEventsTests`:

```python
def test_settle_records_why_and_reverts_plan_to_draft(self):
    pdir = write_plan(self.root, approvals=[])   # decision starts settled in the helper; reopen it first
    run("plan.py", "--dir", str(pdir), "reopen", "--decision", "DC-1", "--by", "Ana", "--role", "author", check=True)
    run("plan.py", "--dir", str(pdir), "mark-ready", "--by", "Ana", "--role", "author", check=True)
    run("plan.py", "--dir", str(pdir), "approve", "--by", "Ana", "--role", "author", check=True)
    self.assertEqual(plan.effective_state(plan.load_plan(pdir)), "approved")
    run("plan.py", "--dir", str(pdir), "settle", "--decision", "DC-1", "--option", "a", "--why", "Matches the stated intent.", "--by", "Ana", "--role", "author", check=True)
    p = plan.load_plan(pdir)
    self.assertEqual(p["decisions"][0]["settled"]["option"], "a")
    self.assertEqual(p["decisions"][0]["history"][-1]["event"], "settled")
    self.assertEqual(plan.effective_state(p), "draft")   # Review Focus 2

def test_agent_role_is_refused_for_every_person_only_action(self):
    pdir = write_plan(self.root)
    for sub in (["approve"], ["convert-to-draft"], ["settle", "--decision", "DC-1", "--option", "a", "--why", "x"]):
        proc = run("plan.py", "--dir", str(pdir), *sub, "--by", "bot", "--role", "agent")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("agent", proc.stdout)

def test_take_keeps_approved_plan_approved(self):          # Review Focus 1
    pdir = write_plan(self.root)
    run("plan.py", "--dir", str(pdir), "take", "--decision", "DC-1", "--stance", "supports", "--note", "Agreed", "--by", "Bo", "--role", "reviewer", check=True)
    self.assertEqual(plan.effective_state(plan.load_plan(pdir)), "approved")

def test_approve_refuses_findings_and_requires_ready(self):
    pdir = write_plan(self.root, approvals=[])
    self.assertEqual(run("plan.py", "--dir", str(pdir), "approve", "--by", "Ana", "--role", "author").returncode, 1)
    # a plan whose option has no examples cannot be marked ready or approved (Review Focus 5)
```

- [ ] **Step 2: Run and verify they fail** — Run as in Task 1 Step 2 with `PlanEventsTests`; expected: failures on missing subcommands or `SystemExit` 2.

- [ ] **Step 3: Implement** `apply_event` and the subcommands with `argparse`. `settle` sets `status: "settled"` and `settled: {option, by, role, on, why, marks}`; `reopen` moves the previous `settled` object into the history event as `previous` and sets `settled: null`; `discard` sets `status: "discarded"`.

- [ ] **Step 4: Run and verify they pass** — same command; expected `OK`.

- [ ] **Step 5: Commit**

```bash
git add plugins/formal-verification/scripts/plan.py plugins/formal-verification/scripts/tests/test_scripts.py
git commit -m "feat(plugin): add person-only plan events"
```

---

### Task 3: `plan.py` — render, export, html

**Files:**
- Modify: `plugins/formal-verification/scripts/plan.py`
- Modify: `plugins/formal-verification/scripts/tests/test_scripts.py`

**Interfaces:**
- Consumes: Task 1–2 functions.
- Produces: `render_markdown(plan: dict) -> str` (INTENT_ARTIFACT.md text), `render_decisions_compat(plan: dict) -> list[dict]` (`{id, question, decision, status, source, rationale}`), `export_pdd(plan: dict) -> str`, `render_html(plan: dict) -> str`, and CLI `plan.py --dir DIR render|export-pdd|html [--out FILE]` writing `INTENT_ARTIFACT.md` and `DECISIONS.json`, `plans/<name>.md`, and `PLAN.html` inside the plan directory when `--out` is absent.

- [ ] **Step 1: Write the failing tests** in class `PlanRenderTests`:

```python
def test_render_is_deterministic_and_escaped(self):
    pdir = write_plan(self.root)
    p = plan.load_plan(pdir)
    p["decisions"][0]["question"] = "<script>alert(1)</script>"
    out1, out2 = plan.render_html(p), plan.render_html(p)
    self.assertEqual(out1, out2)
    self.assertIn("&lt;script&gt;", out1)
    self.assertNotIn("<script>alert(1)</script>", out1)   # Review Focus 3
    self.assertNotIn("http://", out1.replace("http://www.w3.org", ""))
    self.assertNotIn("<svg onload", out1)

def test_render_markdown_has_spec_landscape_and_assumed_section(self):
    p = plan.load_plan(write_plan(self.root))
    p["decisions"][0]["status"] = "open"; p["decisions"][0]["settled"] = None
    md = plan.render_markdown(p)
    self.assertIn("| R1 |", md); self.assertIn("Assumed, not yet approved", md); self.assertIn("DC-1", md)

def test_export_pdd_shape(self):
    text = plan.export_pdd(plan.load_plan(write_plan(self.root)))
    self.assertTrue(text.startswith("Status: ready to prove"))
    self.assertIn("## Decisions", text); self.assertIn("**Answer:**", text)
    self.assertIn("@test @spot_", text); self.assertIn("@test @refuted_", text)

def test_cli_writes_views(self):
    pdir = write_plan(self.root)
    run("plan.py", "--dir", str(pdir), "render", check=True)
    run("plan.py", "--dir", str(pdir), "html", check=True)
    for name in ("INTENT_ARTIFACT.md", "DECISIONS.json", "PLAN.html", "plans/plan.md"):
        self.assertTrue((pdir / name).exists(), name)
```

- [ ] **Step 2: Run and verify they fail** — expected `AttributeError`.

- [ ] **Step 3: Implement** the renderers. HTML: `html.escape` on every plan string; inline SVG flow map with columns `input`, `step`, `output` left to right and `external`/`trusted` in a dashed group below; one `<rect>`/`<text>` pair per node; edges as `<line>` with a label; each decision a `<details>` card under its anchored node; header with state, approver, date, open decisions; sections for the spec landscape table and "Assumed, not yet approved". SPOT names: `spot_<requirement>_<n>` for each settled option example, `refuted_<requirement>_<n>` for each rejected option example on the same input; Gherkin `Given/When/Then` from the example's `input` and `output` keys. Export status line: `Status: draft` when state is `draft`, otherwise `Status: ready to prove`.

- [ ] **Step 4: Run and verify they pass** — expected `OK`.

- [ ] **Step 5: Commit**

```bash
git add plugins/formal-verification/scripts/plan.py plugins/formal-verification/scripts/tests/test_scripts.py
git commit -m "feat(plugin): render plan views, PDD Kit export and PLAN.html"
```

---

### Task 4: Evidence freshness includes the plan

**Files:**
- Modify: `plugins/formal-verification/scripts/capture_evidence.py`
- Modify: `plugins/formal-verification/scripts/tests/test_scripts.py`

**Interfaces:**
- Produces: `default_track(root)` additionally returns every `verification/*/PLAN.json` relative path under `root`, sorted after the `src/` entries.

- [ ] **Step 1: Write the failing test** in class `PlanEvidenceTests`:

```python
def test_default_track_includes_plan_json(self):
    ws = self.root / "ws"; (ws / "src").mkdir(parents=True); (ws / "src/a.rs").write_text("x")
    (ws / "verification/demo").mkdir(parents=True); (ws / "verification/demo/PLAN.json").write_text("{}")
    tracked = capture_evidence.default_track(ws)
    self.assertIn("verification/demo/PLAN.json", tracked); self.assertIn("src/a.rs", tracked)
```

- [ ] **Step 2: Run and verify it fails** — expected `AssertionError` on `PLAN.json`.
- [ ] **Step 3: Implement** in `default_track`.
- [ ] **Step 4: Run and verify it passes**; then run `python3 -m unittest discover -s plugins/formal-verification/scripts/tests` → `Ran N tests ... OK` (N = 9 + the tests added so far).
- [ ] **Step 5: Commit**

```bash
git add plugins/formal-verification/scripts/capture_evidence.py plugins/formal-verification/scripts/tests/test_scripts.py
git commit -m "feat(plugin): track PLAN.json in evidence hashes"
```

---

### Task 5: The plan gate in `proof_pack.py`

**Files:**
- Modify: `plugins/formal-verification/scripts/proof_pack.py`
- Modify: `plugins/formal-verification/scripts/tests/test_scripts.py`
- Modify: `plugins/formal-verification/tests/test_plugin.py`
- Modify: `plugins/formal-verification/references/verdict-rules.md`

**Interfaces:**
- Consumes: `plan.load_plan`, `plan.plan_gate` (Task 1).
- Produces: `compute_evidence` adds `plan_failures` and `plan_partial` to every module's `failures`/`partial`; each verdict dict gains `"plan": <plan_gate summary>`; `VERDICT.json`, `VERIFICATION.md`, `REPORT.html` gain a **Plan** section. `receipt.py` prints the Plan section's `state`, `approver` and `open_decisions` under a `## Plan` heading.

- [ ] **Step 1: Update the fixtures and write the failing tests.** In `_write_proof_fixture` add `plan_ok=True` parameter that writes an approved `PLAN.json` with requirements `R1`–`R4` matching the evidence, each `entrypoint.file` = `src/pricing.rs`, `files` = `["src/pricing.rs"]`, and two approving reviews with families `family-a` and `family-b`; `plan_ok=False` writes no plan. In `tests/test_plugin.py` `test_pipeline_end_to_end_on_fixture`, write the same approved plan (requirement `R1`) before calling `proof_pack.py`, and add `"plan.py"` to `SCRIPTS`. Add class `PlanGateTests` with one test per expected verdict from the spec §9 step 5 list, each building on `_write_proof_fixture` and mutating one thing:

```python
def test_gate_fixture_matrix(self):
    cases = [
        ("plan_missing", "NOT PROVEN"), ("findings", "NOT PROVEN"), ("draft", "NOT PROVEN"),
        ("ready_not_approved", "NOT PROVEN"), ("edited_after_approval", "NOT PROVEN"),
        ("settled_by_agent", "NOT PROVEN"), ("unplanned_file_change", "NOT PROVEN"),
        ("unknown_requirement_id", "NOT PROVEN"),   # Review Focus 4: reason contains the ID
        ("entrypoint_not_proved", "NOT PROVEN"),
        ("open_decision", "PARTLY PROVEN"), ("single_review_family", "PARTLY PROVEN"),
        ("clean", "PROVEN"),
    ]
    ...
```

- [ ] **Step 2: Run and verify they fail**

Run: `cd plugins/formal-verification && python3 -m unittest scripts.tests.test_scripts.PlanGateTests`
Expected: FAIL, because the gate is not consulted yet (`plan_missing` returns `PROVEN`).

- [ ] **Step 3: Implement**: in `compute_evidence`, after the trust and mutation checks, call `plan.plan_gate(...)` with `findings=plan.validate(...)`, the requirements list, `passing_formal`, `root`, and `head` from `git rev-parse HEAD` when `source_commit` is set (`subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"])`; when git is unavailable and `source_commit` is set, that is a failure "cannot check source_commit"). Extend `failures`/`partial`, the verdict dicts and all three renderers. Update `verdict-rules.md` with the new NOT PROVEN and PARTLY PROVEN conditions.

- [ ] **Step 4: Run and verify they pass**, then the full suites:

Run: `python3 -m unittest discover -s plugins/formal-verification/scripts/tests` and `python3 plugins/formal-verification/tests/test_plugin.py`
Expected: both `OK`; `test_pipeline_end_to_end_on_fixture` still asserts `PROVEN`.

- [ ] **Step 5: Commit**

```bash
git add plugins/formal-verification/scripts/proof_pack.py plugins/formal-verification/scripts/receipt.py plugins/formal-verification/scripts/tests/test_scripts.py plugins/formal-verification/tests/test_plugin.py plugins/formal-verification/references/verdict-rules.md
git commit -m "feat(plugin): gate the verdict on an approved, traced plan"
```

---

### Task 6: Commands, agents, references and version

**Files:**
- Modify: `plugins/formal-verification/commands/formalize-intent.md`, `formalize-spec.md`, `formalize-oracles.md`, `formalize-prove.md`, `formalize-verify.md`, `formalize-status.md`
- Create: `plugins/formal-verification/commands/formalize-review.md`, `plugins/formal-verification/commands/formalize-decide.md`
- Modify: `plugins/formal-verification/agents/intent-elicitor.md`, `plugins/formal-verification/agents/spec-reviewer.md`
- Modify: `plugins/formal-verification/references/methodology.md`, `templates.md`, `toolchains.md`
- Modify: `plugins/formal-verification/scripts/tests/test_scripts.py` (one test: `methodology.md` contains "Which layers each requirement needs" and `toolchains.md` contains `Gobra`)
- Modify: `plugins/formal-verification/skills/formal-verification/SKILL.md`
- Modify: `plugins/formal-verification/README.md`, `CHANGELOG.md`, `.claude-plugin/plugin.json`
- Modify: `plugins/formal-verification/tests/test_plugin.py` (`COMMANDS` gains `formalize-review`, `formalize-decide`)

**Interfaces:**
- Consumes: Tasks 1–5.
- Produces: the command and agent behavior in spec §6. Command files keep the existing frontmatter shape (`description`, `argument-hint: <name>`, `arguments: name`).

- [ ] **Step 1: Write the failing test** in `tests/test_plugin.py`:

```python
def test_plan_commands_and_references_mention_person_only_gates(self):
    for name in ("formalize-intent", "formalize-review", "formalize-decide"):
        text = (PLUGIN / "commands" / f"{name}.md").read_text()
        self.assertIn("plan.py", text)
    intent = (PLUGIN / "commands" / "formalize-intent.md").read_text()
    self.assertIn("never", intent.lower()); self.assertIn("worked example", intent)
    self.assertNotIn("AskUserQuestion for the cards", intent)  # replaced by settle/approve steps
```

- [ ] **Step 2: Run and verify it fails** — expected `FileNotFoundError` for `formalize-review.md`.
- [ ] **Step 3: Write the files.** `formalize-intent`: propose `PLAN.json` (options with worked examples, flow nodes, `entrypoint`), settle nothing, show `plan.py diff --since approved`, stop until a person runs `mark-ready` and `approve`, then run `render`, `export-pdd`, `html`. `formalize-review`: two `spec-reviewer` passes recording verdicts with `model_family`; without two families record "not independently reviewed". `formalize-decide`: list open decisions and takes; run `settle`, `reopen`, `take`, `diff`; never edit requirements, code or approvals. `formalize-spec`: SPOTs from settled examples and refuted twins from rejected options; a mismatch goes to the person. `methodology.md`: add the routing-rule table from design §7 under a heading "Which layers each requirement needs". `toolchains.md`: Go row becomes "Go | **Gobra** (per the PDD Kit README, fetched 2026-12-29); not installed here — preflight reports it". `plugin.json` version `"1.1.0"`; `CHANGELOG.md` gains a `## 1.1.0` section listing the plan file, three states, plan gate, worked examples with refuted twins, `formalize-review`, `formalize-decide`, and the break "a module without `PLAN.json` is NOT PROVEN".
- [ ] **Step 4: Run and verify they pass**: `python3 plugins/formal-verification/tests/test_plugin.py` → OK; `python3 -m unittest discover -s plugins/formal-verification/scripts/tests` → OK; `claude plugin validate --strict --profile directory plugins/formal-verification` when the CLI is installed (record whether it ran).
- [ ] **Step 5: Commit**

```bash
git add plugins/formal-verification
git commit -m "feat(plugin): plan-first intent, review and decide commands (1.1.0)"
```

---

### Task 7: ProofLab pilot plans and the rounding decision

**Files:**
- Create: `reference/verification/plan/pricing/PLAN.json`, `reference/verification/plan/auth/PLAN.json`
- Modify: `reference/verification/intent/pricing-intent.md` (one sentence: "The discount is rounded down to whole cents" → "The discounted total is rounded down to whole cents; see decision DC-PRICING-2 in `../plan/pricing/PLAN.json`")
- Test: `reference/scripts/plan-pilot.test.py` (new, `unittest`, stdlib only)

**Interfaces:**
- Consumes: `plugins/formal-verification/scripts/plan.py` by path.
- Produces: two validated, approved plans. Pricing decisions `DC-PRICING-1..4` from `reference/verification/intent/pricing-intent.md`; auth decisions `DC-AUTH-1..4` from `auth-intent.md`. Every settled option carries one worked example with the exact numbers already proved in `reference/verification/spots/pricing_spots.rs` and the TLA+ model.

- [ ] **Step 1: Write the failing test**:

```python
PLAN = pathlib.Path(__file__).resolve().parents[1] / "verification" / "plan"
PLAN_PY = pathlib.Path(__file__).resolve().parents[2] / "plugins/formal-verification/scripts/plan.py"

def test_pilot_plans_are_valid_and_approved_by_a_person(self):
    for name in ("pricing", "auth"):
        out = subprocess.run([sys.executable, str(PLAN_PY), "--dir", str(PLAN / name), "validate"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout)
        plan = json.loads((PLAN / name / "PLAN.json").read_text())
        self.assertEqual(plan["approvals"][-1]["event"], "approved")
        self.assertNotEqual(plan["approvals"][-1]["role"], "agent")

def test_pricing_rounding_decision_is_the_current_behaviour(self):
    plan = json.loads((PLAN / "pricing/PLAN.json").read_text())
    dc2 = next(d for d in plan["decisions"] if d["id"] == "DC-PRICING-2")
    self.assertEqual(dc2["settled"]["option"], "b")
    chosen = next(o for o in dc2["options"] if o["id"] == "b")
    self.assertEqual(chosen["examples"][0]["output"]["payable"], 90)
```

- [ ] **Step 2: Run and verify it fails** — `python3 -m unittest reference/scripts/plan-pilot.test.py` (run from the repo root as `python3 reference/scripts/plan-pilot.test.py` if the directory has no package); expected `FileNotFoundError`.
- [ ] **Step 3: Write the two plans.** `DC-PRICING-2`: question "When a percentage coupon does not divide evenly, what is rounded and which way?"; option `a` "Round the discount down" with example `{subtotal: 101, percent: 10} → {discount: 10, payable: 91}`; option `b` "Floor the discounted total" with example `→ {discount: 11, payable: 90}`; `settled` = option `b`, `by` "Chaminda Wijayasundara", `role` "author", `on` "2026-12-29", `why` "Keep the shipped, proved behaviour; the intent wording is corrected to match it."; a take by the intent text recorded as `objects` with note "The earlier intent text said the discount is rounded down; overruled by the author's decision." Then run `plan.py mark-ready` and `approve` with `--by "Chaminda Wijayasundara" --role author` (the author approved this decision in the design conversation on 2026-12-29). Run `render`, `export-pdd`, `html` for both. Set `source_commit` to the branch HEAD after committing the plans in a first commit, then commit again (two commits in this task are allowed).
- [ ] **Step 4: Run and verify it passes**; then correct the intent sentence.
- [ ] **Step 5: Commit**

```bash
git add reference/verification/plan reference/verification/intent/pricing-intent.md reference/scripts/plan-pilot.test.py
git commit -m "feat(reference): add approved pricing and auth plans; record the rounding decision"
```

---

### Task 8: The refuted twin for the rejected rounding

**Files:**
- Create: `reference/scripts/refute-spot.py` (pattern: scratch copy and Verus run as in `reference/scripts/mutate-spec.py`; read its Verus runner and reuse the approach)
- Create: `reference/scripts/refute-spot.test.py`
- Modify: `reference/RESULTS.md` (new dated subsection), `README.md` "How to test" §3 one line
- Modify: `reference/scripts/ci-local.sh` (run the refutation check after the spec mutation step)

**Interfaces:**
- Produces: CLI `refute-spot.py` that copies `reference/` to a scratch directory, appends to `src/../verification/spots/pricing_spots.rs` (inside `verus! {`) the function

```rust
pub fn refuted_coupon_101_at_10_percent_is_91() {
    let _discounted = apply_coupon(101, 10);
    assert(_discounted == 91);
}
```

runs `cargo verus verify` with `PATH="../.tools/verus-arm64-macos:$PATH"` as `mutate-spec.py` does, and exits 0 with `refuted: 1/1 (verifier rejected apply_coupon(101, 10) == 91)` when Verus reports an error on that function, else exits 1 with `refutation FAILED: Verus accepted the wrong answer`.

- [ ] **Step 1: Write the failing test**: a test that the function text is appended inside `verus! {` and before the closing `}` of a fixture file, and a test that the refusal message is exact when the stubbed runner returns success (`refutation FAILED`). Do not run Verus in the unit test.
- [ ] **Step 2: Run and verify it fails** — `python3 reference/scripts/refute-spot.test.py`; expected `ModuleNotFoundError`.
- [ ] **Step 3: Implement**.
- [ ] **Step 4: Run the real check**: `bash reference/scripts/fetch-tools.sh` if `.tools/` is missing, then `python3 reference/scripts/refute-spot.py`. Expected: `refuted: 1/1 (verifier rejected apply_coupon(101, 10) == 91)`, exit 0. If Verus cannot run in this environment, stop and escalate with the exact command and output; do not record a result.
- [ ] **Step 5: Record and wire**: add to `reference/RESULTS.md` a dated line "Refuted twin: `refuted_coupon_101_at_10_percent_is_91` rejected by Verus (1/1)" with the tool versions already listed there; add the command to README §3; add `python3 reference/scripts/refute-spot.py` to `ci-local.sh` after the spec-mutation step.
- [ ] **Step 6: Commit**

```bash
git add reference/scripts/refute-spot.py reference/scripts/refute-spot.test.py reference/RESULTS.md README.md reference/scripts/ci-local.sh
git commit -m "feat(reference): add the refuted twin for the rejected coupon rounding"
```

---

### Task 9: Full verification

- [ ] **Step 1**: `bash reference/scripts/ci-local.sh` → final line `ci-local: ok`. If a check fails, fix the cause (up to 3 rounds), then escalate with command, output and hypothesis.
- [ ] **Step 2**: `bash prover/scripts/verify-prover.sh` → `verify-prover: ok`.
- [ ] **Step 3**: `python3 -m unittest discover -s plugins/formal-verification/scripts/tests` and `python3 plugins/formal-verification/tests/test_plugin.py` → OK.
- [ ] **Step 4**: the README §4 docs check block → `docs check: ok`.
- [ ] **Step 5**: Record the test counts actually observed in `reference/RESULTS.md` under the same dated subsection (plugin tests, script tests, pilot plan tests, refutation). Commit: `git commit -am "docs: record planning plane pilot results"`.
