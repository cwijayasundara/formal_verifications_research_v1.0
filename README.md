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

- `reference/` — ProofLab: a Rust crate with in-place Verus contracts and SPOTs for pricing, a TLA+/TLC-checked auth token state machine with trace replay, property/differential/mutation checks, trust gate, seeded-defect benchmark, PR receipt, and verification scripts — plus Phase 3 DST, seeded boundary fuzzing, TCB audit, Python/TypeScript parity harnesses, and a deterministic maintainability-sensor demo (lint thresholds/guidance, dependency rules, coverage-mutation gap report, cargo-mutants querying, sensor history/trends).
- `reference/scenarios/` — business invariants that span services, tested under reordering, duplication and crashes. In the first scenario, per-service contract tests catch **3/6** seeded defects and whole-system checks catch **6/6** ([details](reference/scenarios/README.md)).
- `prover/` — an agent-friendly contract/VC prover for a pure Python + TypeScript subset: shared JSON IR, Python `ast` and TypeScript compiler API frontends, SMT-LIB2 → Z3, opaque-by-default calls with `--unfold`, declaration-level cache, deterministic JSON diagnostics, and a Rattle-adapted `THREAT_MODEL.md`.
- `plugins/formal-verification/` — a Claude Code plugin implementing the intent-first formal verification workflow: 13 commands, 6 specialist agents, a commit gate, deterministic evidence and verdict scripts (`PROVEN` / `PARTLY PROVEN` / `NOT PROVEN`), references, tests, and a local marketplace manifest at `.claude-plugin/marketplace.json`.
- `reference/polyglot/` — a cart pilot with one plan and two languages: Python proved with Nagini, TypeScript with LemmaScript + Dafny (`bash reference/scripts/polyglot-check.sh`). Verdict: PARTLY PROVEN, because both plan reviewers were from one model family.
- `docs/` — white paper, interactive guide, sourced research synthesis, implementation plan, SVG figures, and Superpowers design/plan notes.
- VS Code / tooling and CI guardrails: `REVIEW.md`, `AGENTS.md`, `.github/workflows/verification.yml`.

## Measured results (ProofLab, 2026-12-20; Phase 3 added 2026-12-21; maintainability sensors added 2026-12-22)

- Seeded defects: **8/12** detected by the durable empirical layer → **12/12** with the formal layer; clean baseline passes every stage. Restoring the example tests that were pruned as redundant lifts the empirical layer to **9/12**, which is the fairer comparison.
- Verus: **14 verified, 0 errors** in ProofLab (+2,408 verified in `vstd`); 7 SPOTs; 0 proof escapes.
- TLA+/TLC: **49 distinct states**, depth 9, 0 invariant violations; **95 traces / 332 steps / 0 divergences** replayed.
- Spec-clause mutation: **9/9 killed**, 0 survived.
- Code mutation (`cargo-mutants`): 19 tested, **18 caught**, 1 unviable, 0 missed (pricing 0 mutants due `verus!` macro blind spot, reported honestly).
- Trust gate: 1 verified source, 2 trusted boundaries (**3** since 2026-12-30), 0 escapes; tests pruned 28 → 24 after proofs superseded examples.
- Phase 3: Rust 32 tests; Python **26 tests** and TypeScript **26 tests** (Hypothesis/fast-check 800 generated cases/runs each; TLA+ trace replay 95 traces / 332 steps); DST seed 42/100 steps identical `trace_hash=e4c23079b3050775` / `final_digest=3972e90693deaa90` in Rust/Python/TS; 200-seed sweep 705 write failures, 2,510 reloads, 0 violations; boundary fuzz 0 failures (Rust 10k, Python/TS 2k iterations); TCB report 6 trusted items / 81 trusted LoC / 1,797 source LoC (ratio 0.045075). Honest scope: demo token service and parsers, no hosted 24/7 fuzzing, no in-place proofs for these Python/TS ports (`docs/phase3-rd-watchlist.md`).
- Stronger empirical tests (2026-12-30): boundary cases come from the input limits in the pricing plan, and the legacy oracle no longer calls the code it checks. Detection by the empirical tests: **11/12** held-out defects (10/12 before) and **10/12** known defects (8/12 before); 12/12 with the formal layer. A gain of one held-out defect is weak evidence. The coverage gap was measured again: 2 of 167 changes unnoticed, both harmless. Current counts: Rust **40** tests, Python **37**, TypeScript **36**; 13 checklist items; TCB report 9 trusted items / 117 trusted LoC / 1,990 source LoC (ratio 0.058794). Details: [`reference/RESULTS.md`](reference/RESULTS.md).
- Polyglot contract prover (`prover/`): **96 tests**; Python and TypeScript pricing examples **3/3 proved** each with identical canonical IR parity; 3 seeded defects per language caught with counterexamples; cache and opaque/unfold behavior tested. Honest scope: pure Int/Bool subset, Z3 trusted oracle (no proof certificates), `prover/THREAT_MODEL.md` (`prover/RESULTS.md`).
- Planning plane (`plugins/formal-verification/scripts/plan.py`, 2026-12-29): plan gate **13** fixture tests (9 **NOT PROVEN**, 2 **PARTLY PROVEN**, 1 **PROVEN**, 1 take-stability); refuted twin `apply_coupon(101, 10) == 91` rejected by Verus, **`refuted: 1/1`**; approved `pricing` and `auth` pilot plans validate (**3** tests); plugin scripts **94** tests and plugin structure **9** tests; `ci-local: ok`.
- Maintainability sensors (`reference/scripts/sensors.py`, 2026-12-22): **8 tests**; size, complexity, layer and cycle limits pass on 23 Python and TypeScript files (0 findings, 0 exceptions); measured coverage gap: **0 of 144** small code changes go unnoticed in six Python and TypeScript files (12 before tests were added); cargo-mutants report reads actual outcomes (`tested=19 caught=18 missed=0 unviable=1`, `src/pricing.rs` 0 mutants). Honest scope: small files only, no LLM inferential review, no durable sensor history (`reference/RESULTS.md`).

