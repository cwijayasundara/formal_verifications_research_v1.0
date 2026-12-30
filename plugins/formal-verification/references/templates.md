# Templates

## The plan (PLAN.json)

The source of truth for intent, requirements, decisions, flow and approvals is `verification/<name>/PLAN.json` (`schema: "plan/v1"`). `INTENT_ARTIFACT.md`, `DECISIONS.json`, `plans/<name>.md` and `PLAN.html` are generated from it by `plan.py render | export-pdd | html`; never edit them by hand. The smallest valid plan, with one worked example per option:

```json
{
  "schema": "plan/v1", "name": "pricing", "source_commit": null, "state": "draft",
  "intent": "Plain-language intent.",
  "requirements": [{"id": "R1", "statement": "...", "critical": true, "disposition": "prove",
    "entrypoint": {"file": "src/pricing.rs", "symbol": "apply_coupon"}, "files": ["src/pricing.rs"],
    "decisions": ["DC-PRICING-2"], "evidence": "Verus ensures; SPOT"}],
  "decisions": [{"id": "DC-PRICING-2", "question": "...", "why_it_matters": "...", "origin": "agent",
    "status": "open", "anchor": {"node": "apply_coupon"},
    "options": [{"id": "a", "label": "...", "examples": [{"input": {"subtotal": 101, "percent": 10}, "output": {"payable": 91}}]},
                {"id": "b", "label": "...", "examples": [{"input": {"subtotal": 101, "percent": 10}, "output": {"payable": 90}}]}],
    "settled": null, "takes": [], "history": [{"event": "opened", "by": "intent-elicitor", "role": "agent", "on": "2026-12-29", "question": "..."}]}],
  "flow": {"nodes": [{"id": "apply_coupon", "kind": "step", "label": "apply_coupon"}], "edges": []},
  "out_of_scope": [], "trusted_inputs": [], "readiness": {"plan_check": null, "reviews": []}, "approvals": []
}
```

Optional keys: a decision's `recommended` (option id) and `binding` (`{"file": "src/cart.py", "symbol": "apply_coupon", "args": ["subtotal", "percent"], "result": "payable"}`, or a list with one per language), a diagram node's `requirements` and `trust` (lists of ids it rests on), and the plan's `scope` (globs) and `diagrams`. The people who may settle and approve are listed in `verification/approvers.json`: `{"people": [{"name": "Ana", "github": "ana"}]}`.

A settled decision records `settled: {option, by, role, on, why}` with `why` of at most 300 characters; `role` is never `agent`. The plan moves `draft` → `ready` → `approved` when a person types `/formal-verification:formalize-approve <name> <code>`, which marks both events `"via": "typed"`; any change to the binding content reverts it to `draft`. and Schemas

### Input limits and boundary cases

A requirement may declare the integer limits of its function's inputs. Declare them per function, and include in `at` the thresholds the function compares against:

```json
"inputs": {"total_after_discount_cents": {"min": 0, "at": [5000]}}
```

`min`, `max` and `at` are each optional, but one must be present. `plan.py boundaries` writes `boundaries.json` beside `PLAN.json` (`boundaries --check` fails when it is missing or stale):

```json
{"schema": "boundaries/v1", "plan": "pricing", "requirements": [
  {"id": "R2", "symbol": "shipping_fee",
   "accept": [{"total_after_discount_cents": 0}, {"total_after_discount_cents": 1},
              {"total_after_discount_cents": 4999}, {"total_after_discount_cents": 5000},
              {"total_after_discount_cents": 5001}],
   "refuse": [{"total_after_discount_cents": -1}]}]}
```

Accepted values are each limit and threshold with its two neighbours, kept inside the range; inputs are crossed in the order declared, the last varying fastest. Each refused case puts one input just outside its range and the others at their lowest allowed value (`min`, or else the smallest accepted value). A requirement may have at most 1000 cases. Integers are exact and can exceed 2^53, so a JavaScript reader must take care with larger values: `JSON.parse` rounds them.

## Decision card (in `INTENT_ARTIFACT.md`)

```markdown
### DC-PRICING-1 — Shipping cutoff boundary
- **Question:** Is the `$50.00` cutoff inclusive — is exactly `$50.00` free shipping?
- **Why it matters:** `>= 5000` makes `$50.00` free; `> 5000` charges `$5.00` at exactly `$50.00`.
- **Options:** (a) inclusive `>= 5000` (recommended), (b) strict `> 5000`.
- **Two-sided check:** free at or above threshold AND charged below it.
- **Decision:** confirmed by <person> on YYYY-MM-DD: inclusive after the coupon.
```

## Spec landscape table (in `INTENT_ARTIFACT.md`)

| Requirement | Disposition | Evidence / boundary |
| --- | --- | --- |
| Coupon floor formula for all valid inputs | **Prove** | Verus `ensures` + SPOTs |
| Legacy/new differential parity except intended change | **Test** | differential harness + allowlist |
| External text parser | **Trust** | `// TRUSTED:` wrapper + empirical test |
| UI latency | **Not applicable** | outside functional spec |

## `evidence/requirements.json`

