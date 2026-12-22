# ProofLab Phase 3 (Rust + Python + TypeScript) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the Phase 3 continuous-hardening demonstration (DST, deterministic fuzzing, TCB audit, R&D watchlist) for Rust plus Python and TypeScript parity harnesses, with truthful measured documentation.

**Architecture:** A shared SplitMix64/FNV-1a deterministic core is reimplemented in Rust (`src/rng.rs`), Python (`prooflab/rng.py`), and TypeScript (`src/rng.ts`) so the same `(seed, steps)` yields identical DST hashes across all three languages. Each language mirrors the same pricing/auth/boundary modules, property/differential tests, TLA+ trace replay, seeded DST simulator, and boundary fuzzer. A Node `tcb-audit` script scans all three languages into a deterministic report, and CI/nightly workflows run the bounded and enlarged budgets.

**Tech Stack:** Rust (stable + Verus unchanged), Python 3.15 + Hypothesis 6.177.1 (`.tools/py-venv`), Node 26 native TypeScript + fast-check 5.0.1 + TypeScript + @types/node (`reference/ts`), Node `node:test`, cargo, existing TLA+ traces.

**Spec:** `docs/superpowers/specs/2026-12-21-phase3-hardening-design.md` (base design + approved Python/TypeScript addendum)

## Global Constraints

- No new `assume`/`admit`/`sorry`/`axiom`/`external_body`/`unsafe` in any source; no new `// TRUSTED:` / `# TRUSTED:` items except the two mirrored Python/TS boundary annotations; existing Rust `TRUSTED` items stay exactly 2.
- No changes to `reference/src/pricing.rs`, `reference/verification/tla/`, `reference/scripts/trust-gate.mjs`, or existing tests' assertions.
- No new Rust crate dependencies (stdlib only in new modules).
- Deterministic tests only: no sleeps, no blind retries, no unseeded randomness. Hypothesis uses `derandomize=True`; fast-check uses fixed `seed`; DST/fuzz use SplitMix64.
- Python/TS must mirror Rust u64 semantics: u64 parsing = optional leading `+` then ASCII digits only, value `<= 2^64-1`; `normalize_coupon_code` = trim + ASCII uppercase only; timestamps use u64 arithmetic (bigint in TS).
- New scripts are `bash` + `set -euo pipefail`.
- Docs claims must match measured results in `reference/RESULTS.md` only (REVIEW.md DOC-1).
- Existing verification must stay green: `bash reference/scripts/verify.sh`, `bash reference/scripts/trust-gate.mjs`, `cd reference && PATH="../.tools/verus-arm64-macos:$PATH" cargo verus verify`, `bash reference/scripts/ci-local.sh`.

## Review Focus

- Unicode/whitespace edge cases in `parseCouponPercent`/`normalizeCouponCode` (e.g., non-ASCII uppercase, tabs, `%` repeated) must behave identically in all three languages and never panic/throw uncaught.
- `decodeRule` must reject malformed inputs that Python/JS parsers would otherwise accept (`"1_0:5"`, `"+ 5:1"`, `"-1:2"`, values `> u64::MAX`, extra/fewer colons, leading zeros are accepted).
- DST reload after a failed write may legitimately roll back in-memory state to the last persisted snapshot; terminal-state non-resurrection only applies without a reload, and this distinction must not be coded as a false violation.
- Python/TS `auth` overflow and expiry-boundary (`now >= expires_at`) must match Rust exactly, including `refresh` after expiry marking `Expired`.
- `tcb-audit` LoC counting must not crash or mis-count on annotations at EOF, nested braces/strings, Python multi-line blocks, CRLF files, or empty source roots; `--check` must fail on any byte-level difference in computed totals/items.
- Cross-language DST hash encoding must be byte-identical: unsigned 64-bit little-endian encoding, sorted token ids, same RNG call order for every op (including `persist` calls and `below` calls).

---

### Task 1: Rust seeded RNG + DST simulator

**Files:**
- Create: `reference/src/rng.rs`
- Create: `reference/src/dst.rs`
- Create: `reference/tests/dst.rs`
- Create: `reference/src/bin/dst-replay.rs`
- Create: `reference/scripts/dst-replay.sh`
- Modify: `reference/src/lib.rs` (add `pub mod rng;` and `pub mod dst;`)

**Interfaces:**
- Consumes: `crate::auth::{AuthError, Role, Token, TokenState}`
- Produces: `rng::{SplitMix64, fnv1a64_init, fnv1a64_update}`; `dst::{SimReport, SweepReport, run_seed, run_sweep}`

- [ ] **Step 1: Write failing tests in `reference/tests/dst.rs`**

```rust
use prooflab::dst::{run_seed, run_sweep};

#[test]
fn same_seed_replays_identically() {
    let a = run_seed(42, 200);
    let b = run_seed(42, 200);
    assert_eq!(a.seed, 42);
    assert_eq!(a.steps, 200);
    assert_eq!(a.trace_hash, b.trace_hash);
    assert_eq!(a.final_digest, b.final_digest);
    assert_eq!(a.write_failures, b.write_failures);
    assert_eq!(a.reloads, b.reloads);
    assert!(a.violations.is_empty());
}

#[test]
fn bounded_seed_sweep_exercises_faults_without_violations() {
    let r = run_sweep(0, 200, 100);
    assert_eq!(r.seeds, 200);
    assert!(r.violations.is_empty(), "violations: {:?}", r.violations);
    assert!(r.write_failures > 0, "expected injected write failures");
    assert!(r.reloads > 0, "expected crash/reload steps");
}

#[test]
fn different_seeds_diverge() {
    let a = run_seed(1, 100);
    let b = run_seed(2, 100);
    assert!(a.trace_hash != b.trace_hash || a.final_digest != b.final_digest);
}
```

- [ ] **Step 2: Run `cargo test --manifest-path reference/Cargo.toml --test dst` and verify it fails because `prooflab::dst` does not exist**

- [ ] **Step 3: Implement `reference/src/rng.rs`**

```rust
pub struct SplitMix64 { state: u64 }
impl SplitMix64 {
    pub fn new(seed: u64) -> Self;
    pub fn next_u64(&mut self) -> u64; // state += 0x9E3779B97F4A7C15; z=(z^(z>>30))*0xBF58476D1CE4E5B9; z=(z^(z>>27))*0x94D049BB133111EB; z^(z>>31)
    pub fn below(&mut self, n: u64) -> u64; // next_u64() % n; assert n > 0
}
pub fn fnv1a64_init() -> u64; // 0xcbf29ce484222325
pub fn fnv1a64_update(hash: u64, bytes: &[u8]) -> u64; // hash ^= b; hash *= 0x100000001b3 (wrapping)
```

