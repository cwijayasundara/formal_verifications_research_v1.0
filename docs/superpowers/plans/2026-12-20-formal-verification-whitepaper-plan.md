# Formal Verification White Paper + ProofLab Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and measure ProofLab (a runnable Phase 0–2 verification harness realizing `docs/implementation-plan.md` on pricing + auth demo modules), then publish a comprehensive first-person white paper on formal verification in `docs/formal-verification-whitepaper.md`.

**Architecture:** A single Rust crate under `reference/` (`prooflab`) combines plain Rust tests with in-place Verus contracts (`vstd` dependency, `[package.metadata.verus] verify = true`) and a TLA+/TLC token model whose dumped state graph is replayed against the Rust auth state machine. Shell/Node/Python scripts implement the Phase 0–2 gates, mutation harness, checklist engine, seeded-defect evaluation, and measurement capture. The white paper argues from `reference/RESULTS.md` and the existing sourced research package.

**Tech Stack:** Rust 1.99.1 + rustup toolchain 1.100.1, Verus 0.2026.12.13 (`cargo verus`), `vstd = "=0.0.0-2026-12-13-1030"`, TLA+ tools 1.8.0 (TLC via OpenJDK 21), `proptest`, `cargo-mutants`, Node 26 (`node:test`), Python 3.15, Markdown + hand-authored SVG.

**Spec:** `docs/superpowers/specs/2026-12-20-formal-verification-whitepaper-design.md`

## Global Constraints

- Do all work on branch `formal-verification-whitepaper`; baseline docs are already committed on `main` at `a5ad2b4`.
- Never commit tool binaries; pinned tools live in git-ignored `.tools/` (`verus-arm64-macos/`, `tla2tools.jar`). `scripts/fetch-tools.sh` must be idempotent.
- Java for TLC: resolve `JAVA_HOME` or `$(brew --prefix openjdk@21)/bin/java`; never rely on `/usr/bin/java`.
- Every external statistic/quote in the white paper must trace to `docs/verifying-agent-code-at-scale.md` or a URL already cited there; every new number must trace to `reference/RESULTS.md`.
- No fabricated incidents, team metrics, or independent-agent claims. Seeded defects/checklist items are labeled seeded and trace to a public pattern/source or demo decision card.
- Verus sources must compile with plain `cargo test` (via `vstd` dependency) and verify with `cargo verus verify`; zero `assume`/`admit`/`sorry`/`external_body` escapes in verified files.
- Git-ignored: `reference/target/`, `.tools/`, `.DS_Store`, `reference/scripts/.stamp-state/`, scratch dirs.
- TDD applies to every behavior-bearing script/function: write the test, watch it fail for the expected reason, implement minimally, watch it pass, run the whole suite. Formal contracts follow the same order: SPOTs/spec first (Verus fails), then contracts/implementation (Verus passes).

## Review Focus

These input classes/failure modes are implied by the spec and are not all exercised by the happy-path tests; each is pinned by a test in the owning task:

1. **Pricing threshold exactly at `$50` after coupon:** subtotal 5000 with 0% discount is free shipping; subtotal 5000 with 10% discount is 4500 + 500; 4999/5001 are charged/free. Tests in Task 3 (property/differential), Task 6 (SPOTs).
2. **Coupon extremes and overflow:** `percent == 0`, `percent == 100`, floor rounding (e.g., 101 cents at 10% → 90), `MAX_SUBTOTAL_CENTS` boundary; invalid `percent > 100` panics/returns `None` at boundary. Tests in Task 2/3/6.
3. **Auth biconditional and terminal states:** an active unexpired token at `now < expires_at` is usable, expired at `now == expires_at` is not; revoked/expired cannot be activated or refreshed; role never changes. Tests in Task 4 (unit), Task 7 (TLA+ invariants + trace replay).
4. **Gate escalation and anti-gaming:** missing `Verified-By:` blocked in `enforce`, allowed with log in `observe`; `Verified-By: none` requires `Verification-Skip-Reason:`; escape hatch allows through after two consecutive blocks in one session; trust gate rejects seeded escape/missing justification/stale hash. Tests in Task 1 (stamp) and Task 8 (trust gate).
5. **Checklist false triggers:** paths that match no trigger produce zero checklist items; a path matching two triggers returns both in deterministic order; changing `pricing.rs` triggers the pricing boundary item. Tests in Task 5.

---

### Task 1: Repo hygiene + Phase 0 guardrails (stamp gate, REVIEW.md, verify skill)

**Files:**
- Create: `.gitignore`
- Create: `reference/scripts/fetch-tools.sh`
- Create: `reference/scripts/check-verify-stamp.sh`
- Create: `reference/scripts/check-verify-stamp.test.sh`
- Create: `REVIEW.md`
- Create: `AGENTS.md`
- Create: `.pi/skills/verify/SKILL.md`
- Commit: `docs/superpowers/specs/2026-12-20-formal-verification-whitepaper-design.md`

**Interfaces:**
- Produces: `check-verify-stamp.sh` CLI: `MODE=off|observe|enforce` env, `BLOCK_STATE_DIR` override, reads commit message from stdin or `COMMIT_MSG_FILE`, exits 0 unless enforce blocks; logs `WOULD_BLOCK` in observe; tracks consecutive blocks in `${BLOCK_STATE_DIR:-reference/scripts/.stamp-state}/blocks` and allows the next attempt after 2 blocks only when `SESSION_ID` matches the stored counter (session reset on pass/off).
- Produces: `fetch-tools.sh` installs Verus `release/0.2026.12.13.c2ee748` into `.tools/verus-arm64-macos` and TLA+ `v1.8.0` `tla2tools.jar` into `.tools/`.

- [ ] **Step 1: Write failing stamp-gate test**