All figures are reproducible from [`reference/RESULTS.md`](reference/RESULTS.md) and [`prover/RESULTS.md`](prover/RESULTS.md). Seeded defects/checklist items are synthetic demonstration artifacts, not production incident data.

## Contributing

Contributions are welcome, and you do not need a formal-methods background. The easiest way in is to describe an invariant you have seen break between services. See [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Authors & contributors

- **Chaminda Wijayasundara** ([@cwijayasundara](https://github.com/cwijayasundara)) — author: research direction, white paper, architecture, review and approval.
- **pi** ([https://pi.dev/](https://pi.dev/)) — AI contributor: implementation, proofs, harness, plugin, interactive guide, and verification runs. Model: `accounts/fireworks/models/deepseek-v4p1-flash-1214` (medium), provider Fireworks AI ([https://fireworks.ai/](https://fireworks.ai/)).

See [`AUTHORS.md`](AUTHORS.md) for details.

## How to test

Run everything from the repository root.

> **Plan approval (2026-12-30):** the author approved the pricing plan again after its input limits were added. If the plan changes later, `plan-pilot.test.py` fails and `ci-local.sh` stops there until a person approves it again.

### Prerequisites

| Tool | Version / notes | Used by |
| --- | --- | --- |
| Rust (`cargo`, `rustup`) | toolchain `1.100.1` for Verus; stable cargo for the crate | `reference/`, `verify.sh`, Verus |
| Node.js + npm | 26+ | `reference/ts/`, `prover/ts/`, `scripts/*.mjs` |
| Python | 3.15+ | `reference/python/`, `prover/`, plugin tests, Python check scripts |
| Java | OpenJDK 21 (`JAVA_HOME` or Homebrew `openjdk@21`) | TLA+/TLC (`run-tlc.sh`) |
| `claude` CLI | optional, only for `claude plugin validate` | plugin validation |
| `cargo-mutants` | installed by Homebrew on first `mutate-code.sh` run | code mutation |

One-time setup (downloads pinned Verus + `tla2tools.jar` into git-ignored `.tools/`):

```bash
bash reference/scripts/fetch-tools.sh
```

Notes:
- `fetch-tools.sh` is macOS arm64-oriented. On Linux, the CI workflow downloads the Linux Verus archive and TLA+ jar itself (`.github/workflows/verification.yml`).
- Python dependencies (`hypothesis==6.177.1`) are installed automatically into `.tools/py-venv` by `verify-py.sh` on first run.
- TypeScript dependencies are installed automatically with `npm ci` by `verify-ts.sh` (`reference/ts/`) and `verify-prover.sh` (`prover/ts/`) when `node_modules` is missing. `prover/ts` pins `typescript@5.9.3`; `reference/ts` pins `typescript@7.1.2`.
- Z3 is the binary shipped with the Verus toolchain at `.tools/verus-arm64-macos/z3`; override with `Z3_BIN=/path/to/z3` for the prover.

### 1. Full verification (run this first)

A complete verification of the repository has three parts:

```bash
# A. Harness, formal proofs, prover, sensors, mutation, and CI gates
bash reference/scripts/ci-local.sh

# B. Claude Code plugin workflow tests
python3 -m unittest discover -s plugins/formal-verification/scripts/tests
python3 plugins/formal-verification/tests/test_plugin.py

# C. Docs & interactive-guide checks (run the block in §4)
```

Expected green markers:

| Check | Expected |
| --- | --- |
| Local CI | exit 0 and final line `ci-local: ok`, after a list of the seconds each step took; full log in git-ignored `reference/RESULTS-ci.log` |
| Rust harness | `verify.sh` passes (fmt, clippy `-D warnings`, **40 tests**) |
| Polyglot harnesses | Python **37 tests**, TypeScript **36 tests**; cross-language DST parity |
| Contract prover | **96 tests**; clean/buggy example CLI checks pass |
| Maintainability sensors | **8 tests**; clean baseline pass on 23 Python and TypeScript files (0 findings, 0 exceptions); measured coverage gap: **0 of 144** small code changes go unnoticed in six Python and TypeScript files (12 before tests were added); cargo-mutants report `19 tested / 18 caught / 0 missed / 1 unviable` |
| Formal layer | Verus `verification results:: 14 verified, 0 errors` for `prooflab` (+`2408 verified, 0 errors` for `vstd`); TLC **49 distinct states**, depth **9**; trace replay **95 traces / 332 steps / 0 divergences**; spec mutation **9/9 killed**; seeded defects **8/12 → 12/12** (**9/12** with the pruned examples restored), measured before the tests changed on 2026-12-30; since then **10/12 → 12/12** |
| Gates & hygiene | stamp gate **7/7**, receipt **4/4**, trust gate **6/6**, TCB audit **6/6**, diff checklist **6/6**; code mutation **18 caught / 1 unviable / 0 missed** |
| DST & fuzzing | `trace_hash=e4c23079b3050775 final_digest=3972e90693deaa90 (rust=python=ts)`; 200-seed sweep **705 write failures / 2,510 reloads / 0 violations**; boundary fuzz **0 failures** |
| Plugin tests | `Ran 217 tests ... OK` (scripts) and `Ran 11 tests ... OK` (structure) |
| Docs & guide | `docs check: ok` (local links, anchors, HTML balance, inline JS) |

`ci-local.sh` runs, in order: stamp-gate tests, Rust `verify.sh`, Python and TypeScript harnesses, prover verification, plugin tests, plan boundary check and pilot plan tests, coverage-matrix tests, eval-layers tests, polyglot pilot proofs, Rust DST replay, boundary fuzz, cross-language DST parity, checklist and receipt tests, maintainability sensor tests/run/gap report, cross-service scenarios, trust-gate tests and trust gate, TCB audit tests and report check, receipt check, TLC model check, spec mutation, refuted twin, seeded layered evaluation, code mutation + sensor mutation report, and Verus verification. It stops at the first step that fails. It does **not** run the docs checks (part C), so run those too for a full verification. A cold run can take several minutes because of Verus and `cargo-mutants`.

### 2. Test the polyglot contract prover (`prover/`)

```bash
# Full prover suite: 96 unittest tests + clean/buggy example CLI checks
bash prover/scripts/verify-prover.sh
# Expected: "Ran 96 tests ... OK" then "verify-prover: ok"
```

Manual checks (run from repo root):

```bash
# Clean pricing examples: exit 0, 3/3 functions proved
PYTHONPATH=prover .tools/py-venv/bin/python prover/proofcheck.py prover/examples/python/pricing.py --no-cache --json
PYTHONPATH=prover .tools/py-venv/bin/python prover/proofcheck.py prover/examples/ts/pricing.ts --no-cache --json

# Seeded-defect examples: exit 1, counterexamples with parameter values
PYTHONPATH=prover .tools/py-venv/bin/python prover/proofcheck.py prover/examples/python/buggy_pricing.py --no-cache --json
PYTHONPATH=prover .tools/py-venv/bin/python prover/proofcheck.py prover/examples/ts/buggy_pricing.ts --no-cache --json

# Controlled unfolding: show which functions were unfolded
PYTHONPATH=prover .tools/py-venv/bin/python prover/proofcheck.py prover/examples/python/pricing.py --no-cache --unfold apply_coupon

# Declaration-level cache: run 1 all cache=miss, run 2 all cache=hit
PYTHONPATH=prover .tools/py-venv/bin/python prover/proofcheck.py prover/examples/python/pricing.py --json --cache-dir .tools/prover-cache-demo
PYTHONPATH=prover .tools/py-venv/bin/python prover/proofcheck.py prover/examples/python/pricing.py --json --cache-dir .tools/prover-cache-demo
```

Expected results:

| Check | Expected |
| --- | --- |
| `pricing.py` / `pricing.ts` | exit 0, `summary.proved = 3`, `diagnostics = []` |
| `buggy_pricing.py` / `buggy_pricing.ts` | exit 1, `summary.counterexample = 3` (e.g. `total=5000`, `subtotal=100, percent=0`, `subtotal=2, percent=23`) |
| `--unfold apply_coupon` | exit 0; `order_total.unfolded = ["apply_coupon"]` |
| cache run 1 → run 2 | all `cache: "miss"` → all `cache: "hit"`, still `proved = 3` |
| unsupported input (loops, imports, strings, JS `number`, `x // 0`, …) | exit 1 with a stable diagnostic code; never `proved` |

If `.tools/py-venv` does not exist yet, run `bash reference/scripts/verify-py.sh` once, or use `python3` directly (the prover needs only the stdlib).

Exit codes: `0` all proved; `1` any counterexample/unknown/error/diagnostic; `2` usage error (missing file, unsupported extension). The default cache dir is `.tools/prover-cache`; pass `--no-cache` for high-assurance runs. Full behavior, guarantees, and limits: [`prover/README.md`](prover/README.md) and [`prover/THREAT_MODEL.md`](prover/THREAT_MODEL.md).

### 3. Test the reference harness (`reference/`) layer by layer

```bash
# Phase 0/1: fmt, clippy -D warnings, all Rust tests (40 tests)
bash reference/scripts/verify.sh

# Maintainability sensors (size, complexity and layer limits, measured coverage gap, mutation report)
python3 reference/scripts/sensors.test.py
python3 reference/scripts/sensors.py run --json
python3 reference/scripts/sensors.py gap --json
python3 reference/scripts/sensors.py mutation-report

# Phase 3 polyglot harnesses
bash reference/scripts/verify-py.sh          # 37 Python tests + trace replay
bash reference/scripts/verify-ts.sh          # tsc --noEmit + 36 TypeScript tests

# Phase 3 DST / fuzzing / parity
bash reference/scripts/dst-replay.sh --seed 42 --steps 100   # trace_hash=e4c23079b3050775 final_digest=3972e90693deaa90
bash reference/scripts/dst-replay.sh --sweep 0 200 --steps 100 # write_failures=705 reloads=2510 violations=0
bash reference/scripts/fuzz-boundary.sh --seed 1 --iterations 10000  # failures=0
bash reference/scripts/cross-language-dst.sh                  # rust=python=ts

# TCB audit, trust gate, receipt
node --test reference/scripts/tcb-audit.test.mjs              # 6/6 pass
node reference/scripts/tcb-audit.mjs --check                  # items=9 trustedLoc=117 sourceLoc=1990
node reference/scripts/trust-gate.mjs                         # 3 Rust trusted boundaries, 0 escapes
node reference/scripts/check-receipt.mjs reference/PR_RECEIPT.md  # receipt valid: 7 requirements

# Formal layer
bash reference/scripts/run-tlc.sh
python3 reference/scripts/mutate-spec.py --backend all        # 9/9 killed
python3 reference/scripts/refute-spot.py                   # refuted: 1/1 (Verus rejects apply_coupon(101, 10) == 91)
python3 reference/scripts/plan-pilot.test.py                # pilot plans validate and are approved (3 tests)
python3 reference/scripts/refute-spot.test.py               # refuted-twin injector unit tests (5 tests)
python3 reference/scripts/eval-layers.py --stage all          # 12/12 detected
bash reference/scripts/mutate-code.sh                         # 18 caught, 1 unviable, 0 missed
cd reference && PATH="../.tools/verus-arm64-macos:$PATH" cargo verus verify
```

Expected Verus output: `verification results:: 14 verified, 0 errors` for `prooflab` (plus `2408 verified, 0 errors` for `vstd`).

### 4. Test the docs & interactive guide

Run from the repo root (no network required):

```bash
python3 - <<'PY'
import pathlib, re, subprocess, tempfile
from html.parser import HTMLParser

html = pathlib.Path("docs/interactive-guide.html").read_text()
ids = set(re.findall(r'id="([^"]+)"', html))
missing = [h for h in re.findall(r'href="#([^"]+)"', html) if h not in ids]
assert not missing, f"missing guide anchors: {missing}"

class Balance(HTMLParser):
    void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
    def __init__(self):
        super().__init__()
        self.stack = []
        self.errors = []
    def handle_starttag(self, tag, attrs):
        if tag not in self.void:
            self.stack.append(tag)
    def handle_endtag(self, tag):
        if tag in self.void:
            return
        if tag in self.stack:
            while self.stack and self.stack[-1] != tag:
                self.errors.append(("unclosed", self.stack.pop()))
            if self.stack:
                self.stack.pop()
        else:
            self.errors.append(("stray", tag))

parser = Balance()
parser.feed(html)
assert not parser.errors and not parser.stack, (parser.errors[:3], parser.stack[:3])

markdown_files = [
    "README.md", "reference/README.md", "prover/README.md",
    "plugins/formal-verification/README.md",
    "docs/verifying-agent-code-at-scale.md", "docs/implementation-plan.md",
    "docs/formal-verification-whitepaper.md", "docs/linkedin-white-paper-draft.md",
    "docs/phase3-rd-watchlist.md",
]
for md in markdown_files:
    base = pathlib.Path(md).parent
    for link in re.findall(r'\]\(([^)]+)\)', pathlib.Path(md).read_text()):
        if link.startswith(("http", "#", "mailto:")):
            continue
        target = link.split("#")[0]
        if target:
            assert (base / target).resolve().exists(), f"{md}: broken link {link}"

script = re.search(r'<script[^>]*>(.*?)</script>', html, re.S).group(1)
with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as handle:
    handle.write(script)
    temp_path = handle.name
subprocess.run(["node", "--check", temp_path], check=True)
assert pathlib.Path("docs/figures/fig-07-planning-plane.svg").exists(), "missing docs/figures/fig-07-planning-plane.svg"
assert "./figures/fig-07-planning-plane.svg" in pathlib.Path("docs/formal-verification-whitepaper.md").read_text(), "paper does not link fig-07"
print("docs check: ok (local links, anchors, HTML balance, inline JS)")
PY
```

Expected: `docs check: ok (local links, anchors, HTML balance, inline JS)` and exit code 0. This checks local Markdown links in the README/reference/prover/plugin/source docs, interactive-guide anchors and HTML tag balance, and the guide's inline JavaScript syntax via `node --check`. It does not execute the guide in a browser; open `docs/interactive-guide.html` directly to spot-check the interactive exhibits offline.

### 5. Test the Claude Code plugin

```bash
python3 -m unittest discover -s plugins/formal-verification/scripts/tests
python3 plugins/formal-verification/tests/test_plugin.py
# Optional, requires the Claude CLI:
claude plugin validate --strict --profile directory plugins/formal-verification
```

Expected: `Ran 217 tests ... OK` and `Ran 11 tests ... OK`; validation succeeds if the Claude CLI is installed.

### 6. Troubleshooting

- **`Z3 binary not found`**: run `bash reference/scripts/fetch-tools.sh` or pass `--z3 /path/to/z3` / set `Z3_BIN`.
- **Verus toolchain missing**: `rustup toolchain install 1.100.1-aarch64-apple-darwin --profile minimal`.
- **TLC fails to start**: install OpenJDK 21 and set `JAVA_HOME`, or `brew install openjdk@21`.
- **Offline `npm ci` fails**: run the relevant script once with network access so `reference/ts/node_modules` and `prover/ts/node_modules` are populated (both git-ignored).
- **`cargo-mutants` missing**: `brew install cargo-mutants` (on Linux, `cargo install cargo-mutants --locked`).
- **Suspicious prover cache result**: rerun with `--no-cache` (the cache directory is trusted storage; see `prover/THREAT_MODEL.md`).

### 7. Where to read results

- Rust harness and Phase 0–3 measurements: [`reference/RESULTS.md`](reference/RESULTS.md) (log: `reference/RESULTS-ci.log`).
- Polyglot contract prover measurements: [`prover/RESULTS.md`](prover/RESULTS.md).
- R&D watchlist and exit-gate status: [`docs/phase3-rd-watchlist.md`](docs/phase3-rd-watchlist.md).

## License

Copyright 2026 Chaminda Wijayasundara. Licensed under the Apache License, Version 2.0. See [`LICENSE`](LICENSE).