- [ ] **Step 4: Implement `reference/src/dst.rs`**

```rust
pub struct SimReport {
    pub seed: u64, pub steps: u64,
    pub trace_hash: u64, pub final_digest: u64,
    pub write_failures: u64, pub reloads: u64,
    pub violations: Vec<String>,
}
pub struct SweepReport {
    pub seeds: u64, pub steps_per_seed: u64,
    pub write_failures: u64, pub reloads: u64,
    pub violations: Vec<(u64, String)>,
}
pub fn run_seed(seed: u64, steps: u64) -> SimReport;
pub fn run_sweep(start_seed: u64, count: u64, steps: u64) -> SweepReport;
```

Exact algorithm (must match Python/TS tasks 4 and 6):
- State: `clock = 1000u64`, `rng = SplitMix64::new(seed)`, `tokens: BTreeMap<u8, Token>`, `disk: BTreeMap<u8, Token>`, `write_failures = 0`, `reloads = 0`, `terminal_ids: BTreeSet<u8>`, `trace_hash = fnv1a64_init()`.
- `persist()`: if `rng.below(10) == 0 { write_failures += 1 } else { disk = tokens.clone() }`.
- Each step: `op = rng.below(8)` then:
  - `0` Issue: `id = rng.below(4) as u8; ttl = 1 + rng.below(5);` if `Token::issue(id, Role::User, clock, ttl)` is `Ok(t)` insert into `tokens` and `persist()`.
  - `1` Activate / `2` Refresh (`ttl = 1 + rng.below(4)`) / `3` Revoke / `4` ExpireIfDue: only if `tokens` non-empty; `idx = rng.below(tokens.len() as u64)`; `id` = idx-th key in sorted order; on success (or `expire_if_due == true`) `persist()`. Refresh uses `(clock, ttl)`.
  - `5` Tick: `clock += 1 + rng.below(3)`.
  - `6` Reload: `tokens = disk.clone(); terminal_ids.clear(); reloads += 1`.
  - `7` Persist-only: `persist()`.
- After each step: for each token in sorted id order: check `tok.is_usable(clock) == (tok.state == Active && clock < tok.expires_at)`; if `op != 6` and `terminal_ids.contains(&id)` then state must be `Revoked` or `Expired`; if `op != 6`, insert ids with state `Revoked`/`Expired` into `terminal_ids`. Violations push `"step {step}: ..."`.
- Trace hash per step (bytes passed to `fnv1a64_update` in order): `op` (1 byte), `clock` (8 bytes LE), `tokens.len() as u8` (1 byte), then for each token sorted by id: `id` (1), `state_code` (Issued=0, Active=1, Revoked=2, Expired=3) (1), `expires_at` (8 bytes LE).
- `final_digest`: FNV over the same sorted token encoding without op/clock/len.
- `run_sweep`: loop `s in start_seed..start_seed+count`, call `run_seed(s, steps)`, sum `write_failures`/`reloads`, collect each violation as `(s, msg)`.

- [ ] **Step 5: Implement `reference/src/bin/dst-replay.rs`**

Args: `--seed N`, `--steps M`, or `--sweep START COUNT` (with `--steps M`, default `--seed 42`, `--steps 100`). Single output line: `dst-replay seed=<s> steps=<n> trace_hash=<16 hex> final_digest=<16 hex> write_failures=<n> reloads=<n> violations=<v>`; sweep: `dst-sweep seeds=<count> steps=<steps> write_failures=<n> reloads=<n> violations=<v>`. Print violations to stderr and exit 1 if any.

- [ ] **Step 6: Implement `reference/scripts/dst-replay.sh`**

`#!/usr/bin/env bash` + `set -euo pipefail`, resolve `reference` dir from script path, `cd "$reference"`, `exec cargo run --quiet --bin dst-replay -- "$@"`.

- [ ] **Step 7: Run `cargo test --manifest-path reference/Cargo.toml --test dst` and `bash reference/scripts/dst-replay.sh --seed 42 --steps 100`; expect all pass and a `dst-replay ...` line**

- [ ] **Step 8: Commit**

```bash
git add reference/src/rng.rs reference/src/dst.rs reference/src/lib.rs reference/tests/dst.rs reference/src/bin/dst-replay.rs reference/scripts/dst-replay.sh
git commit -m "feat: add Rust DST simulator and seed replay"
```

---

### Task 2: Rust deterministic boundary fuzzer

**Files:**
- Create: `reference/src/fuzz.rs`
- Create: `reference/tests/fuzz_boundary.rs`
- Create: `reference/src/bin/fuzz-boundary.rs`
- Create: `reference/scripts/fuzz-boundary.sh`
- Modify: `reference/src/lib.rs` (add `pub mod fuzz;`)

**Interfaces:**
- Consumes: `prooflab::boundary::{decode_rule, encode_rule, normalize_coupon_code, parse_coupon_percent, PriceRule}`; `prooflab::rng::SplitMix64`
- Produces: `fuzz::{FuzzFailure, FuzzReport, run_boundary_fuzz}`

- [ ] **Step 1: Write failing tests in `reference/tests/fuzz_boundary.rs`**

```rust
use prooflab::boundary::{decode_rule, encode_rule, normalize_coupon_code, parse_coupon_percent, PriceRule};
use prooflab::fuzz::run_boundary_fuzz;

#[test]
fn bounded_boundary_fuzz_is_clean() {
    let r = run_boundary_fuzz(1, 10_000);
    assert_eq!(r.iterations, 10_000);
    assert!(r.failures.is_empty(), "failures: {:?}", r.failures);
}

#[test]
fn boundary_fuzzer_is_deterministic() {
    assert_eq!(run_boundary_fuzz(7, 500).failures.len(), run_boundary_fuzz(7, 500).failures.len());
    let a = run_boundary_fuzz(7, 500);
    let b = run_boundary_fuzz(7, 500);
    assert_eq!(a.seed, b.seed);
    assert_eq!(a.iterations, b.iterations);
    assert_eq!(a.failures, b.failures);
}

#[test]
fn decode_rule_known_cases() {
    assert_eq!(decode_rule("5000:500"), Some(PriceRule { threshold_cents: 5000, fee_cents: 500 }));
    for bad in ["", "1", "1:2:3", ":2", "1:", "a:2", "1_0:2", "-1:2", " 1:2", "1:2 "] {
        assert_eq!(decode_rule(bad), None, "input {bad:?}");
    }
    assert_eq!(decode_rule(&encode_rule(PriceRule { threshold_cents: 0, fee_cents: u64::MAX })).unwrap(), PriceRule { threshold_cents: 0, fee_cents: u64::MAX });
}

#[test]
fn parse_coupon_percent_known_cases() {
    assert_eq!(parse_coupon_percent("0"), Some(0));
    assert_eq!(parse_coupon_percent("100%"), Some(100));
    assert_eq!(parse_coupon_percent(" 25 % "), Some(25));
    for bad in ["", "101", "abc", "-1", "1.5", "%", "1%%", "1_0"] {
        assert_eq!(parse_coupon_percent(bad), None, "input {bad:?}");
    }
}

#[test]
fn normalize_known_cases() {
    assert_eq!(normalize_coupon_code("  saVe10% "), "SAVE10%");
    assert_eq!(normalize_coupon_code("é"), "é");
}
```