Create `reference/scripts/check-verify-stamp.test.sh` using bash + temp dirs. Cases (all invoke the script with stdin commit message):
1. `enforce` + `"fix: x"` (no trailer) → exit 1, stderr contains `missing Verified-By`.
2. `enforce` + `"fix: x\n\nVerified-By: unit-tests"` → exit 0.
3. `observe` + missing trailer → exit 0, stdout contains `WOULD_BLOCK`.
4. `enforce` + `"fix: x\n\nVerified-By: none"` (no reason) → exit 1, message contains `Verification-Skip-Reason`.
5. `enforce` + `"fix: x\n\nVerified-By: none\nVerification-Skip-Reason: spike"` → exit 0.
6. `off` + missing trailer → exit 0, no block.
7. `enforce` blocks twice in same `SESSION_ID`, third call with missing trailer exits 0 and prints `ESCAPE_HATCH`; next call with same session exits 1 again (counter reset).

Test prints `stamp-gate tests: 7/7 passed` and exits non-zero on any failure.

- [ ] **Step 2: Run test to verify it fails**

Run: `bash reference/scripts/check-verify-stamp.test.sh`
Expected: FAIL because `check-verify-stamp.sh` does not exist.

- [ ] **Step 3: Implement `check-verify-stamp.sh` and fetch-tools.sh, .gitignore**

Implement the 7 cases exactly. Trailer parsing: last `Verified-By:` line wins; case-insensitive key; non-empty value. `Verified-By` values may be comma-separated; `none` requires non-empty `Verification-Skip-Reason:` line. Escape logic: if enforce would block and a state file for `SESSION_ID` already records `2`, print `ESCAPE_HATCH` and reset to 0; otherwise increment and exit 1.

`fetch-tools.sh` downloads pinned URLs only when missing and verifies exit of `./verus --version`/`java -jar .tools/tla2tools.jar -help`.

`.gitignore`: `.DS_Store`, `reference/target/`, `.tools/`, `reference/scripts/.stamp-state/`, `reference/verification/tla/states/`, `reference/evaluation/scratch/`, `*.log` under `reference/`.

- [ ] **Step 4: Run test to verify it passes**

Run: `bash reference/scripts/check-verify-stamp.test.sh`
Expected: PASS, `7/7`.

- [ ] **Step 5: Author `REVIEW.md`, `AGENTS.md`, `.pi/skills/verify/SKILL.md`**

`REVIEW.md` must include: severity tags (`Important`, `Nit`, `Pre-existing`), non-negotiable rules (no skip/sleep/blind-retry flaky tests; base-branch rules read from `origin/main` in CI; no new proof escapes; no new `// TRUSTED:` without empirical test; changes cannot edit gate logic), and 10–12 diff-triggered checklist entries matching `reference/evaluation/checklist.json` (authored in Task 5) with Trigger/Check/Origin where Origins are public patterns or demo decision-card IDs (`DC-PRICING-1` etc.), never invented production incidents.

`AGENTS.md` states: verify with `reference/scripts/verify.sh`; read `REVIEW.md`; follow the 3-round escalation and flaky-test policy; formal proofs live in `reference/`.

`.pi/skills/verify/SKILL.md` includes: purpose, feature map for pricing checkout and auth token flows, exact commands (`cd reference && ./scripts/verify.sh`, `cargo verus verify`, TLC command), bounded retry (3 rounds, then escalate with command + output + hypothesis), and flaky-test rule.

- [ ] **Step 6: Commit**

```bash
git add .gitignore reference/scripts/fetch-tools.sh reference/scripts/check-verify-stamp.sh reference/scripts/check-verify-stamp.test.sh REVIEW.md AGENTS.md .pi/skills/verify/SKILL.md docs/superpowers/specs/2026-12-20-formal-verification-whitepaper-design.md docs/superpowers/plans/2026-12-20-formal-verification-whitepaper-plan.md
git commit -m "add phase 0 guardrails and proof lab plan"
```

---

### Task 2: ProofLab crate + pricing core + baseline unit tests

**Files:**
- Create: `reference/Cargo.toml`
- Create: `reference/src/lib.rs`
- Create: `reference/src/pricing.rs`
- Test: `reference/tests/unit_baseline.rs`

**Interfaces:**
- Produces constants in `prooflab::pricing`: `FREE_SHIPPING_THRESHOLD_CENTS: u64 = 5_000`, `SHIPPING_FEE_CENTS: u64 = 500`, `MAX_SUBTOTAL_CENTS: u64 = 100_000_000_000`.
- Produces functions (exact signatures):
  - `pub fn apply_coupon(subtotal_cents: u64, percent: u64) -> u64` — panics if `percent > 100`; floor of `subtotal * (100 - percent) / 100`.
  - `pub fn shipping_fee(total_after_discount_cents: u64) -> u64` — `0` iff `>= 5_000`, else `500`.
  - `pub fn order_total(subtotal_cents: u64, percent: u64) -> u64` — asserts `subtotal_cents <= MAX_SUBTOTAL_CENTS && percent <= 100`; applies coupon then shipping on discounted total.

- [ ] **Step 1: Write failing baseline unit tests**

`reference/tests/unit_baseline.rs`:
- `coupon_ten_percent_of_1000_is_900`: `apply_coupon(1000, 10) == 900`
- `coupon_rounds_down`: `apply_coupon(101, 10) == 90`
- `shipping_free_at_exactly_5000`: `shipping_fee(5000) == 0`
- `shipping_costs_500_below_5000`: `shipping_fee(4999) == 500`
- `order_total_applies_coupon_before_shipping`: `order_total(5000, 10) == 5000` (discount → 4500; +500 shipping)
- `order_total_free_shipping_after_discount`: `order_total(6000, 10) == 5400` (5400 ≥ 5000; no fee)

- [ ] **Step 2: Run test to verify it fails**

Run: `cd reference && cargo test --test unit_baseline`
Expected: compile failure / missing crate (`Cargo.toml` not found yet).

- [ ] **Step 3: Scaffold crate and implement pricing core**

`Cargo.toml`:

```toml
[package]
name = "prooflab"
version = "0.1.0"
edition = "2021"

[dependencies]
vstd = "=0.0.0-2026-12-13-1030"

[dev-dependencies]
proptest = "1"

[package.metadata.verus]
verify = true

[lints.rust]
unexpected_cfgs = { level = "warn", check-cfg = ['cfg(verus_only)'] }
```

`src/lib.rs`: `pub mod pricing;` (expand in later tasks).
Implement pricing with `u128` intermediate arithmetic. Add `#[cfg(test)]`-free plain functions (Verus wrapping comes in Task 6).

