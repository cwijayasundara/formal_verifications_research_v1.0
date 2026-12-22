# Interactive Guide & LinkedIn Draft Refresh — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans or subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Sync both docs with the latest sensors/Phase 3/prover work and add an offline Sensor Console exhibit to the interactive guide.

**Architecture:** Extend the existing single-file HTML with scoped CSS + one inline JS data/render block wired into the existing IIFE; update narrative sections and roadmap data. Update the LinkedIn draft to mirror the main white paper's latest sections and metrics.

**Tech Stack:** Offline HTML/CSS/vanilla JS; Markdown.

**Spec:** `docs/superpowers/specs/2026-12-22-guide-linkedin-refresh-design.md`

## Global Constraints

- Keep guide single-file, offline, zero external dependencies.
- Every number matches `reference/RESULTS.md` / `prover/RESULTS.md`.
- Label the coverage-mutation fixture synthetic everywhere.
- Only touch the two target docs plus design/plan docs.

## Review Focus

- Sensor Console scenarios must render valid HTML/JS and escape safely; controls must be keyboard-accessible.
- The guide must not claim real sensor history; label the history scenario as a mechanics demonstration.
- Sources and section numbering must stay consistent in the LinkedIn draft after inserting the sensors section.

---

### Task 1: Interactive guide content + Sensor Console

**Files:** Modify `docs/interactive-guide.html`

- [ ] **Step 1:** Add scoped CSS for sensor console rows/pills/bars.
- [ ] **Step 2:** Add content updates: hero badge + summary/Phase 3/sensor paragraph; landscape “five recurring patterns” + fifth card; ProofLab v5 paragraph; measurements date + sensor card; open-limits already present (tighten if needed); footer note/date.
- [ ] **Step 3:** Add HTML exhibit container in `#guarantees` and JS `sensorScenarios` + renderer + event handlers inside IIFE.
- [ ] **Step 4:** Update `phases` data: Phase 0/1 titles, goals, metrics, checklist items for sensors/gap/history/inferential reviews.
- [ ] **Step 5:** Verify: extract inline JS and run `node --check`; check local links; grep numbers.

### Task 2: LinkedIn white paper draft sync

**Files:** Modify `docs/linkedin-white-paper-draft.md`

- [ ] **Step 1:** Update header/executive summary with sensors and updated date; add sensors paragraph.
- [ ] **Step 2:** Add `## 3. Empirical verification beyond tests: maintainability sensors` and renumber subsequent sections 4–11; add Claude nuances to §2.
- [ ] **Step 3:** Update industry patterns to five; add v5 ProofLab sensors paragraph; add measurement table row + date; add open-limits bullet; update planes/principle 9/conclusion; add sources/repo artifacts and synthetic fixture note.
- [ ] **Step 4:** Verify: check local links, headings numbering, numbers against RESULTS.

### Task 3: Final verification & commit

- [ ] Run inline-script `node --check`, local link check, HTML/section sanity, number consistency greps.
- [ ] Commit both docs; final self-review (no subagent tool) and report.

## Self-Review

- Spec goals map to Tasks 1–2; verification in Task 3.
- Review focus items are covered by JS syntax check, local link check, and explicit synthetic-history wording in scenario copy.