- [ ] **Step 2: Run `cargo test --manifest-path reference/Cargo.toml --test fuzz_boundary` and verify failure (`prooflab::fuzz` missing)**

- [ ] **Step 3: Implement `reference/src/fuzz.rs`**

```rust
pub struct FuzzFailure { pub iteration: u64, pub input: String, pub invariant: String } // derive Debug, Clone, PartialEq, Eq
pub struct FuzzReport { pub seed: u64, pub iterations: u64, pub failures: Vec<FuzzFailure> } // derive Debug, Clone, PartialEq, Eq
pub fn run_boundary_fuzz(seed: u64, iterations: u64) -> FuzzReport;
```

Generator per iteration using one `SplitMix64`: alphabet `['0'..'9',':','%',' ','\t','-','+','a','z','_','é']`; `mode = rng.below(10)`; if `mode < 6`, build string of length `rng.below(25)` choosing each char with `rng.below(11)`; else build one of: `format!("{}:{}", rng.next_u64() % 100000, rng.next_u64() % 100000)`, `format!("{}{}", rng.below(120), if rng.below(2)==0 { "%" } else { "" })`, `format!("{}:{}:{}", rng.next_u64(), rng.below(5000), rng.below(500))`. Check all three invariant functions on every input; on failure add `FuzzFailure { iteration, input: shrink(input, predicate), invariant }`. `shrink` repeatedly removes one char (keeping the first failing shrink) until no single-char removal fails. Invariants:
- decode: `parts = raw.split(':').collect::<Vec<_>>()`; expected is `Some(PriceRule)` iff exactly 2 parts and both parse as u64; if `Some(rule)` then `decode_rule(&encode_rule(rule)) == Some(rule)`.
- percent: `Some(v)` implies `v <= 100`; result equals the trimmed / optional-trailing-`%` / trimmed parse of a valid u64 `<= 100`; `"N"`, `"N%"`, `" N % "` agree for sampled `0..=100`.
- normalize: equals `raw.trim().to_ascii_uppercase()` and is idempotent.

- [ ] **Step 4: Implement `reference/src/bin/fuzz-boundary.rs` and `reference/scripts/fuzz-boundary.sh`**

CLI args `--seed N` (default 1), `--iterations M` (default 10_000). Output: `fuzz-boundary seed=<s> iterations=<n> failures=<f>` plus each failure line; exit 1 if failures. Script runs `cargo run --quiet --bin fuzz-boundary -- "$@"` from `reference`.

- [ ] **Step 5: Run `cargo test --manifest-path reference/Cargo.toml --test fuzz_boundary` and `bash reference/scripts/fuzz-boundary.sh --seed 1 --iterations 10000`; expect pass**

- [ ] **Step 6: Commit**

```bash
git add reference/src/fuzz.rs reference/src/lib.rs reference/tests/fuzz_boundary.rs reference/src/bin/fuzz-boundary.rs reference/scripts/fuzz-boundary.sh
git commit -m "feat: add Rust seeded boundary fuzzer"
```

---

### Task 3: Python modules, empirical tests, and verify script

**Files:**
- Create: `reference/python/requirements.txt` (`hypothesis==6.177.1`)
- Create: `reference/python/prooflab/__init__.py`
- Create: `reference/python/prooflab/rng.py`
- Create: `reference/python/prooflab/pricing.py`
- Create: `reference/python/prooflab/pricing_legacy.py`
- Create: `reference/python/prooflab/auth.py`
- Create: `reference/python/prooflab/boundary.py`
- Create: `reference/python/tests/__init__.py`
- Create: `reference/python/tests/test_pricing_properties.py`
- Create: `reference/python/tests/test_auth.py`
- Create: `reference/python/tests/test_boundary.py`
- Create: `reference/python/tests/test_trace_replay.py`
- Create: `reference/scripts/verify-py.sh`
- Modify: `.gitignore` (already ignores `.tools/`; confirm no change needed)

**Interfaces:**
- Produces:
  - `prooflab.pricing`: `FREE_SHIPPING_THRESHOLD_CENTS=5000`, `SHIPPING_FEE_CENTS=500`, `MAX_SUBTOTAL_CENTS=100_000_000_000`, `apply_coupon(subtotal_cents: int, percent: int) -> int`, `shipping_fee(total_after_discount_cents: int) -> int`, `order_total(subtotal_cents: int, percent: int) -> int`; invalid args raise `ValueError`.
  - `prooflab.pricing_legacy`: `legacy_order_total(subtotal_cents: int, percent: int) -> int`, `is_allowlisted_difference(subtotal_cents: int, percent: int) -> bool`.
  - `prooflab.auth`: `Role` (`USER="user"`, `ADMIN="admin"`), `TokenState` (`ISSUED="issued"`, `ACTIVE="active"`, `REVOKED="revoked"`, `EXPIRED="expired"`), `AuthErrorCode` (`INVALID_TTL`, `NOT_ISSUED`, `NOT_ACTIVE`, `REVOKED`, `EXPIRED`, `OVERFLOW`), `class AuthError(Exception)` with `.code`, `@dataclass class Token(id: int, role: Role, state: TokenState, issued_at: int, expires_at: int)` with `@classmethod issue(cls, id: int, role: Role, now: int, ttl: int) -> Token`, `activate() -> None`, `refresh(now: int, ttl: int) -> None`, `revoke() -> None`, `expire_if_due(now: int) -> bool`, `is_usable(now: int) -> bool`.
  - `prooflab.boundary`: `@dataclass PriceRule(threshold_cents: int, fee_cents: int)`, `encode_rule(rule: PriceRule) -> str`, `decode_rule(raw: str) -> PriceRule | None`, `normalize_coupon_code(raw: str) -> str`, `parse_coupon_percent(raw: str) -> int | None`, helper `parse_u64(raw: str) -> int | None`.
  - `prooflab.rng`: `SplitMix64(seed: int)` with `next_u64() -> int` (masked to 64 bits), `below(n: int) -> int`; `FNV_INIT = 0xcbf29ce484222325`; `fnv1a64_update(hash: int, data: bytes) -> int`.