- [ ] **Step 4: Run test to verify it passes**

Run: `cd reference && cargo test --test unit_baseline`
Expected: PASS, 6 tests.

- [ ] **Step 5: Commit**

```bash
git add reference/Cargo.toml reference/Cargo.lock reference/src/lib.rs reference/src/pricing.rs reference/tests/unit_baseline.rs
git commit -m "add prooflab crate and pricing core"
```

---

### Task 3: Boundary + legacy oracle + property-based and differential tests

**Files:**
- Create: `reference/src/boundary.rs`
- Create: `reference/src/pricing_legacy.rs`
- Modify: `reference/src/lib.rs`
- Test: `reference/tests/property.rs`
- Test: `reference/tests/differential.rs`
- Test: `reference/tests/trusted_boundary.rs`

**Interfaces:**
- `boundary::PriceRule { threshold_cents: u64, fee_cents: u64 }` with `encode_rule(rule) -> String` (`"{threshold}:{fee}"`), `decode_rule(&str) -> Option<PriceRule>`, `normalize_coupon_code(&str) -> String` (trim + ASCII uppercase), `parse_coupon_percent(&str) -> Option<u64>` (trim, optional trailing `%`, parse `u64`, accept only `<= 100`).
- `pricing_legacy::legacy_order_total(subtotal_cents, percent) -> u64`: applies coupon, then charges shipping based on **pre-discount** subtotal.
- `pricing_legacy::is_allowlisted_difference(subtotal_cents, percent) -> bool`: true only when `subtotal >= 5000 && apply_coupon(subtotal, percent) < 5000` (the one intended migration change).
- Trusted annotations in `boundary.rs`: above `decode_rule` and `parse_coupon_percent`, add:
  - `// TRUSTED: external persisted/text input sits outside the verified arithmetic core`
  - `// TRUSTED-TEST: tests/trusted_boundary.rs::<test_name>` (exact test function names from below)

- [ ] **Step 1: Write failing property/differential/trusted-boundary tests**

`tests/property.rs` (`proptest::proptest!` with `ProptestConfig::with_cases(256)`):
- `rule_codec_round_trip`: for `threshold in 0u64..1_000_000`, `fee in 0u64..10_000`, `decode_rule(&encode_rule(PriceRule { threshold_cents: threshold, fee_cents: fee })) == Some(rule)`.
- `coupon_never_increases_price_and_floor_formula`: for `subtotal in 0u64..=MAX_SUBTOTAL_CENTS`, `percent in 0u64..=100`, `apply_coupon(subtotal, percent) <= subtotal` and equals `(subtotal as u128 * (100 - percent) as u128 / 100) as u64`.
- `coupon_extremes`: `percent == 0` returns subtotal; `percent == 100` returns 0.
- `shipping_biconditional`: for `total in 0u64..=u64::MAX`, `shipping_fee(total) == 0` iff `total >= 5000`, and fee is `0` or `500`.
- `coupon_code_normalization_idempotent`: for arbitrary `String` (bounded 64 chars), normalizing twice equals once.
- `order_total_matches_reference`: for subtotal in `0..=MAX_SUBTOTAL_CENTS` and percent `0..=100`, equals independent u128 reference (discount then shipping cutoff).
- `invalid_percent_rejected`: `parse_coupon_percent("101") == None`, `parse_coupon_percent("abc") == None`.

`tests/differential.rs`: deterministic 5,000-case LCG over `(subtotal, percent)` including boundary seeds `4999/5000/5001` at 0%, 10%, 100%; compares `order_total` vs `legacy_order_total`; asserts every mismatch satisfies `is_allowlisted_difference`, counts and prints `differential: samples=5000 matches=<n> allowlisted=<n> mismatches=0`; asserts at least one allowlisted mismatch exists.

`tests/trusted_boundary.rs`:
- `decode_rule_parses_valid_and_rejects_malformed` (valid, extra colon, non-numeric, missing colon)
- `parse_coupon_percent_accepts_values_in_range` (`"10"`, `" 10% "`, `"0"`, `"100"` → Some)
- `parse_coupon_percent_rejects_out_of_range_and_garbage` (`"101"`, `"-1"`, `"abc"`, `""` → None)

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd reference && cargo test --test property --test differential --test trusted_boundary`
Expected: compile failure (missing modules/functions).

- [ ] **Step 3: Implement boundary, legacy, and exports**

Implement functions and `pub mod boundary; pub mod pricing_legacy;` in `src/lib.rs`. Keep differential test's LCG seed printed for reproducibility.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd reference && cargo test --test property --test differential --test trusted_boundary -- --nocapture`
Expected: PASS; differential line shows `samples=5000`, `mismatches=0`, `allowlisted>0`; property config 256 cases.

- [ ] **Step 5: Commit**

```bash
git add reference/src/lib.rs reference/src/boundary.rs reference/src/pricing_legacy.rs reference/tests/property.rs reference/tests/differential.rs reference/tests/trusted_boundary.rs
git commit -m "add boundary codec, legacy oracle, property and differential tests"
```

---

### Task 4: Auth token state machine (TDD)

**Files:**
- Create: `reference/src/auth.rs`
- Modify: `reference/src/lib.rs`
- Test: `reference/tests/auth_tests.rs`

