# Verifying Agent-Generated Code at Scale — Research & Deliverables Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a deeply researched, evidence-backed documentation package (`docs/verifying-agent-code-at-scale.md`, `docs/implementation-plan.md`, and self-contained `docs/interactive-guide.html`) explaining how engineering teams should verify agent-generated code at scale across empirical and formal methods.

**Architecture:** Three linked artifacts under `docs/` built directly from verified primary sources fetched on 2026-12-20: a comprehensive research synthesis, a stack-agnostic phased rollout blueprint (Phases 0–3), and a standalone interactive HTML guide with inline CSS/JS/SVG (zero external dependencies).

**Tech Stack:** Markdown, HTML5, CSS3 (CSS custom properties, light/dark themes), Vanilla JavaScript, Inline SVG diagrams. Verification via Python 3 + Node.js syntax/DOM checks.

**Spec:** `docs/superpowers/specs/2026-12-20-verification-research-design.md`

## Global Constraints

- Zero external CDN dependencies in `docs/interactive-guide.html` (works completely offline via `file://`).
- Every statistic, tool version/status, star count, date, and quote must match fetched primary sources from this session.
- Clearly distinguish Rattle's status (`research preview, not maintained, not security audited`, frontend-to-MIR trusted) and PDD Kit's status (`research prototype`).
- Clearly address the specification-alignment problem ("vibe verification" / proving the wrong spec).
- Treat empirical and formal verification as complementary layers, not competing camps.
- No git repository exists in this workspace, so commit steps are replaced with file-verification checks.

## Review Focus

- **Broken offline rendering:** Any `<script src=...>`, `<link href="https://...">`, or external font/image URL in `docs/interactive-guide.html` would break offline viewing. Verified by regex scan.
- **JavaScript runtime/syntax errors:** Interactive tabs, theme toggle, recommender, diagram step selectors, and industry table filters must parse cleanly with zero syntax or null-DOM reference errors. Verified via Node.js parsing and headless check.
- **Unverified or conflated facts:** Mixing Rattle's MIR-verified backend with its trusted frontend, or claiming PDD Kit proves Python/Go directly. Verified by content audit script against source facts.
- **Accessibility & light/dark contrast:** Both themes must define complete CSS custom properties for backgrounds, surfaces, borders, text, and diagram strokes; interactive controls use semantic `<button>`/`<select>` elements.
- **Missing deliverables / dead internal links:** Cross-references between `docs/verifying-agent-code-at-scale.md`, `docs/implementation-plan.md`, and `docs/interactive-guide.html` must resolve to real files.

---

### Task 1: Write `docs/verifying-agent-code-at-scale.md`

**Files:**
- Create: `docs/verifying-agent-code-at-scale.md`

**Interfaces:**
- Produces: Complete research synthesis referenced by `docs/implementation-plan.md` and `docs/interactive-guide.html` (consistent taxonomy: Tier 0–3 risk levels, Phases 0–3, Empirical vs. Formal vs. Hybrid spectrum, PDD Kit / Claude Code / Rattle deep dives, Industry Landscape table).

- [ ] **Step 1: Author the full research synthesis**
  - Cover:
    1. Executive Summary & The Agent Verification Crisis (why ~90% agent-authored code breaks line-by-line review; the 4 failure modes from PDD Kit: plans aren't binding, tests check what was built, line-by-line review doesn't scale, vibe verification).
    2. Empirical vs. Formal Verification Spectrum (definitions, guarantees, cost profiles, automation leverage, why both are mandatory).
    3. Deep Dive: Anthropic's Claude Code Empirical Verification Loop (`claude.dev`, Nov 16, 2026 + Oct 15 / Nov 17 / Dec 8, 2026 companion posts: E2E/property/differential tests, `verify` skills, 3-round escalation, 39-item diff-triggered reliability checklist, `REVIEW.md` from base branch, off/observe/enforce commit gate, eval against historical incidents/reverts, Raw→Post-verification→Final recall, turning misses into rules, flaky-test deletion policy, pruning).
    4. Deep Dive: GitHub Next & MSR's PDD Kit (project page + `githubnext/pdd-kit`: Chopin/intent artifact/decision cards, Pet Store async login walkthrough, Vibe Verification, SPOTs from Microsoft Research Apr 2026, two-reviewer planning + two-adversary proving + cross-model-family equivalent-mutant check, `pdd-kit` backends: Lean, Verus, LemmaScript, Pulse for C/C#, TLA+/Apalache, trusted fallback for Python/Go, `// TRUSTED:` comments & `trust-gate.mjs`, PR-as-receipt, pruning redundant example tests).
    5. Deep Dive: Anthropic's Rattle (`anthropics/rattle`: Rattle + AnTT + x86-model, Cartesian cubical type theory, controlled unfolding, opaque-by-default caching, fast vs Aeneas-verified slow kernel, MIR semantics → verified O3 backend → x86 Linux bytes, demos: exprc/zlib/ray_tracer/Mathlib 230k+ theorems/Linux booting on x86-model, explicit threat model/known holes/bootstrapping caveat, research-preview status).
    6. Industry-Wide Landscape Research (AWS Kani / Cedar + `cedar-lean` + `cedar-drt` / Dafny / Z3 / `verify-rust-std`; Rust/Systems Verus / Aeneas; Lean 4 & CompCert & seL4; TLA+ / Apalache / Quint; Meta Infer; Google OSS-Fuzz; Semgrep; TigerBeetle DST/VOPR & chaos loops; Property testing: Hypothesis/fast-check/proptest; Mutation testing: Stryker/`cargo-mutants`). Use exact GitHub metrics fetched on 2026-12-20.
    7. Synthesis: The Unified Risk-Tiered Verification Strategy (Tier 0 Low → Tier 3 Critical) & Closing the Specification Gap.
    8. Verified Source Index with direct URLs and fetch dates.