- [ ] **Step 1: Write failing tests first**

`tests/test_pricing_properties.py` — `unittest.TestCase` methods with `@given(...)` and `@settings(derandomize=True, max_examples=200)`:
- `test_order_total_matches_contract`: `order_total(s,p) == (s*(100-p))//100 + (0 if (s*(100-p))//100 >= 5000 else 500)`.
- `test_shipping_cutoff_inclusive`: `shipping_fee(5000) == 0`, `shipping_fee(4999) == 500`, and for `s=5000` the discounted-total comparison holds.
- `test_coupon_extremes_and_bounds`: `apply_coupon(s,0)==s`, `apply_coupon(s,100)==0`, `0 <= apply_coupon(s,p) <= s`.
- `test_differential_legacy_only_differs_when_allowlisted`: `(legacy_order_total(s,p) != order_total(s,p)) == is_allowlisted_difference(s,p)`.
- `test_invalid_inputs_raise_value_error`: negative/over-max subtotal, `percent<0`, `percent>100`.

`tests/test_auth.py` — issue zero ttl/overflow raise `AuthError` with codes; activate only from issued; usability boundary (`now < expires_at`); revoked/expired terminal (activate/refresh fail with REVOKED/EXPIRED and state unchanged); refresh after expiry marks EXPIRED; role/id unchanged by all transitions.

`tests/test_boundary.py` — test functions named exactly:
- `test_decode_rule_parses_valid_and_rejects_malformed` (same cases as Task 2 `decode_rule_known_cases`, plus `"18446744073709551615:0"` valid, `"18446744073709551616:0"` None, `"1_0:2"` None)
- `test_parse_coupon_percent_accepts_values_in_range` (same cases as Task 2, plus `" 25 % "` → 25, `"1%%"` → None)
- `test_encode_decode_round_trip`
- `test_normalize_coupon_code_is_idempotent` (`"  saVe10% "` → `"SAVE10%"`, `"é"` → `"é"`)

`tests/test_trace_replay.py` — load `reference/verification/tla/traces.json` (path from `__file__`: `Path(__file__).resolve().parents[2] / "verification/tla/traces.json"`), replay each trace exactly like `reference/tests/trace_replay.rs`: issue token `id=1, Role.USER, now, ttl=expiry-now`; actions Activate/Refresh (`new_ttl = next.expiry - next.now`; assert > 0)/Revoke/Expire (`assert token.expire_if_due(next.now)`)/Tick; compare `state.value`, `expires_at`, `role.value`, `terminal_seen` after each step; assert `TRACES` non-empty; print trace/step count.

- [ ] **Step 2: Run `python3 -m unittest discover -s reference/python/tests` (or with PYTHONPATH) and verify failures due to missing modules**

- [ ] **Step 3: Implement `rng.py`, `pricing.py`, `pricing_legacy.py`, `auth.py`, `boundary.py`**

Boundary annotations (exact):
```python
# TRUSTED: persisted rule text is parsed outside the verified arithmetic core; malformed input must be rejected
# TRUSTED-TEST: python/tests/test_boundary.py::test_decode_rule_parses_valid_and_rejects_malformed
def decode_rule(raw: str) -> PriceRule | None: ...

# TRUSTED: coupon percent arrives as untrusted text; the boundary trims, strips an optional percent sign, and rejects values above 100
# TRUSTED-TEST: python/tests/test_boundary.py::test_parse_coupon_percent_accepts_values_in_range
def parse_coupon_percent(raw: str) -> int | None: ...
```
`parse_u64(raw)`: `raw` non-empty, optional single leading `+` followed by ASCII digits only, no underscores/whitespace, `int(raw) <= 2**64 - 1`. `normalize_coupon_code`: trim Unicode whitespace then ASCII-only uppercase.

- [ ] **Step 4: Implement `reference/scripts/verify-py.sh`**

```bash
#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
reference=$(cd "$here/.." && pwd)
root=$(cd "$reference/.." && pwd)
venv="$root/.tools/py-venv"
if [ ! -x "$venv/bin/python" ]; then
  python3 -m venv "$venv"
  "$venv/bin/python" -m pip install --quiet --disable-pip-version-check -r "$reference/python/requirements.txt"
fi
cd "$reference/python"
PYTHONPATH="$reference/python" "$venv/bin/python" -m unittest discover -s tests -p 'test_*.py' -v
```

- [ ] **Step 5: Run `bash reference/scripts/verify-py.sh`; expect all Python tests pass (including trace replay)

- [ ] **Step 6: Commit**

```bash
git add reference/python reference/scripts/verify-py.sh
git commit -m "feat: add Python parity modules, property tests, and TLA+ trace replay"
```

---

### Task 4: Python DST + boundary fuzzer + CLIs

**Files:**
- Create: `reference/python/prooflab/dst.py`
- Create: `reference/python/prooflab/fuzz.py`
- Create: `reference/python/prooflab/dst_replay.py`
- Create: `reference/python/prooflab/fuzz_boundary.py`
- Create: `reference/python/tests/test_dst.py`
- Create: `reference/python/tests/test_fuzz_boundary.py`

**Interfaces:**
- Produces:
  - `prooflab.dst`: `@dataclass SimReport(seed, steps, trace_hash, final_digest, write_failures, reloads, violations: list[str])`, `@dataclass SweepReport(seeds, steps_per_seed, write_failures, reloads, violations: list[tuple[int,str]])`, `run_seed(seed: int, steps: int) -> SimReport`, `run_sweep(start_seed: int, count: int, steps: int) -> SweepReport`.
  - `prooflab.fuzz`: `@dataclass FuzzFailure(iteration, input, invariant)`, `@dataclass FuzzReport(seed, iterations, failures: list[FuzzFailure])`, `run_boundary_fuzz(seed: int, iterations: int) -> FuzzReport`.
  - `python3 -m prooflab.dst_replay` and `python3 -m prooflab.fuzz_boundary` with same args/output as Rust CLIs.

- [ ] **Step 1: Write failing tests**

`tests/test_dst.py`:
- `test_same_seed_replays_identically`: `run_seed(42, 200)` twice equal all fields; violations empty.
- `test_sweep_uses_env_budget_and_exercises_faults`: `seeds = int(os.environ.get("DST_SWEEP", "200"))`, `steps = int(os.environ.get("DST_STEPS", "100"))`; `run_sweep(0, seeds, steps)` violations empty, write_failures > 0, reloads > 0.
- `test_different_seeds_diverge`: seed 1 vs 2.