**Interfaces:**
- `pub enum Role { User, Admin }` (Copy, PartialEq, Eq, Debug)
- `pub enum TokenState { Issued, Active, Revoked, Expired }` (Copy, PartialEq, Eq, Debug)
- `pub enum AuthError { InvalidTtl, NotIssued, NotActive, Revoked, Expired, Overflow }` (Copy, PartialEq, Eq, Debug)
- `pub struct Token { pub id: u8, pub role: Role, pub state: TokenState, pub issued_at: u64, pub expires_at: u64 }`
- Methods:
  - `Token::issue(id: u8, role: Role, now: u64, ttl: u64) -> Result<Token, AuthError>` — `ttl == 0` → `InvalidTtl`; overflow `now + ttl` → `Overflow`; state `Issued`, `expires_at = now + ttl`.
  - `activate(&mut self) -> Result<(), AuthError>` — `Issued` → `Active`; otherwise `NotIssued` (terminal states return `Revoked`/`Expired` respectively to keep diagnostics; explicit rule: `Revoked`→`Err(AuthError::Revoked)`, `Expired`→`Err(AuthError::Expired)`, `Active`→`Err(AuthError::NotIssued)`).
  - `refresh(&mut self, now: u64, ttl: u64) -> Result<(), AuthError>` — only `Active` and `now < expires_at`; `ttl == 0` → `InvalidTtl`; overflow → `Overflow`; `Revoked` → `Err(Revoked)`; `Expired` or `now >= expires_at` (also sets state `Expired`) → `Err(Expired)`; otherwise sets `expires_at = now + ttl`, stays `Active`, never changes `role`/`id`/`issued_at`.
  - `revoke(&mut self) -> Result<(), AuthError>` — `Active` or `Issued` → `Revoked`; already `Revoked` → `Err(Revoked)`; `Expired` → `Err(Expired)`.
  - `expire_if_due(&mut self, now: u64) -> bool` — if `Active`/`Issued` and `now >= expires_at` sets `Expired`, returns true; else false (terminal states stay terminal).
  - `is_usable(&self, now: u64) -> bool` — true iff `state == Active && now < expires_at`.

- [ ] **Step 1: Write failing auth tests**

`tests/auth_tests.rs` (at least these exact names):
- `issue_rejects_zero_ttl_and_overflow`
- `activate_only_from_issued`
- `active_unexpired_token_is_usable_and_usable_at_boundary_is_false` (usable at `expires_at - 1`, not at `expires_at`)
- `refresh_after_revoke_returns_revoked_and_never_resurrects`
- `refresh_after_expiry_returns_expired_and_marks_expired`
- `revoke_is_terminal` (activate/refresh/expire/revoke after revoke leave state `Revoked`)
- `role_and_identity_immutable_across_refresh`
- `expire_if_due_transitions_once`

- [ ] **Step 2: Run test to verify it fails**

Run: `cd reference && cargo test --test auth_tests`
Expected: compile failure (module missing).

- [ ] **Step 3: Implement `auth.rs` and export module**

Implement exact state machine and error mapping above. No external clock dependency; `now` always passed in (clock becomes a `// TRUSTED:` boundary in Task 8 if wrapped; not needed here).

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd reference && cargo test --test auth_tests`
Expected: PASS, 8 tests.

- [ ] **Step 5: Commit**

```bash
git add reference/src/lib.rs reference/src/auth.rs reference/tests/auth_tests.rs
git commit -m "add auth token state machine with tests"
```

---

### Task 5: verify.sh, diff-triggered checklist engine, receipt validator

**Files:**
- Create: `reference/scripts/verify.sh`
- Create: `reference/scripts/diff-checklist.mjs`
- Create: `reference/scripts/diff-checklist.test.mjs`
- Create: `reference/evaluation/checklist.json`
- Create: `reference/scripts/check-receipt.mjs`
- Create: `reference/scripts/check-receipt.test.mjs`

**Interfaces:**
- `diff-checklist.mjs <path> [...]` reads `reference/evaluation/checklist.json` (`items: [{id, trigger: [globs], check, origin}]`), matches changed paths against globs (supports `**` and `*`), prints matching items sorted by `id` as `ID | TRIGGER | CHECK | ORIGIN`; exits 0. `--json` prints JSON array.
- `checklist.json` has 12 items, including: pricing file trigger (`reference/src/pricing.rs`, `**/pricing*.rs`) → boundary (`==` vs `>=`, coupon-before-cutoff) origin `DC-PRICING-1`; auth file trigger (`reference/src/auth.rs`, `**/auth*.rs`) → revoked/expired biconditional origin `DC-AUTH-2`; boundary trigger → parsing tests; scripts/trust gate trigger → gate tests; docs trigger → links/citations. Origins reference public source URLs/patterns or demo decision-card IDs only.
- `check-receipt.mjs <file.md>` validates a receipt contains `## Verification Receipt`, `**Commit:**`, `**Verified-By:**`, table header with `Requirement / Behavior | Status | Evidence / Artifact | Notes / Assumptions`, at least one row, every status in `{Proven, Tested, Trusted, Not applicable}`, and lines `Spec Mutation Score:`, `Proof Escapes`, `New // TRUSTED: Assumptions`; exits non-zero with message on violation.

- [ ] **Step 1: Write failing node:test suites**

`diff-checklist.test.mjs` cases:
- paths matching no trigger → `[]`
- `reference/src/pricing.rs` → includes `PRI-1`
- `reference/src/auth.rs`, `reference/src/pricing.rs` → both `AUTH-1`/`PRI-1`, sorted by id
- `--json` output parses and items have `id`, `check`, `origin`.

`check-receipt.test.mjs` creates a valid fixture and mutated fixtures (missing header, bad status `Verified`, missing `Verified-By`) and asserts exit codes 0/1.

Run both with `node --test reference/scripts/diff-checklist.test.mjs reference/scripts/check-receipt.test.mjs`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `node --test reference/scripts/diff-checklist.test.mjs reference/scripts/check-receipt.test.mjs`
Expected: FAIL (scripts missing).

- [ ] **Step 3: Implement scripts, checklist data, and verify.sh**

`verify.sh`: `set -euo pipefail`; `cd` crate root; runs `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings`, `cargo test`; prints elapsed time; exits non-zero on failure. Formal checks intentionally separate (CI/trust gate).

- [ ] **Step 4: Run tests to verify they pass**

Run: `node --test reference/scripts/diff-checklist.test.mjs reference/scripts/check-receipt.test.mjs && bash reference/scripts/verify.sh`
Expected: node tests pass; verify.sh exit 0 and reports timing.

- [ ] **Step 5: Commit**

```bash
git add reference/scripts/verify.sh reference/scripts/diff-checklist.mjs reference/scripts/diff-checklist.test.mjs reference/evaluation/checklist.json reference/scripts/check-receipt.mjs reference/scripts/check-receipt.test.mjs
git commit -m "add verify script, checklist engine, and receipt validator"
```

---

### Task 6: Verus contracts, SPOTs, and spec-clause mutation harness (pricing)

