# Formal Verification in the Agent Era

A research package, formal-verification white paper, runnable reference harness (ProofLab), and Claude Code plugin about establishing justified trust in agent-generated code through layered empirical and formal verification.

## Read / release artifacts

- **White paper (text):** [`docs/formal-verification-whitepaper.md`](docs/formal-verification-whitepaper.md) — *From Vibe Verification to Mathematical Proof: Building Formally Verified Systems in the Agent Era*
- **Interactive white paper (single-file HTML, offline):** [`docs/interactive-guide.html`](docs/interactive-guide.html)
- **Research synthesis:** [`docs/verifying-agent-code-at-scale.md`](docs/verifying-agent-code-at-scale.md)
- **Phased implementation roadmap:** [`docs/implementation-plan.md`](docs/implementation-plan.md)
- **ProofLab reference harness and measured results:** [`reference/README.md`](reference/README.md) · [`reference/RESULTS.md`](reference/RESULTS.md)
- **Claude Code plugin:** [`plugins/formal-verification/README.md`](plugins/formal-verification/README.md)

## What is here

- `reference/` — ProofLab: a Rust crate with in-place Verus contracts and SPOTs for pricing, a TLA+/TLC-checked auth token state machine with trace replay, property/differential/mutation checks, trust gate, seeded-defect benchmark, PR receipt, and verification scripts — plus Phase 3 DST, seeded boundary fuzzing, TCB audit, and Python/TypeScript parity harnesses.
- `prover/` — an agent-friendly contract/VC prover for a pure Python + TypeScript subset: shared JSON IR, Python `ast` and TypeScript compiler API frontends, SMT-LIB2 → Z3, opaque-by-default calls with `--unfold`, declaration-level cache, deterministic JSON diagnostics, and a Rattle-adapted `THREAT_MODEL.md`.
- `plugins/formal-verification/` — a Claude Code plugin implementing the intent-first formal verification workflow: 9 commands, 6 specialist agents, deterministic evidence and verdict scripts (`PROVEN` / `PARTLY PROVEN` / `NOT PROVEN`), references, tests, and a local marketplace manifest at `.claude-plugin/marketplace.json`.
- `docs/` — white paper, interactive guide, sourced research synthesis, implementation plan, SVG figures, and Superpowers design/plan notes.
- VS Code / tooling and CI guardrails: `REVIEW.md`, `AGENTS.md`, `.github/workflows/verification.yml`.

## Measured results (ProofLab, 2026-12-20; Phase 3 added 2026-12-21)

- Seeded defects: **8/12** detected by the durable empirical layer → **12/12** with the formal layer; clean baseline passes every stage.
- Verus: **14 verified, 0 errors** in ProofLab (+2,408 verified in `vstd`); 7 SPOTs; 0 proof escapes.
- TLA+/TLC: **49 distinct states**, depth 9, 0 invariant violations; **95 traces / 332 steps / 0 divergences** replayed.
- Spec-clause mutation: **9/9 killed**, 0 survived.
- Code mutation (`cargo-mutants`): 19 tested, **18 caught**, 1 unviable, 0 missed (pricing 0 mutants due `verus!` macro blind spot, reported honestly).
- Trust gate: 1 verified source, 2 trusted boundaries, 0 escapes; tests pruned 28 → 24 after proofs superseded examples.
- Phase 3: Rust 32 tests; Python **21 tests** and TypeScript **21 tests** (Hypothesis/fast-check 800 generated cases/runs each; TLA+ trace replay 95 traces / 332 steps); DST seed 42/100 steps identical `trace_hash=e4c23079b3050775` / `final_digest=3972e90693deaa90` in Rust/Python/TS; 200-seed sweep 705 write failures, 2,510 reloads, 0 violations; boundary fuzz 0 failures (Rust 10k, Python/TS 2k iterations); TCB report 6 trusted items / 81 trusted LoC / 1,815 source LoC (ratio 0.044628). Honest scope: demo token service and parsers, no hosted 24/7 fuzzing, no in-place proof backend for Python/TS (`docs/phase3-rd-watchlist.md`).
- Polyglot contract prover (`prover/`): **43 tests**; Python and TypeScript pricing examples **3/3 proved** each with identical canonical IR parity; 3 seeded defects per language caught with counterexamples; cache and opaque/unfold behavior tested. Honest scope: pure Int/Bool subset, Z3 trusted oracle (no proof certificates), `prover/THREAT_MODEL.md` (`prover/RESULTS.md`).

All figures are reproducible from [`reference/RESULTS.md`](reference/RESULTS.md). Seeded defects/checklist items are synthetic demonstration artifacts, not production incident data.

## Authors & contributors

- **Chaminda Wijayasundara** ([@cwijayasundara](https://github.com/cwijayasundara)) — author: research direction, white paper, architecture, review and approval.
- **pi** ([https://pi.dev/](https://pi.dev/)) — AI contributor: implementation, proofs, harness, plugin, interactive guide, and verification runs. Model: `accounts/fireworks/models/deepseek-v4p1-flash-1214` (medium), provider Fireworks AI ([https://fireworks.ai/](https://fireworks.ai/)).

See [`AUTHORS.md`](AUTHORS.md) for details.

## Quick verification

```bash
bash reference/scripts/fetch-tools.sh
bash reference/scripts/verify.sh
bash reference/scripts/verify-py.sh
bash reference/scripts/verify-ts.sh
bash reference/scripts/cross-language-dst.sh
node reference/scripts/tcb-audit.mjs --check
bash prover/scripts/verify-prover.sh
bash reference/scripts/ci-local.sh
python3 -m unittest discover -s plugins/formal-verification/scripts/tests
python3 plugins/formal-verification/tests/test_plugin.py
claude plugin validate --strict --profile directory plugins/formal-verification
```