`tests/test_fuzz_boundary.py`:
- `test_bounded_boundary_fuzz_clean`: iterations `int(os.environ.get("FUZZ_ITERATIONS", "2000"))`, seed 1, failures empty.
- `test_fuzzer_deterministic`: two `run_boundary_fuzz(7, 300)` equal.
- Known-case tests mirroring Task 2 `decode_rule_known_cases`/`parse_coupon_percent_known_cases` against `boundary` functions (also covered in test_boundary.py).

- [ ] **Step 2: Run `bash reference/scripts/verify-py.sh` and verify failure (missing modules)**

- [ ] **Step 3: Implement `dst.py` using the exact Task 1 algorithm**

Python specifics: mask all SplitMix64 math with `& ((1<<64)-1)`; `pick` uses `sorted(tokens)[idx]`; encode bytes with `struct.pack("<Q", value)` and single `bytes([...])`; state code map `{ISSUED:0, ACTIVE:1, REVOKED:2, EXPIRED:3}`; `Token.issue` raises `AuthError`; catch `AuthError` when operation is rejected; compare `tok.is_usable(clock) == (tok.state == TokenState.ACTIVE and clock < tok.expires_at)`.

- [ ] **Step 4: Implement `fuzz.py` mirroring Task 2 generator/invariants/shrinker deterministically**

- [ ] **Step 5: Implement `dst_replay.py` and `fuzz_boundary.py` CLIs**

`dst_replay.py` argparse: `--seed` int default 42, `--steps` int default 100, `--sweep START COUNT` (`nargs=2`, int). Output formats identical to Rust (trace_hash/final_digest as 16 lowercase hex zero-padded). Exit 1 on violations. `fuzz_boundary.py`: `--seed` default 1, `--iterations` default 10000; output `fuzz-boundary seed=<s> iterations=<n> failures=<f>`.

- [ ] **Step 6: Run `bash reference/scripts/verify-py.sh`, `PYTHONPATH=reference/python .tools/py-venv/bin/python -m prooflab.dst_replay --seed 42 --steps 100`, and `... -m prooflab.fuzz_boundary --seed 1 --iterations 2000`; expect pass**

- [ ] **Step 7: Commit**

```bash
git add reference/python
git commit -m "feat: add Python DST simulator and boundary fuzzer"
```

---

### Task 5: TypeScript scaffold, modules, empirical tests, trace replay

**Files:**
- Create: `reference/ts/package.json`
- Create: `reference/ts/tsconfig.json`
- Create: `reference/ts/package-lock.json` (generated by `npm install`)
- Create: `reference/ts/src/rng.ts`
- Create: `reference/ts/src/pricing.ts`
- Create: `reference/ts/src/pricingLegacy.ts`
- Create: `reference/ts/src/auth.ts`
- Create: `reference/ts/src/boundary.ts`
- Create: `reference/ts/test/pricing.property.test.ts`
- Create: `reference/ts/test/auth.test.ts`
- Create: `reference/ts/test/traceReplay.test.ts`
- Create: `reference/ts/test/boundary.test.ts`
- Create: `reference/scripts/verify-ts.sh`
- Modify: `.gitignore` (add `reference/ts/node_modules/`)

**Interfaces:**
- Produces:
  - `rng.ts`: `SplitMix64` (`nextU64(): bigint`, `below(n: number): number`), `fnv1a64Init(): bigint`, `fnv1a64Update(hash: bigint, bytes: Uint8Array): bigint`, `hex64(v: bigint): string`.
  - `pricing.ts`: constants and `applyCoupon(subtotalCents: number, percent: number): number`, `shippingFee(totalAfterDiscountCents: number): number`, `orderTotal(subtotalCents: number, percent: number): number`; invalid args throw `RangeError`.
  - `pricingLegacy.ts`: `legacyOrderTotal(subtotalCents: number, percent: number): number`, `isAllowlistedDifference(subtotalCents: number, percent: number): boolean`.
  - `auth.ts`: `type Role = "user" | "admin"`, `type TokenState = "issued" | "active" | "revoked" | "expired"`, `type AuthErrorCode = "invalid_ttl" | "not_issued" | "not_active" | "revoked" | "expired" | "overflow"`, `class AuthError extends Error` with `readonly code: AuthErrorCode` (declare field, assign in ctor — no parameter properties because `erasableSyntaxOnly`), `class Token` with `id: number`, `role: Role`, `state: TokenState`, `issuedAt: bigint`, `expiresAt: bigint`, static `issue(id, role, now: bigint, ttl: bigint): Token`, `activate(): void`, `refresh(now: bigint, ttl: bigint): void`, `revoke(): void`, `expireIfDue(now: bigint): boolean`, `isUsable(now: bigint): boolean`.
  - `boundary.ts`: `interface PriceRule { thresholdCents: bigint; feeCents: bigint }`, `parseU64(raw: string): bigint | null`, `encodeRule(rule: PriceRule): string`, `decodeRule(raw: string): PriceRule | null`, `normalizeCouponCode(raw: string): string`, `parseCouponPercent(raw: string): bigint | null`.

- [ ] **Step 1: Write failing tests first**

`test/pricing.property.test.ts` — `node:test` with `fast-check` (`fc.assert(fc.property(...), { seed: 42, numRuns: 200 })`): order_total contract, shipping inclusive cutoff, coupon extremes/bounds, differential legacy-allowlist equivalence, invalid inputs throw `RangeError`.
`test/auth.test.ts` — same cases as Python auth tests (bigint times).
`test/boundary.test.ts` — named functions for audit targets:
- `function decode_rule_parses_valid_and_rejects_malformed() { ... }` registered via `test("decode_rule parses valid and rejects malformed", decode_rule_parses_valid_and_rejects_malformed);`
- `function parse_coupon_percent_accepts_values_in_range() { ... }`
- round-trip and normalize tests.
`test/traceReplay.test.ts` — read `../../verification/tla/traces.json`, replay exactly like Rust trace_replay (bigint expiry/now), assert trace count > 0 and zero divergences; `console.log` trace/step count.

- [ ] **Step 2: Create `package.json` and run `cd reference/ts && npm install --save-dev --save-exact fast-check@5.0.1 typescript @types/node`; then run `node --test test/*.test.ts` and verify failure (missing src modules)**

`package.json` scripts: `"typecheck": "tsc --noEmit"`, `"test": "node --test test/*.test.ts"`, `"type": "module"`, `"private": true`.