**Files:**
- Create: `reference/verification/intent/pricing-intent.md`
- Create: `reference/verification/spots/pricing_spots.rs` (compiled into `src/pricing.rs` via `include!` or separate `#[path]` module so `cargo verus verify` checks it; chosen mechanism documented in file)
- Modify: `reference/src/pricing.rs`
- Create: `reference/scripts/mutate-spec.py`
- Create: `reference/scripts/mutate-spec.test.py`

**Interfaces:**
- `pricing-intent.md`: decision cards `DC-PRICING-1` (cutoff inclusive at `$50` after coupon), `DC-PRICING-2` (coupon floor rounding), `DC-PRICING-3` (coupon applied before shipping cutoff), `DC-PRICING-4` (subtotal bounded at `MAX_SUBTOTAL_CENTS`; inputs beyond are rejected at trusted boundary), spec landscape table (`Prove` vs `Trust` vs `Not applicable`), and plain-language intent.
- `src/pricing.rs` keeps exported plain Rust functions and adds `use vstd::prelude::*; verus! { ... }` contracts (or an equivalent in-place arrangement where `cargo test` passes and `cargo verus verify` verifies the exact same functions; document mechanism in file header). Required ensures:
  - `apply_coupon`: requires `percent <= 100`, ensures `result as u128 == (subtotal_cents as u128 * (100 - percent) as u128) / 100`.
  - `shipping_fee`: ensures `result == if total_after_discount_cents >= FREE_SHIPPING_THRESHOLD_CENTS { 0 } else { SHIPPING_FEE_CENTS }`.
  - `order_total`: requires `subtotal_cents <= MAX_SUBTOTAL_CENTS && percent <= 100`, ensures equals `apply_coupon(...) + shipping_fee(apply_coupon(...))` with exact arithmetic.
- SPOTs (concrete proof functions verified by Verus, one per decision card positive/negative side): `spot_shipping_at_exactly_5000_is_free`, `spot_shipping_at_4999_costs_500`, `spot_coupon_applied_before_cutoff_5000_at_10_percent_yields_5000`, `spot_coupon_100_percent_is_zero`, `spot_coupon_floor_rounding_101_at_10_percent_is_90`, `spot_apply_coupon_zero_percent_identity`.
- `mutate-spec.py` supports `--selftest` (tests clause-flip detection on a fixture), `--backend verus|tla|all`, prints JSON lines/table of `{id, file, description, status: killed|survived|unviable, killer: proof|spot|tlc|none}` and exits non-zero only on survivor (not unviable). For each mutant it copies the files to a scratch dir under `reference/evaluation/scratch/`, applies one exact string replacement, runs `cargo verus verify` or TLC; Verus mutants killed by failure; survivors reported. Mutation list (at least 6):
  1. pricing ensures cutoff `>=` → `>`
  2. pricing `100 - percent` → `101 - percent`
  3. pricing result `==` formula → `<=` formula (weakened spec; only SPOT should kill? design expects classification; if survivor, record honestly)
  4. pricing remove `requires percent <= 100`
  5. TLA+ remove `RevokedNeverUsable` invariant from cfg / weaken it
  6. TLA+ allow `Refresh` from `revoked` (resurrect)
  - Status classification includes killer; survivors must be shown in results (no hiding).

- [ ] **Step 1: Write failing SPOTs first**

Create `pricing_spots.rs` with the six `proof fn` SPOTs (using `assert`/`requires`/`ensures` and calling `crate::pricing::*`). Run `cd reference && export PATH="../.tools/verus-arm64-macos:$PATH" && cargo verus verify` — Expected: FAIL because `pricing.rs` functions lack `ensures` (Verus cannot prove concrete outputs). Record the error.

- [ ] **Step 2: Write intent artifact + decision cards**

Author `verification/intent/pricing-intent.md` with decision cards and spec landscape as above.

- [ ] **Step 3: Add Verus contracts to `pricing.rs` until SPOTs pass**

Add `verus!` wrapper and contracts; run `cargo verus verify` and `cargo test` until both pass. (If plain cargo + verus wrapping mechanism differs, document exact arrangement in file and trust gate; keep same source bytes verified and compiled.)

- [ ] **Step 4: Write failing `mutate-spec.py` selftest**

`mutate-spec.test.py` uses Python `unittest` to test `apply_mutation` exact replacement and classification parsing; run `python3 reference/scripts/mutate-spec.test.py` → FAIL (module missing).

- [ ] **Step 5: Implement `mutate-spec.py` and run selftest + real Verus mutations**

Run: `python3 reference/scripts/mutate-spec.py --backend verus`
Expected: selftest passes; each pricing mutant reported killed with `killer: proof` or `spot`; no `survived` (if a mutant survives, keep it visible in output and note in RESULTS.md).

- [ ] **Step 6: Commit**

```bash
git add reference/src/pricing.rs reference/verification/intent/pricing-intent.md reference/verification/spots/pricing_spots.rs reference/scripts/mutate-spec.py reference/scripts/mutate-spec.test.py
git commit -m "add pricing intent, verus contracts, spots, and spec mutation harness"
```

---

### Task 7: TLA+ auth model, TLC check, trace extraction/replay, auth spec mutations

**Files:**
- Create: `reference/verification/intent/auth-intent.md`
- Create: `reference/verification/tla/AuthToken.tla`
- Create: `reference/verification/tla/AuthToken.cfg`
- Create: `reference/scripts/run-tlc.sh`
- Create: `reference/scripts/tla-traces.py`
- Create: `reference/verification/tla/traces.json` (generated by script, committed deterministic output)
- Test: `reference/tests/trace_replay.rs`
- Modify: `reference/scripts/mutate-spec.py` (TLA mutation backend)