```json
[
  {
    "id": "R1",
    "module": "pricing",
    "statement": "Coupon formula is exact and floor-rounded for all valid inputs",
    "critical": true,
    "status": "proven",
    "evidence": "src/pricing.rs (Verus contracts) + verification/spots/pricing_spots.rs",
    "notes": "Input domain: subtotal <= MAX_SUBTOTAL_CENTS, percent <= 100"
  },
  {
    "id": "R2",
    "module": "pricing",
    "statement": "Shipping is free iff discounted total >= 5000 cents",
    "critical": true,
    "status": "proven",
    "evidence": "verification/spots/pricing_spots.rs",
    "notes": "Inclusive boundary: 4999 costs 500, 5000 is free"
  },
  {
    "id": "R3",
    "module": "pricing",
    "statement": "External coupon text is parsed safely",
    "critical": false,
    "status": "trusted",
    "evidence": "src/boundary.rs // TRUSTED: + tests/trusted_boundary.rs",
    "notes": "Parser is outside the arithmetic proof"
  }
]
```

Statuses: `proven`, `tested`, `trusted`, `not_applicable`. `critical: true` means a wrong result defeats the module's purpose.

## `trust-config.json`

```json
{
  "verified_sources": [
    { "path": "src/pricing.rs", "sha256": "recorded-after-proof-passes" }
  ],
  "scan_files": ["src/pricing.rs", "verification/spots/pricing_spots.rs"],
  "trusted_roots": ["src"],
  "escape_patterns": ["\\bassume\\s*\\(", "\\badmit\\s*\\(", "\\bsorry\\b"]
}
```

Run `trust_gate.py --update-hashes` only after the verifier passes, then run `trust_gate.py --out evidence/trust.json`.

## `mutation-plan.json`

```json
{
  "command": ["cargo", "verus", "verify"],
  "mutants": [
    {
      "id": "V1-cutoff-strict",
      "file": "src/pricing.rs",
      "find": "result == if total_after_discount_cents >= FREE_SHIPPING_THRESHOLD_CENTS {",
      "replace": "result == if total_after_discount_cents > FREE_SHIPPING_THRESHOLD_CENTS {",
      "description": "make shipping cutoff strict instead of inclusive"
    }
  ]
}
```

Each `find` must match exactly once in the scratch copy. `command` is run from the workspace copy's root; per-mutant commands may override it. It must be a verifier or test runner that the plugin can read (`verdict-rules.md`, "Which tools count"), run directly and not through a shell. The command first runs on the unchanged code and must pass there. A mutant is killed only when that tool then reports a failed check. One that does not compile or cannot be loaded is unviable. Installed dependencies (`node_modules`, `.venv`, `.tools`) are linked into the copy. Results are written to `evidence/spec_mutation.json`.

## `// TRUSTED:` annotation pattern

```rust
// TRUSTED: external text parsing sits outside the verified arithmetic core; malformed input is rejected
// TRUSTED-TEST: tests/trusted_boundary.rs::parse_coupon_percent_accepts_values_in_range
pub fn parse_coupon_percent(raw: &str) -> Option<u64> { ... }
```

Justification: at least 20 characters. The mapped test must exist in the named file (a `fn <name>(` or `def <name>(`).

## `evidence/trust.json` (written by `trust_gate.py`)

```json
{
  "ok": true,
  "verified_sources": [
    { "path": "src/pricing.rs", "recorded_sha256": "...", "current_sha256": "...", "match": true }
  ],
  "scanned_files": ["src/pricing.rs"],
  "escapes": [],
  "trusted_boundaries": [
    { "file": "src/boundary.rs", "line": 13, "justification": "...", "test": "tests/trusted_boundary.rs::...", "test_exists": true }
  ],
  "findings": []
}
```

## `approved_equivalents.json` (person-owned)

```json
[
  {
    "id": "M2-weak-clause",
    "approved_by": "Reviewer Name",
    "reviewer_model_family": "different-model-family",
    "reason": "Mutant is observably equivalent because ..."
  }
]
```

Only a person may add an entry; an independent reviewer from a different model family must confirm the equivalence claim.

## PR receipt (generated by `receipt.py`)

```markdown
## Verification Receipt

**Commit:** `<sha>`
**Verified-By:** `verification-evidence, formal-gate, proof_pack`
**Verdict:** `PROVEN`

| Requirement / Behavior | Status | Evidence / Artifact | Notes / Assumptions |
| --- | --- | --- | --- |
| Shipping is free at or above $50 after coupon (`R2`) | **Proven** | `verification/spots/pricing_spots.rs` | critical requirement |
| External coupon text parsing (`R3`) | **Trusted** | `src/boundary.rs // TRUSTED:` + tests | parser outside proof |

- **Spec Mutation Score:** `9/9 killed` (0 survived, 0 unviable)
- **Proof Escapes (`assume`/`admit`/`sorry`):** `0`
- **New `// TRUSTED:` Assumptions:** `2`
```

## Diff-triggered checklist (in the target repo's `REVIEW.md`)

```markdown
- **PRI-1** — Trigger: `src/pricing.rs`, `**/pricing*.rs`. Check: Is the $50 cutoff applied after the coupon, inclusive (>=), with floor rounding? Origin: DC-PRICING-1/2/3.
- **AUTH-1** — Trigger: `src/auth.rs`, `**/auth*.rs`. Check: Are revoked and expired terminal, and can refresh/activate resurrect them? Origin: DC-AUTH-3.
- **TRUST-1** — Trigger: `src/boundary.rs`. Check: Does every // TRUSTED: wrapper have a passing test and zero escapes? Origin: trust gate.
```