`tsconfig.json` compilerOptions: `target: "ES2023"`, `module: "NodeNext"`, `moduleResolution: "NodeNext"`, `strict: true`, `noEmit: true`, `allowImportingTsExtensions: true`, `erasableSyntaxOnly: true`, `verbatimModuleSyntax: true`, `skipLibCheck: true`, `types: ["node"]`; include `src/**/*.ts`, `test/**/*.ts`.

- [ ] **Step 3: Implement `rng.ts`, `pricing.ts`, `pricingLegacy.ts`, `auth.ts`, `boundary.ts`**

Use `.ts` import extensions. `SplitMix64` uses BigInt masked with `0xFFFFFFFFFFFFFFFFn`; `below(n)` = `Number(nextU64() % BigInt(n))`. `parseU64`: regex `/^\+?[0-9]+$/`, `BigInt(raw) <= 0xFFFFFFFFFFFFFFFFn`. `normalizeCouponCode`: `raw.trim().replace(/[a-z]/g, (c) => c.toUpperCase())`. Boundary annotations exact:
```ts
// TRUSTED: persisted rule text is parsed outside the verified arithmetic core; malformed input must be rejected
// TRUSTED-TEST: ts/test/boundary.test.ts::decode_rule_parses_valid_and_rejects_malformed
export function decodeRule(raw: string): PriceRule | null { ... }

// TRUSTED: coupon percent arrives as untrusted text; the boundary trims, strips an optional percent sign, and rejects values above 100
// TRUSTED-TEST: ts/test/boundary.test.ts::parse_coupon_percent_accepts_values_in_range
export function parseCouponPercent(raw: string): bigint | null { ... }
```

- [ ] **Step 4: Implement `reference/scripts/verify-ts.sh`**

```bash
#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
reference=$(cd "$here/.." && pwd)
cd "$reference/ts"
if [ ! -d node_modules ]; then
  npm ci --no-audit --no-fund
fi
npm run --silent typecheck
npm test --silent
```

- [ ] **Step 5: Run `bash reference/scripts/verify-ts.sh`; expect typecheck + all TS tests pass**

- [ ] **Step 6: Commit**

```bash
git add .gitignore reference/ts reference/scripts/verify-ts.sh
git commit -m "feat: add TypeScript parity modules, property tests, and TLA+ trace replay"
```

---

### Task 6: TypeScript DST + boundary fuzzer + CLIs

**Files:**
- Create: `reference/ts/src/dst.ts`
- Create: `reference/ts/src/fuzz.ts`
- Create: `reference/ts/src/dstReplay.ts`
- Create: `reference/ts/src/fuzzBoundary.ts`
- Create: `reference/ts/test/dst.test.ts`
- Create: `reference/ts/test/fuzzBoundary.test.ts`

**Interfaces:**
- Produces:
  - `dst.ts`: `interface SimReport { seed: bigint; steps: number; traceHash: bigint; finalDigest: bigint; writeFailures: number; reloads: number; violations: string[] }`, `interface SweepReport { seeds: number; stepsPerSeed: number; writeFailures: number; reloads: number; violations: Array<[bigint, string]> }`, `runSeed(seed: bigint, steps: number): SimReport`, `runSweep(startSeed: bigint, count: number, steps: number): SweepReport`.
  - `fuzz.ts`: `interface FuzzFailure { iteration: number; input: string; invariant: string }`, `interface FuzzReport { seed: bigint; iterations: number; failures: FuzzFailure[] }`, `runBoundaryFuzz(seed: bigint, iterations: number): FuzzReport`.

- [ ] **Step 1: Write failing tests**

`test/dst.test.ts` — `same seed replays identically` (42n, 200), sweep uses `DST_SWEEP` default 200 / `DST_STEPS` default 100, violations empty, writeFailures > 0, reloads > 0, different seeds diverge.
`test/fuzzBoundary.test.ts` — bounded clean run with `FUZZ_ITERATIONS` default 2000, deterministic repeat, known cases.

- [ ] **Step 2: Run `bash reference/scripts/verify-ts.sh` and verify failure (missing modules)**

- [ ] **Step 3: Implement `dst.ts` and `fuzz.ts` using the exact Task 1/Task 2 algorithms**

Use BigInt for clock/expiry/hashes/steps math where u64; encode bytes into `Uint8Array` (op u8, clock 8 bytes LE, count u8, per token id/state/expiresAt LE) and call `fnv1a64Update`. Sorted token ids numeric ascending. `Map` iteration replaced by sorted keys. Catch `AuthError` for rejected operations. Reload clears `terminalIds`; same invariant logic as Rust.

- [ ] **Step 4: Implement `dstReplay.ts` and `fuzzBoundary.ts` CLIs**

Run via `node src/dstReplay.ts` from `reference/ts`; args `--seed` (bigint), `--steps`, `--sweep START COUNT`; identical output formats to Rust/Python (hex from `hex64`). `fuzzBoundary.ts`: `--seed` bigint default 1n, `--iterations` default 10000; output `fuzz-boundary seed=<s> iterations=<n> failures=<f>`; exit 1 on failures.

- [ ] **Step 5: Run `bash reference/scripts/verify-ts.sh`, `cd reference/ts && node src/dstReplay.ts --seed 42 --steps 100`, `node src/fuzzBoundary.ts --seed 1 --iterations 2000`; expect pass**

- [ ] **Step 6: Commit**

```bash
git add reference/ts
git commit -m "feat: add TypeScript DST simulator and boundary fuzzer"
```

---

### Task 7: Multi-language TCB audit + report

**Files:**
- Create: `reference/scripts/tcb-audit.mjs`
- Create: `reference/scripts/tcb-audit.test.mjs`
- Create: `reference/verification/tcb-report.json` (generated by `--write`)
- Modify: `reference/scripts/ci-local.sh` (add audit tests + `--check` step)

**Interfaces:**
- Produces: `export function audit(root: string): Report` from `tcb-audit.mjs`; CLI flags `--root <dir>`, `--write`, `--check`; report schema `prooflab.tcb-report.v1` with `definitions`, `languages.{rust,python,typescript}`, `totals`, `items`.

- [ ] **Step 1: Write failing tests in `reference/scripts/tcb-audit.test.mjs`**