**Interfaces:**
- `auth-intent.md`: decision cards `DC-AUTH-1` (issue with `ttl > 0`), `DC-AUTH-2` (biconditional: active unexpired token must be usable; all other states must be rejected), `DC-AUTH-3` (revoked/expired terminal; never resurrected by refresh/activate), `DC-AUTH-4` (role/id/issued_at immutable), spec landscape + trusted clock boundary note.
- `AuthToken.tla` finite model: variables `state ∈ {"issued","active","revoked","expired"}`, `expiry ∈ 0..3`, `now ∈ 0..3`, `role ∈ {"user","admin"}` initialized to `"user"`; named actions `Issue`, `Activate`, `Refresh`, `Revoke`, `Expire`, `Tick` (all keep `role` UNCHANGED, except a spec mutant that changes it); `Spec == Init /\ [][Next]_vars`; invariants `TypeOK`, `UsableImpliesActive`, `RevokedNeverUsable`, `ExpiredNeverUsable`, `RefreshOnlyFromActive`, `RoleNeverChanges` (`role = "user"`), `NoResurrection`. `AuthToken.cfg` lists `SPECIFICATION Spec`, `INVARIANT` all invariants, `CHECK_DEADLOCK FALSE`.
- `run-tlc.sh` resolves Java (`$JAVA_HOME/bin/java` or `$(brew --prefix openjdk@21)/bin/java`), runs `tla2tools.jar -config AuthToken.cfg -dump dot,actionlabels verification/tla/AuthToken.dot AuthToken.tla` from repo root `reference/`, saves TLC output, exits non-zero on error; prints `distinct states` and `0 states left on queue`.
- `tla-traces.py` parses `AuthToken.dot` nodes/edges (labels are `/\ field = value` lines with `state`, `expiry`, `now`, `role`; edge labels are action names), enumerates all action paths starting from init up to length 4, writes `traces.json`: `[{"actions": ["Issue","Activate",...], "states": [{state, expiry, now, role}, ...]}]`. Errors on malformed dot.
- `tests/trace_replay.rs` reads `include_str!("../verification/tla/traces.json")` via a tiny JSON parser or generated Rust module `verification/tla/traces.rs` (choose generated Rust via `tla-traces.py --rust` to avoid extra deps; record choice); replays each trace against `auth::Token` with a small transition adapter for `Refresh`/`Revoke`/`Expire` and asserts each resulting `(state, expiry, now, role)` matches the model state. Test name `replays_every_tla_trace_without_divergence`; prints `trace replay: <N> traces, <M> steps`.

- [ ] **Step 1: Author auth intent + TLA+ model + cfg; run TLC (expected pass)**

Run: `bash reference/scripts/run-tlc.sh`
Expected: TLC completes, prints distinct states (record exact number), `0 states left on queue`, no invariant violation.

- [ ] **Step 2: Write failing trace replay test**

Create fixture `traces.json` from `tla-traces.py`? TDD: first write `tests/trace_replay.rs` expecting at least one trace and asserting replay; generate traces from dot; if Rust adapter missing, test fails. Run `cd reference && cargo test --test trace_replay` → Expected: FAIL (missing traces/adapters).

- [ ] **Step 3: Implement trace extractor and Rust replay adapter; run test**

Implement `tla-traces.py`, generate `traces.json`, write replay loop; run test → PASS, prints trace/step counts.

- [ ] **Step 4: Extend mutate-spec.py TLA mutations and run**

Add TLA mutants:
- Remove `RevokedNeverUsable` from cfg invariant list → Expected killed by TLC? Removing invariant doesn't create failure! Better mutant should change spec such that invariant is violated while invariant still checked: e.g., allow `Refresh` from `revoked` (adds resurrection) → `RevokedNeverUsable` or `NoResurrection` fails; and weaken `Expire` transition to allow expiry state to become active. Mutation spec list must ensure killing by TLC counterexample. Use mutations: (a) `Refresh` guard `state = "active"` → `state \in {"active","revoked"}`; (b) `Expire`/`Activate` guard allows `expired` → `active`; (c) `Issue` allow `ttl`? Keep exact strings.
Run `python3 reference/scripts/mutate-spec.py --backend tla`; Expected each TLA mutant killed with `killer: tlc`.

- [ ] **Step 5: Commit**

```bash
git add reference/verification/intent/auth-intent.md reference/verification/tla reference/scripts/run-tlc.sh reference/scripts/tla-traces.py reference/tests/trace_replay.rs reference/scripts/mutate-spec.py
git commit -m "add tla auth model, trace replay, and spec mutations"
```

---

### Task 8: Trust gate, TRUSTED annotations/manifest, PR receipt, CI workflow

**Files:**
- Create: `reference/scripts/trust-gate.mjs`
- Create: `reference/scripts/trust-gate.test.mjs`
- Create: `reference/verification/verified-sources.json`
- Create: `reference/scripts/record-verified-hashes.sh`
- Create: `reference/PR_RECEIPT.md`
- Create: `reference/scripts/ci-local.sh`
- Create: `.github/workflows/verification.yml`
- Modify: `reference/src/boundary.rs` (ensure TRUSTED annotations match tests)

**Interfaces:**
- `trust-gate.mjs [--root <dir>] [--manifest <file>] [--tests <file>]`: scans verified sources from manifest entries; checks:
  1. verified source contains no `assume(`, `admit(`, `sorry`, `external_body`, `unsafe {` (outside comments/string literals; strip `//` comments and simple string literals first; allowlist none).
  2. every `// TRUSTED:` comment in `src/**/*.rs` has non-empty justification (min 20 chars after colon) and a following `// TRUSTED-TEST: <path>::<fn>` whose `<fn>` exists in `<path>` (`#[test]` or `fn <fn>(`).
  3. every manifest entry's current file sha256 equals recorded sha256; manifest lists `src/pricing.rs` verified by `verus`.
  4. output `trust gate: <n> verified sources, <n> trusted boundaries, 0 escapes`; exit 0; seeded violations exit 1 with specific message.
