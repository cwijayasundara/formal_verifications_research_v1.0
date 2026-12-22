# Interactive Guide & LinkedIn Draft Refresh — Design

**Date:** 2026-12-22
**Status:** Approved in conversation

## Intent and why

Keep `docs/interactive-guide.html` and `docs/linkedin-white-paper-draft.md` in sync with the
latest research and ProofLab measurements (Phase 3, contract prover, 2026-12-22 maintainability
sensors), and make the interactive guide feel more innovative and the LinkedIn draft more
professional and current.

## Goals

- Sync both artifacts with the main white paper/synthesis: five industry patterns, maintainability
  sensors (computational vs. inferential; cadences; AI lint thresholds + self-correction guidance;
  reasoned visible suppressions; dependency rules; coupling/modularity review; coverage-mutation
  gap; sensor history/pruning), Claude Code verification nuances, honest scope limits, sources,
  and measured sensor numbers from `reference/RESULTS.md`.
- Add a polished offline **Sensor Console** interactive exhibit to `interactive-guide.html`
  using static, real sensor-driven scenarios: clean baseline, lint violation with guidance,
  reasoned suppression vs. missing reason, dependency violation, coverage illusion, and sensor
  history trends. Include scoped CSS, accessible controls, and responsive layout.
- Update guide hero badge/summary, landscape fifth-pattern card, ProofLab `v5` paragraph,
  measurements card/date, roadmap checklists, sources/footer, and open-limits wording.
- Update LinkedIn draft: add a compact sensors section, update executive summary, §2 empirical
  paragraph nuances, five patterns, v5 build paragraph, measurements table row/date, open limits,
  planes/principles, conclusion, repository artifacts, sources, and synthetic-data note.
- Keep every number matching `reference/RESULTS.md` or `prover/RESULTS.md`; no fabricated metrics.

## Non-goals / anti-goals

- No new research claims beyond the existing sourced synthesis and measured results.
- No external dependencies, CDNs, fonts, or frameworks in the interactive guide; keep it offline.
- Do not present the synthetic coverage-mutation fixture as a ProofLab measurement.
- Do not alter `reference/` code or proofs.

## Constraints

- Single-file offline HTML; inline JS must pass `node --check` after extraction.
- All local doc links must resolve.
- Only edit the two target docs (plus this design/plan).
- Work on branch `docs-guide-linkedin-refresh`; verify before claiming completion.

## How it gets built

1. Update `docs/interactive-guide.html` content/JS/CSS and Sensor Console.
2. Update `docs/linkedin-white-paper-draft.md` in parallel structure.
3. Verify: extract inline script and `node --check`; validate local links; grep key numbers against
   `reference/RESULTS.md`; confirm offline (no new external URLs beyond source links).