Use `node:test` + `node:assert/strict` + `fs.mkdtempSync` fixtures + `execFileSync(process.execPath, [auditScript, ...])` for CLI, plus direct import of `audit`. Tests:
- `counts_annotations_and_loc_for_three_languages`: fixture tree with `src/x.rs`, `python/prooflab/x.py`, `ts/src/x.ts` each containing one `TRUSTED` annotation + `TRUSTED-TEST` target in their test files and a small annotated function; assert items length 3, languages breakdown, totals.trustedItems === 3, totals.trustedRatio === Number((totals.trustedLoc / totals.sourceLoc).toFixed(6)).
- `fails_on_missing_trusted_test`
- `fails_on_missing_target_function`
- `fails_on_orphan_annotation`
- `write_then_check_round_trip` (fixture with `verification/` dir; CLI `--write` then `--check` exit 0)
- `stale_report_fails_check` (modify a fixture file after `--write`, `--check` exit non-zero)

- [ ] **Step 2: Run `node --test reference/scripts/tcb-audit.test.mjs` and verify failure (script missing)**

- [ ] **Step 3: Implement `reference/scripts/tcb-audit.mjs`**

Scan roots relative to `root` (the `reference/` dir): `src/**/*.rs` (rust), `python/prooflab/**/*.py` (python), `ts/src/**/*.ts` (typescript). Annotations: rust/ts `// TRUSTED: <justification>` + within next 2 lines `// TRUSTED-TEST: <path>::<fn>`; python `# TRUSTED: ...` + `# TRUSTED-TEST: ...`. Validate justification length >= 20, test path exists relative to `root`, test function exists matching `\b(?:fn|def|function)\s+<fn>\s*\(`. LoC: `sourceLoc` = non-blank physical lines in scanned files; `trustedLoc` per annotation = non-blank lines from annotation line through end of the annotated function (skip blank/comment lines to find the following `fn`/`def`/`function` declaration; Rust/TS: brace-match from the first `{` after the signature; Python: block ends before first non-blank line with indent <= the `def` line's indent; if no function found, fail `TRUSTED annotation not attached to a function`). Items sorted by language order (rust, python, typescript), file, line; files sorted. `trustedRatio = sourceLoc === 0 ? 0 : Number((trustedLoc / sourceLoc).toFixed(6))`. Default prints JSON; `--write` writes `<root>/verification/tcb-report.json` with 2-space indent + trailing newline; `--check` reads it and fails `tcb report is stale; run node reference/scripts/tcb-audit.mjs --write` on deep mismatch/missing. Errors print `tcb audit failed: <msg>` and exit 1.

- [ ] **Step 4: Run `node --test reference/scripts/tcb-audit.test.mjs`; then `node reference/scripts/tcb-audit.mjs --write` and `node reference/scripts/tcb-audit.mjs --check`; expect rust=2, python=1, typescript=1 trusted items (4 total)**

- [ ] **Step 5: Add to `ci-local.sh` near trust gate steps**

```bash
step node --test reference/scripts/tcb-audit.test.mjs
step node reference/scripts/tcb-audit.mjs --check
```

- [ ] **Step 6: Commit**

```bash
git add reference/scripts/tcb-audit.mjs reference/scripts/tcb-audit.test.mjs reference/verification/tcb-report.json reference/scripts/ci-local.sh
git commit -m "feat: add multi-language TCB audit and report"
```

---

### Task 8: Cross-language DST parity + CI/nightly workflows

**Files:**
- Create: `reference/scripts/cross-language-dst.sh`
- Create: `.github/workflows/phase3-nightly.yml`
- Modify: `reference/scripts/ci-local.sh` (add `verify-py.sh`, `verify-ts.sh`, `cross-language-dst.sh`, `dst-replay.sh`, `fuzz-boundary.sh` steps)
- Modify: `.github/workflows/verification.yml` (add polyglot steps)

**Interfaces:**
- Consumes: Task 1/2 Rust CLIs + scripts, Task 4 Python CLIs, Task 6 TS CLIs
- Produces: `cross-language-dst.sh` fixed seed 42, steps 100 comparing `trace_hash` + `final_digest` across all three.

- [ ] **Step 1: Write `reference/scripts/cross-language-dst.sh` expecting parity (it will initially pass only if tasks 1/4/6 hashes agree)**

Steps: resolve dirs; run each CLI with `--seed 42 --steps 100` capturing first line; extract `trace_hash=([0-9a-f]+)` and `final_digest=([0-9a-f]+)` via `sed -E`; compare all three; print `cross-language DST: seed=42 steps=100 trace_hash=<h> final_digest=<d> (rust=python=ts)`; on mismatch print all three lines to stderr and exit 1. Ensure `.tools/py-venv` exists (fail with hint to run `verify-py.sh` if missing). Run Python with `PYTHONPATH="$reference/python" "$venv/bin/python" -m prooflab.dst_replay ...` from `reference`; TS with `node reference/ts/src/dstReplay.ts ...`; Rust with `bash reference/scripts/dst-replay.sh ...`.

- [ ] **Step 2: Run `bash reference/scripts/cross-language-dst.sh`; if hashes differ, debug the encoding/RNG parity in the differing language until identical (ledger ruling if an intentional deviation is needed)**

- [ ] **Step 3: Create `.github/workflows/phase3-nightly.yml`**

`name: Phase 3 Nightly Hardening`; `on: { schedule: [{ cron: "0 3 * * *" }], workflow_dispatch: {} }`. One job `nightly` on `ubuntu-latest`: checkout; `dtolnay/rust-toolchain@stable` toolchain `1.100.1`; `actions/setup-node@v4` node `26`; `actions/setup-python@v5` python `3.15`; run `bash reference/scripts/verify-py.sh` and `bash reference/scripts/verify-ts.sh` with env `DST_SWEEP: 2000`, `DST_STEPS: 200`, `FUZZ_ITERATIONS: 100000`; run `bash reference/scripts/dst-replay.sh --sweep 0 2000 --steps 200`; run `bash reference/scripts/fuzz-boundary.sh --seed 1 --iterations 100000`; run `bash reference/scripts/cross-language-dst.sh`; run `node reference/scripts/tcb-audit.mjs --check`.

- [ ] **Step 4: Update `.github/workflows/verification.yml` empirical job**

Add `actions/setup-node@v4` (node 26) and `actions/setup-python@v5` (python 3.15) steps, then steps running `bash reference/scripts/verify-py.sh`, `bash reference/scripts/verify-ts.sh`, `bash reference/scripts/cross-language-dst.sh`, `node --test reference/scripts/tcb-audit.test.mjs`, `node reference/scripts/tcb-audit.mjs --check`.

- [ ] **Step 5: Update `reference/scripts/ci-local.sh`**

After the fast empirical step add:

```bash
step bash reference/scripts/verify-py.sh
step bash reference/scripts/verify-ts.sh
step node --test reference/scripts/tcb-audit.test.mjs
step node reference/scripts/tcb-audit.mjs --check
step bash reference/scripts/dst-replay.sh --seed 42 --steps 100
step bash reference/scripts/fuzz-boundary.sh --seed 1 --iterations 10000
step bash reference/scripts/cross-language-dst.sh
```

- [ ] **Step 6: Run the new steps individually (`verify-py.sh`, `verify-ts.sh`, `cross-language-dst.sh`, `tcb-audit` tests/check); expect pass; then commit**

```bash
git add reference/scripts/cross-language-dst.sh reference/scripts/ci-local.sh .github/workflows/phase3-nightly.yml .github/workflows/verification.yml
git commit -m "ci: wire polyglot Phase 3 checks and nightly hardening workflow"
```

---

### Task 9: R&D watchlist + truthful documentation with measured results

**Files:**
- Create: `docs/phase3-rd-watchlist.md`
- Modify: `reference/README.md`
- Modify: `reference/RESULTS.md`
- Modify: `docs/formal-verification-whitepaper.md`
- Modify: `docs/interactive-guide.html`

**Interfaces:**
- Consumes: measured outputs from Tasks 1–8 (`dst-replay`, `fuzz-boundary`, `verify-py`, `verify-ts`, `tcb-report.json`, `cross-language-dst.sh`)
- Produces: watchlist + updated claims; no fabricated numbers.

- [ ] **Step 1: Run the measurement commands and capture outputs**

`bash reference/scripts/verify-py.sh`, `bash reference/scripts/verify-ts.sh`, `bash reference/scripts/dst-replay.sh --seed 42 --steps 100`, `bash reference/scripts/fuzz-boundary.sh --seed 1 --iterations 10000`, `bash reference/scripts/cross-language-dst.sh`, `node reference/scripts/tcb-audit.mjs`. Record test counts, Hypothesis/fast-check examples, trace totals, DST hashes/faults, fuzz iterations, TCB totals.

- [ ] **Step 2: Write `docs/phase3-rd-watchlist.md`**

Sections: Purpose & cadence (quarterly TCB audit via `node reference/scripts/tcb-audit.mjs --write` + commit; semiannual architecture note); Watchlist table (Rattle/AnTT; Rust `verify-rust-std` with Kani/Flux/ESBMC/KMIR/VeriFast; Lean 4/Aeneas/LemmaScript — status from existing sourced docs/whitepaper only, graduation criteria, current decision `watch`/`do not deploy`); Semiannual architecture-note template; Cross-language applicability table citing actual harness paths (`reference/python/`, `reference/ts/`, TLA+ trace replay, Rust/Verus core); Phase 3 exit-gate status table (gate → artifact → measured evidence from Step 1, noting no production Tier 3 service and no hosted 24/7 fuzzing).

- [ ] **Step 3: Update `reference/README.md`**

- Phase 3 deliverable-map row → artifacts list (Rust DST/fuzz scripts, `python/`, `ts/`, `tcb-audit.mjs`, `docs/phase3-rd-watchlist.md`, nightly workflow) with an honest note on scope.
- Quickstart add: `bash reference/scripts/dst-replay.sh --seed 42 --steps 100`, `bash reference/scripts/fuzz-boundary.sh --seed 1 --iterations 10000`, `bash reference/scripts/verify-py.sh`, `bash reference/scripts/verify-ts.sh`, `node reference/scripts/tcb-audit.mjs --check`, `bash reference/scripts/cross-language-dst.sh`.
- Change "Phase 0–2 deliverables" wording to "Phase 0–3 deliverables" and expand requirements line with Python 3.15 + venv Hypothesis, Node 26 + npm deps.

- [ ] **Step 4: Update `reference/RESULTS.md`**

Add `## Phase 3 — Frontier R&D & continuous hardening` with measured tables: Rust/Python/TS DST replay hashes + sweep faults, fuzz iterations, cross-language parity line, TCB report totals per language (from `tcb-report.json`), Python/TS test counts + property example counts + trace replay totals, CI status. Rewrite honest-limitations bullet: Phase 3 is now demo-built (DST over in-repo token service, seeded fuzzers, TCB audit, watchlist), while production distributed DST, hosted 24/7 fuzzing, cargo-fuzz/libFuzzer, and R&D tool graduation remain unbuilt; note Python/TS have no in-place proof backend (TS LemmaScript not installed; Python none) so formal artifact applied to them is TLA+ trace replay + mirrored verified-core contracts.

- [ ] **Step 5: Update `docs/formal-verification-whitepaper.md`**

Replace the §8 bullet `- **Phase 3 is not built.** ...` with an accurate bullet describing the Phase 3 demo artifacts across Rust/Python/TS and what remains unbuilt. Add one sentence (only if measured) in §6/§7 mentioning cross-language parity demonstration (Rust/Python/TS Python/TS parity harness, TLA+ trace replay applied to Python/TS auth, identical DST hashes). No unsourced claims.

- [ ] **Step 6: Update `docs/interactive-guide.html`**

Replace the `Phase 3 is not built.` card text with the accurate short summary matching RESULTS; leave the rest of the file unchanged.

- [ ] **Step 7: Run `node reference/scripts/check-receipt.mjs reference/PR_RECEIPT.md` (must stay valid) and `bash reference/scripts/ci-local.sh`; fix any failures; expect `ci-local: ok`**

- [ ] **Step 8: Commit**

```bash
git add docs/phase3-rd-watchlist.md reference/README.md reference/RESULTS.md reference/RESULTS-ci.log docs/formal-verification-whitepaper.md docs/interactive-guide.html
git commit -m "docs: document Phase 3 polyglot hardening with measured results"
```

---

## Final Verification

Run and compare before claiming completion:

1. `bash reference/scripts/verify.sh` → `verify.sh: ok`
2. `bash reference/scripts/verify-py.sh` → Python test suite passes (property, auth, boundary, trace replay, DST, fuzz)
3. `bash reference/scripts/verify-ts.sh` → typecheck + Node test suite passes
4. `node --test reference/scripts/tcb-audit.test.mjs` → all tests pass
5. `node reference/scripts/tcb-audit.mjs --check` → exit 0
6. `bash reference/scripts/cross-language-dst.sh` → `rust=python=ts`
7. `bash reference/scripts/trust-gate.mjs` → exit 0, rust trusted count unchanged (2)
8. `bash reference/scripts/ci-local.sh` → ends `ci-local: ok` (includes Verus, TLC, mutation, eval, new polyglot steps)
9. `cd reference && PATH="../.tools/verus-arm64-macos:$PATH" cargo verus verify` → exit 0
10. `git status --short` → clean after final commit