- `verified-sources.json`: `{ "verus": [{"path": "src/pricing.rs", "sha256": "<hex>", "verified_by": "cargo verus verify"}] }`; generated by `record-verified-hashes.sh` only after `cargo verus verify` exits 0.
- `PR_RECEIPT.md`: valid receipt per `check-receipt.mjs` with statuses Proven (pricing formulas), Tested (trusted boundary + differential), Trusted (boundary parsers), Not applicable (UI), spec mutation score, escapes 0, new TRUSTED assumptions list (2).
- `.github/workflows/verification.yml`: jobs `empirical` (checkout, fetch base REVIEW.md, cargo fmt/clippy/test, verify.sh) and `formal-and-trust` (fetch tools, Verus verify, TLC, mutate-spec, trust-gate, check-receipt), `GATE_MODE: observe` for stamp gate; uses `ubuntu-latest` steps adapted for Linux Verus download (or document macOS arm64 local limitation via ci-local).
- `ci-local.sh`: runs verify.sh, `cargo verus verify`, `run-tlc.sh`, `mutate-spec.py --backend all`, `trust-gate.mjs`, `check-receipt.mjs PR_RECEIPT.md`, stamp gate tests, and writes/tees summary to `reference/RESULTS-ci.log` (git-ignored or committed generated log? commit summary to RESULTS.md later; log git-ignored).

- [ ] **Step 1: Write failing trust-gate tests**

`trust-gate.test.mjs` uses temp fixture dirs and `child_process.spawnSync`; cases:
1. clean fixture: manifest hash matches, no escapes, TRUSTED comment + test exists → exit 0, prints `0 escapes`.
2. seeded `admit()` in verified file → exit 1, message `proof escape`.
3. `// TRUSTED:` with empty justification or missing `TRUSTED-TEST` / missing test fn → exit 1, message `trusted`.
4. stale manifest hash (file edited) → exit 1, message `hash mismatch`.
5. `assume(` inside a `//` comment is ignored → exit 0.
Run `node --test reference/scripts/trust-gate.test.mjs` → Expected: FAIL (script missing).

- [ ] **Step 2: Implement trust-gate.mjs and record-verified-hashes.sh**

Make tests pass. Then run `bash reference/scripts/record-verified-hashes.sh` (runs Verus verify, writes manifest).

- [ ] **Step 3: Write PR_RECEIPT.md, CI workflow, ci-local.sh**

Run `node reference/scripts/check-receipt.mjs reference/PR_RECEIPT.md` → exit 0. Validate workflow YAML structure quickly with Python `yaml` if available, else a Node script/JSON check; document.

- [ ] **Step 4: Run trust gate and full local CI**

Run: `node reference/scripts/trust-gate.mjs` → Expected: exit 0, `trust gate: 1 verified sources, 2 trusted boundaries, 0 escapes`. Run `bash reference/scripts/ci-local.sh` (may take a few minutes with mutations) → Expected exit 0 with summary.

- [ ] **Step 5: Commit**

```bash
git add reference/scripts/trust-gate.mjs reference/scripts/trust-gate.test.mjs reference/verification/verified-sources.json reference/scripts/record-verified-hashes.sh reference/PR_RECEIPT.md reference/scripts/ci-local.sh .github/workflows/verification.yml reference/src/boundary.rs
git commit -m "add trust gate, receipt, and CI workflow"
```

---

### Task 9: Mutation testing, seeded-defect layered evaluation, and test pruning

**Files:**
- Create: `reference/evaluation/defects.json`
- Create: `reference/scripts/eval-layers.py`
- Create: `reference/scripts/eval-layers.test.py`
- Create: `reference/scripts/mutate-code.sh`
- Modify: `reference/tests/unit_baseline.rs` (prune superseded pricing tests)
- Output: `reference/RESULTS.md` (initial measurements; completed Task 10)

**Interfaces:**
- `evaluation/defects.json`: 12 seeded code defects (clearly labeled seeded in `evaluation/README.md`), each `{id, module: "pricing"|"auth", file, find, replace, description, origin}`; cover boundary `>=`→`>`, coupon `100 - percent`→`101 - percent`, coupon-before-shipping order swap, rounding floor→ceil, overflow guard removal, `percent <= 100` check removal (pricing) and auth revoked usable, expired usable, refresh resurrects revoked, refresh from issued, role mutation on refresh, `now < expires_at`→`now <= expires_at` (auth). Defects must be applied to current source and be detectable by at least one layer.
- `eval-layers.py [--stage v1|v2|all]`: copies `reference/` (excluding `target/`, `.tools/`, `evaluation/scratch/`) into scratch per defect, applies find/replace (error if find not found), runs:
  - `v1` = `cargo test --test unit_baseline --test property --test differential --test auth_tests --test trusted_boundary` (empirical baseline before formal)
  - `v2` = `v1` plus `cargo verus verify` (pricing defects) and `cargo test --test trace_replay` (auth defects); a defect is detected if any stage command exits non-zero.
  - Also runs clean baseline (no defect) and asserts v1 and v2 both pass (no false positives).
  - Outputs JSON summary `{defects: [{id, v1_detected, v2_detected, by}], clean_baseline: {v1_pass, v2_pass}}`, prints table, exits non-zero if clean baseline fails or if any `v2_detected` is false.
- `mutate-code.sh`: installs `cargo-mutants` via brew if missing, runs diff-scoped/selected `cargo mutants` on `src/pricing.rs` and `src/auth.rs`, writes output to `reference/evaluation/mutants.out`; records total/killed/survived/timeout counts in `RESULTS.md`. If brew install is unavailable, fail with clear message (do not silently skip); fallback documented if needed via ledger ruling.
- Pruning: remove 4 superseded example tests from `tests/unit_baseline.rs` (`coupon_ten_percent_of_1000_is_900`, `coupon_rounds_down`, `shipping_free_at_exactly_5000`, `shipping_costs_500_below_5000`), retaining `order_total_*` and all property/differential/trusted/auth tests; record before/after `cargo test` count in RESULTS.md.

- [ ] **Step 1: Write failing eval-layers selftest**

`eval-layers.test.py`: unit tests for scratch-copy/apply-replacement/classification logic (use tiny fixture, no cargo). Run `python3 reference/scripts/eval-layers.test.py` → FAIL.

- [ ] **Step 2: Implement eval-layers.py + defects.json + evaluation/README.md; run selftest**

Run selftest → PASS. Then run `python3 reference/scripts/eval-layers.py --stage all` and capture exact results (expect all clean baseline pass; record v1 vs v2 detection counts). If a seeded defect survives v2, fix test/contract/defect definition so the benchmark is meaningful (do not hide survivors).