- [ ] **Step 2: Verify structure, required facts, and source URLs**
  - Run a Python check asserting all major sections, accurate caveat strings, and non-empty markdown tables exist.

---

### Task 2: Write `docs/implementation-plan.md`

**Files:**
- Create: `docs/implementation-plan.md`

**Interfaces:**
- Consumes: Taxonomy (Tiers 0–3, Empirical/Formal/Hybrid, tool mappings) from `docs/verifying-agent-code-at-scale.md`.
- Produces: Stack-agnostic phased rollout blueprint (Phases 0–3) mirrored in `docs/interactive-guide.html`.

- [ ] **Step 1: Author the phased adoption roadmap**
  - Include:
    - Readiness Checklist & Core Principles (keep checks out of reach of the diff, observe-before-enforce, separate authoring from verification, prune continuously).
    - **Phase 0 (Weeks 1–2): Baseline Empirical Loop & Verifier Hygiene** (`verify` skill, fast local checks, commit verification stamps including `"none"`, `observe` mode gate, `REVIEW.md` pinned to base branch, 3-retry human escalation, flaky-test policy).
    - **Phase 1 (Weeks 3–6): High-Leverage Oracles & Feedback Loops** (E2E feature maps, property-based tests via fast-check/Hypothesis/proptest, differential tests for migrations, mutation testing via Stryker/`cargo-mutants`, diff-triggered reliability checklist, historical-incident eval harness with held-out control set, turning repeated misses into rules after 2+ PRs + adversarial check).
    - **Phase 2 (Weeks 7–12): Selective PDD-Style Formal Verification** (scoping top-risk modules: auth, billing, permissions, state machines, parsers; intent artifacts + decision cards; SPOTs; PDD Kit pilot on Rust/Verus, TypeScript/LemmaScript, C/C#/Pulse, or TLA+/Quint; explicit `// TRUSTED:` boundaries + CI trust gate; cross-model-family mutant review; PR-as-receipt; pruning redundant unit tests).
    - **Phase 3 (Quarter 2+): Frontier R&D & Continuous Hardening** (tracking Rattle/AnTT, Lean 4 verified kernels, Aeneas, `verify-rust-std`, deterministic simulation testing/chaos loops, shrinking TCB over time).
    - Agent-Specific Integration Playbook: concrete config patterns for **Claude Code**, **Codex**, and **Pi** (skills, hooks/extensions, base-branch review rules, CI enforcement).
    - Sample Snippets: `REVIEW.md` template, diff-triggered checklist YAML/MD, GitHub Actions CI workflow template (empirical + mutation + `trust-gate.mjs` + observe/enforce commit gate), `// TRUSTED:` policy, PR Verification Receipt template.
    - Metrics Dashboard & Exit Gates per phase (revert rate, escaped bug rate, raw/post-verification/final recall, mutation score, proof coverage vs. TCB surface area, verification latency, flake rate).

- [ ] **Step 2: Verify completeness and cross-links**
  - Verify all sections, agent playbooks (Claude Code, Codex, Pi), exit gates, and links back to `verifying-agent-code-at-scale.md` and `interactive-guide.html`.

---

### Task 3: Build `docs/interactive-guide.html`

**Files:**
- Create: `docs/interactive-guide.html`

**Interfaces:**
- Consumes: Research content, metrics, tool catalog, and Phases 0–3 from Tasks 1 & 2.
- Produces: Single self-contained offline HTML guide.

- [ ] **Step 1: Design & implement the self-contained HTML/CSS/SVG/JS application**
  - Features required by spec:
    1. Sticky top header + sidebar/section nav + smooth scroll + **Light/Dark theme toggle** (persisted in `localStorage` with `prefers-color-scheme` default) + subtle typography & clean technical-research aesthetic.
    2. **Hero & Key Metrics Strip** (Anthropic ~90% agent-authored, >7× PRs & ~2/3 revert drop, up to +10 pts rubric grader, Rattle 230k+ Mathlib theorems, PDD Kit 4 failure modes).
    3. **Interactive Verification Spectrum & Trust Matrix** (clickable SVG positioning 12+ techniques across Guarantee Strength vs. Adoption/Proof Cost vs. Agent Automation Leverage, updating a rich inspector card).
    4. **Interactive Four Failure Modes Explorer** (Plans aren't binding, Tests check what was built, Line-by-line review doesn't scale, Vibe verification — each with concrete symptom, example, and mitigation).
    5. **Interactive Architecture Diagrams** (inline crisp SVGs with clickable nodes + animated flow mode + step-through controls):
       - **Claude Code Closed Verification Loop** (Change → Local cheap checks → `verify` skill E2E/Property/Diff → 3-round retry/escalate → Base-branch `REVIEW.md` & diff-triggered checklist → Commit Gate `off`/`observe`/`enforce` → Historical Incident Eval → Rules/Hooks & Pruning).
       - **PDD Kit Spec-Refinement, SPOT & TCB Workflow** (Plain-language Intent → Decision Cards → Intent Artifact → 2 Independent Spec Reviewers → Human Sign-Off → Prove Loop + 2 Adversaries + Mutant Check + Cross-Model Equivalent Review → `// TRUSTED:` TCB + `trust-gate.mjs` → PR-as-Receipt & CI).
       - **Rattle End-to-End Verification Pipeline** (Rattle Source `[trusted frontend]` → MIR Formal Semantics → AnTT Proof Obligations `[fast + Aeneas-verified slow kernel]` → Verified Self-Hosted O3 Backend → x86-64 Linux ELF Bytes → Formal x86/Linux Model `[tested vs real hardware]` + Threat Model Caveat toggle showing trusted vs. verified boundaries!).
    6. **Interactive Risk-to-Verification Recommender** (dropdowns/chips for Domain, Language Stack, Risk Tier, Concurrency/Protocol, Agent Harness → dynamically outputs recommended Empirical Layer, Formal Layer, TCB Strategy, Recommended Tools, and Agent Integration Steps).
    7. **Filterable & Searchable Industry Landscape Explorer** (search box + category pills: Formal Verification, Model Checking, Static Analysis, Property/Diff Testing, Mutation Testing, DST/Chaos, Agentic Verification — table/card view with repo stars, license, language, primary strength, key tradeoff, and verified GitHub/source links).
    8. **Interactive Phased Rollout Explorer (Phases 0–3)** (selectable timeline tabs showing timeline, goals, concrete deliverables, exit gates, metrics, owners, and interactive checkable readiness checklist saved in `localStorage`).
    9. **Footer / Caveats & Verified Sources Drawer** listing exact primary URLs and dates.

- [ ] **Step 2: Run automated verification suite**
  - Python script checks:
    - File exists & valid UTF-8 HTML5 structure
    - Zero external `<script src="http`, `<link href="http`, `<img src="http`, or `@import url(http`
    - Balanced key tags and valid inline `<svg>` elements
    - All referenced internal IDs in JS match real DOM `id` attributes
  - Node.js syntax check on extracted inline `<script>` (`new Function(js)`).
  - Run headless browser screenshot/error check if Playwright/Chrome is available (otherwise report cleanly what was checked).

---

### Task 4: Final Cross-Artifact Audit & Summary

- [ ] **Step 1: Verify all three deliverables and design spec alignment**
  - Check `ls -lh docs/` and run a consolidated verification check confirming all cross-links, facts, caveats, and HTML/JS checks pass with exit 0.
- [ ] **Step 2: Present concise summary with file paths and verification results.**
