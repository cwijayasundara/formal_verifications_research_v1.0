# Verifying Agent-Generated Code at Scale — Design Doc

**Date:** 2026-12-20
**Status:** Approved

## Intent & Why

Engineering teams increasingly delegate code authoring to coding agents (Claude Code, Codex, Pi). Reviewing every line manually does not scale. Teams need a grounded, evidence-backed research package and practical adoption blueprint uniting **empirical verification** and **formal verification**.

## Goals

- Deeply analyze four primary references:
  - GitHub Next PDD Kit project page (`https://githubnext.com/projects/pdd-kit/`)
  - GitHub Next PDD Kit repo (`https://github.com/githubnext/pdd-kit`)
  - Anthropic Claude Code team blog (`https://claude.dev/blog/how-the-claude-code-team-thinks-about-verification/`)
  - Anthropic Rattle repo (`https://github.com/anthropics/rattle/tree/main`)
- Conduct industry-wide research into how other teams and ecosystems verify agent-generated and high-assurance code at scale.
- Produce a stack-agnostic phased team blueprint covering empirical verification first, selective formal verification second, and frontier R&D.
- Deliver a comprehensive, self-contained interactive HTML guide with inline SVG diagrams and interactive explorers.

## Non-Goals

- Building a runnable verification CLI or proof harness for a specific repo (none exists in this workspace).
- Claiming Rattle is production-ready (it is explicitly an unmaintained, unaudited research preview whose frontend-to-MIR translation is trusted).
- Relying on external CDN dependencies for the interactive HTML.

## Anti-Goals

- Fabricating benchmarks, statistics, or unsupported claims about tools.
- Treating formal verification and empirical verification as mutually exclusive rather than complementary.
- Glossing over the specification-alignment problem ("proving the wrong spec").

## Constraints

- Self-contained single-file HTML (`docs/interactive-guide.html`) with inline CSS, JS, and SVG; light/dark mode toggle.
- Primary sources cited accurately with exact facts pulled from fetched content.
- Workspace has no git repository and no existing application code; all deliverables live under `docs/`.

## Approaches Considered

1. **Stack-agnostic phased team blueprint + interactive standalone HTML (Chosen):** Delivers maximum reusability across TypeScript, Python, Rust, and agent harnesses (Claude Code, Codex, Pi).
2. **Single-language runnable PoC repo:** Would require inventing an arbitrary target app and narrowing scope away from industry-wide research.
3. **Markdown-only report:** Would miss the requested interactive diagrams and explorers.

## Deliverables

1. `docs/verifying-agent-code-at-scale.md` — Full research synthesis, primary-source deep dives, industry landscape matrix, and risk-tiered verification framework.
2. `docs/implementation-plan.md` — Phased org adoption roadmap (Phases 0–3) with owners, exit gates, metrics, CI/hook patterns, and agent-specific notes (Claude Code, Codex, Pi).
3. `docs/interactive-guide.html` — Self-contained interactive visual guide featuring:
   - Verification Spectrum & Trust Matrix
   - Interactive Risk-to-Verification Recommender
   - Interactive architecture diagrams for Claude Code's verification loop, PDD Kit's spec-refinement & TCB workflow, and Rattle's MIR → AnTT → verified x86 pipeline
   - Filterable Industry Landscape Explorer
   - Phased Rollout Explorer
   - Light/dark theme toggle and responsive navigation

## Left to the Builder

Visual palette, exact SVG layout geometry, typography, section copy polish, and JS state structure inside `docs/interactive-guide.html`.