- [ ] **Step 3: Install cargo-mutants and run code mutation**

Run `bash reference/scripts/mutate-code.sh`; capture mutant totals/killed/survived and record in `reference/RESULTS.md`. Note surviving mutants honestly (equivalent or gap).

- [ ] **Step 4: Prune superseded unit tests and rerun suite**

Remove the 4 tests; run `cd reference && cargo test` → all remaining tests pass; record before/after test counts in RESULTS.md.

- [ ] **Step 5: Commit**

```bash
git add reference/evaluation reference/scripts/eval-layers.py reference/scripts/eval-layers.test.py reference/scripts/mutate-code.sh reference/tests/unit_baseline.rs reference/RESULTS.md
git commit -m "add seeded evaluation, mutation run, and prune superseded tests"
```

---

### Task 10: Capture all measurements, write RESULTS.md, white paper, and SVG figures

**Files:**
- Create/Complete: `reference/RESULTS.md`
- Create: `docs/formal-verification-whitepaper.md` (~5,000–6,500 words)
- Create: `docs/figures/fig-01-spectrum.svg`
- Create: `docs/figures/fig-02-failure-modes.svg`
- Create: `docs/figures/fig-03-intent-proof-tcb.svg`
- Create: `docs/figures/fig-04-prooflab-architecture.svg`
- Create: `docs/figures/fig-05-measured-results.svg`
- Create: `docs/figures/fig-06-five-planes.svg`
- Modify: `docs/implementation-plan.md` and `docs/verifying-agent-code-at-scale.md` (top links to white paper + reference implementation)
- Create: `reference/README.md`

**Interfaces:**
- `RESULTS.md` sections: Environment/tool pins; Phase 0 gate results (stamp tests 7/7, verify timing); Phase 1 (test counts, property cases, differential counts, checklist triggers, mutation totals, seeded defect v1 detection); Phase 2 (Verus verified count/0 errors, SPOTs 6, spec mutation matrix incl. survivors, TLC distinct states/diameter/traces replayed, trust gate 1 source/2 boundaries/0 escapes + seeded violations caught, receipt validation); v1 vs v2 comparison table; pruning before/after; known limits. Every number has a reproducible command.
- White paper sections exactly matching design §4 order, first-person voice; in-text numbers match RESULTS.md; figure captions reference each SVG; sources/code section lists repo paths + external URLs with dates from research doc.
- SVG figures: valid standalone XML, `viewBox`, no external refs/scripts/CDNs, readable light background, titles/captions matching paper.

- [ ] **Step 1: Assemble RESULTS.md from actual command outputs**

Re-run each measurement command fresh; capture outputs into RESULTS.md (do not copy from memory). Include exact commands and environment (`rustc --version`, `node --version`, `python3 --version`, OpenJDK version, Verus tag, TLA+ jar version).

- [ ] **Step 2: Write `reference/README.md` mapping artifacts to `implementation-plan.md` phases**

Table mapping every Phase 0–2 deliverable to real file(s)/command, plus quickstart (`git clone`, `fetch-tools.sh`, `verify.sh`, `ci-local.sh`) and Phase 3 out-of-scope note.

- [ ] **Step 3: Author the white paper**

Write `docs/formal-verification-whitepaper.md` following design structure; ~5,000–6,500 words; bold executive-summary takeaways with measured numbers; honest limitations section; 10 principles; conclusion; sources. Embed figures `![Figure N. ...](./figures/fig-0N-....svg)`.

- [ ] **Step 4: Author SVG figures**

Six SVGs as listed; each includes title, labels, no external dependencies. Verify every `<svg` parses as XML via Python `xml.etree.ElementTree`.

- [ ] **Step 5: Cross-link existing docs**

Add a short "Reference implementation & white paper" callout near the top of `docs/implementation-plan.md` and `docs/verifying-agent-code-at-scale.md` pointing to `reference/` and the white paper without altering existing claims or ticking org-level exit gates.

- [ ] **Step 6: Commit**

```bash
git add reference/RESULTS.md reference/README.md docs/formal-verification-whitepaper.md docs/figures docs/implementation-plan.md docs/verifying-agent-code-at-scale.md
git commit -m "write formal verification white paper with measured results and figures"
```

---

### Task 11: Final audit and self-review

- [ ] **Step 1: Run full verification battery fresh**

Run:
- `bash reference/scripts/verify.sh` → exit 0; record timing
- `cd reference && PATH="../.tools/verus-arm64-macos:$PATH" cargo verus verify` → 0 errors
- `bash reference/scripts/run-tlc.sh` → 0 invariant violations; expected state count
- `python3 reference/scripts/mutate-spec.py --backend all` → expected kills/no hidden survivors
- `node reference/scripts/trust-gate.mjs` and `node --test reference/scripts/trust-gate.test.mjs` → pass
- `bash reference/scripts/check-verify-stamp.test.sh` → 7/7
- `node --test reference/scripts/diff-checklist.test.mjs reference/scripts/check-receipt.test.mjs` → pass
- `python3 reference/scripts/eval-layers.py --stage all` → clean baseline pass, expected detections
- `bash reference/scripts/ci-local.sh` → exit 0

- [ ] **Step 2: Audit papers/figures/links**

Python script checks: white paper word count 5,000–6,500; every relative markdown link/image path resolves; every number in exec summary/measurements appears in RESULTS.md; SVGs parse as XML and contain no `http`/`<script`; existing research doc links still valid; no fabricated claim strings (`TODO`, `TBD`, `fabricat`). Fix any gaps.

- [ ] **Step 3: Self-review whole branch against spec/plan (no subagent tool available)**

Read `git diff main...HEAD --stat` and key files as a fresh reviewer; verify spec coverage (goals, non-goals, anti-goals, constraints, all design deliverables), Review Focus tests exist, no unledgered deviations. Record minor findings; fix Critical/Important inline (with tests where behavior). Note review limitation in final message.

- [ ] **Step 4: Commit any fixes and report**

```bash
git add -A
git commit -m "final audit fixes"
```

Final message: branch name, commit SHAs, measured results summary, exact files, verification commands/outputs, and honest limitations (no independent LLM reviewer, demo scope, any surviving mutants/spec mutants).
