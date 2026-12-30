# ProofLab PR Verification Receipt

## Verification Receipt

**Commit:** `working-tree-demo`
**Verified-By:** `verify-skill, property-tests, differential-tests, verus-proof, tlc-model, trace-replay, trust-gate`
**Mode:** `observe`

| Requirement / Behavior | Status | Evidence / Artifact | Notes / Assumptions |
| --- | --- | --- | --- |
| Coupon and shipping formulas correct for all valid inputs | **Proven** | `src/pricing.rs` (Verus contracts) | Inputs `0..=MAX_SUBTOTAL_CENTS`, coupon `0..=100` |
| Shipping bisection (`fee == 0` iff discounted total >= 5000) | **Proven** | `verification/spots/pricing_spots.rs` + TLA-style boundary tests | Concrete SPOTs at 4999/5000/5001 |
| Auth token state machine terminal-state safety and role immutability | **Proven** | `verification/tla/AuthToken.tla`, TLC invariants | Finite model, bounded time/TTL; model check = exhaustive within bounds |
| Model-to-code conformance for auth transitions | **Tested** | `tests/trace_replay.rs` over TLA+-generated traces | Traces from TLC state graph, depth 4 |
| Trusted text parsing boundary | **Tested** | `tests/trusted_boundary.rs` | `decode_rule`, `parse_coupon_percent`, `parse_subtotal_cents` wrappers; the author signed off `parse_subtotal_cents` on 2026-12-30 |
| Caller-supplied clock value | **Trusted** | Explicit `now` parameter in `src/auth.rs` | Persistence/clock source is outside the state machine |
| UI latency and rendering | **Not applicable** | — | Outside functional spec |

- **Spec Mutation Score:** `9/9 killed` (6 Verus contract mutants, 3 TLA+ model mutants; 0 survived)
- **Proof Escapes (`assume`/`admit`/`sorry`):** `0`
- **New `// TRUSTED:` Assumptions:** `3` (`decode_rule`, `parse_coupon_percent`, `parse_subtotal_cents`; each mapped to a passing empirical test)
