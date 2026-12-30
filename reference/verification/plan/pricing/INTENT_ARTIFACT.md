# pricing Intent Artifact

Generated from `PLAN.json` by `plan.py`. Do not edit by hand; edit the plan and run `plan.py render`.

## Intent

Customers receive a percentage coupon on a subtotal in cents. The discounted total is rounded down to whole cents. Shipping costs $5.00 unless the discounted total is at least $50.00, in which case shipping is free. The order total is the discounted subtotal plus the shipping fee. Inputs outside the supported domain (subtotal above MAX_SUBTOTAL_CENTS or percent above 100) are rejected at the trusted boundary.

## Decision cards

### DC-PRICING-1 — Is exactly $50.00 (5000 cents) free shipping, evaluated after the coupon?

- **Status:** settled
- **Why it matters:** With &gt;= the discounted total pays 5000; with &gt; it pays 5500.
- **Option a: Inclusive: free at total &gt;= 5000** — Customers at exactly the threshold pay nothing for shipping

  | Input | Output | Outcome |
  | --- | --- | --- |
  | percent=0, subtotal_cents=5000 | shipping_cents=0, total_cents=5000 | accepts |

- **Option b: Exclusive: free only above 5000** — The threshold itself is charged

  | Input | Output | Outcome |
  | --- | --- | --- |
  | percent=0, subtotal_cents=5000 | shipping_cents=500, total_cents=5500 | accepts |

- **Decision:** Inclusive: free at total &gt;= 5000, settled by **Chaminda Wijayasundara** (role author) on 2026-12-29.
- **Why:** Exactly $50.00 after the coupon ships free; the boundary is inclusive.

History: opened by intent-elicitor on 2026-12-29; settled by Chaminda Wijayasundara on 2026-12-29

### DC-PRICING-2 — When a percentage coupon does not divide evenly, what is rounded and which way?

- **Status:** settled
- **Why it matters:** At subtotal 101 and 10 percent the two readings charge different totals.
- **Option a: Round the discount down** — The customer never pays more than the exact discount

  | Input | Output | Outcome |
  | --- | --- | --- |
  | percent=10, subtotal_cents=101 | discount_cents=10, payable_cents=91 | accepts |

- **Option b: Floor the discounted total** — The shipped, proved behaviour; the intent wording is corrected to match it

  | Input | Output | Outcome |
  | --- | --- | --- |
  | percent=10, subtotal_cents=101 | discount_cents=11, payable_cents=90 | accepts |

- **Decision:** Floor the discounted total, settled by **Chaminda Wijayasundara** (role author) on 2026-12-29.
- **Why:** Keep the shipped, proved behaviour; the intent wording is corrected to match it.

| Take | Stance | Note |
| --- | --- | --- |
| evaluator-agent (Opus 5.6 and Sonnet 5.6 runs) | objects | The evaluator runs blocked clean pricing over rounding, reading 'the discount is rounded down' in the earlier intent text; overruled by the author's decision. |

History: opened by intent-elicitor on 2026-12-29; settled by Chaminda Wijayasundara on 2026-12-29; take by evaluator-agent (Opus 5.6 and Sonnet 5.6 runs) on 2026-12-26

### DC-PRICING-3 — Is the legacy behaviour (cutoff checked before the coupon) a bug or an intended change?

- **Status:** settled
- **Why it matters:** The differential test allowlists exactly this difference.
- **Option a: Intended change: the cutoff applies to the discounted total** — The only allowlisted difference between legacy and new

  | Input | Output | Outcome |
  | --- | --- | --- |
  | percent=10, subtotal_cents=5000 | legacy_total_cents=4500, new_total_cents=5000 | accepts |

- **Option b: Keep parity with the legacy order** — No migration difference

  | Input | Output | Outcome |
  | --- | --- | --- |
  | percent=10, subtotal_cents=5000 | legacy_total_cents=4500, new_total_cents=4500 | accepts |

- **Decision:** Intended change: the cutoff applies to the discounted total, settled by **Chaminda Wijayasundara** (role author) on 2026-12-29.
- **Why:** The cutoff applies to the discounted total; this is the one allowlisted migration change.

History: opened by intent-elicitor on 2026-12-29; settled by Chaminda Wijayasundara on 2026-12-29

### DC-PRICING-4 — What happens above the supported maximum subtotal or above 100 percent?

- **Status:** settled
- **Why it matters:** The verified core assumes valid inputs; the boundary must reject the rest.
- **Option a: Reject at the trusted boundary** — MAX_SUBTOTAL_CENTS = 100_000_000_000; the verified core assumes valid input

  | Input | Output | Outcome |
  | --- | --- | --- |
  | percent=10, subtotal_cents=100 | payable_cents=90 | accepts |
  | percent=10, subtotal_cents=100000000001 | rejected=subtotal exceeds supported maximum | rejects |

- **Option b: Accept any subtotal** — Risk of overflow in the verified arithmetic

  | Input | Output | Outcome |
  | --- | --- | --- |
  | percent=10, subtotal_cents=100000000001 | payable_cents=90000000000 | accepts |

- **Decision:** Reject at the trusted boundary, settled by **Chaminda Wijayasundara** (role author) on 2026-12-29.
- **Why:** The verified core assumes valid input; the trusted boundary rejects the rest.

History: opened by intent-elicitor on 2026-12-29; settled by Chaminda Wijayasundara on 2026-12-29

## Spec landscape

| Requirement | Disposition | Critical | Entrypoint | Decisions | Evidence |
| --- | --- | --- | --- | --- | --- |
| R1 | **Prove** | yes | apply_coupon | DC-PRICING-2 | Verus ensures on apply_coupon; SPOTs spot_coupon_floor_rounding_101_at_10_percent_is_90, spot_coupon_100_percent_is_zero, spot_apply_coupon_zero_percent_identity |
| R2 | **Prove** | yes | shipping_fee | DC-PRICING-1 | Verus ensures on shipping_fee; SPOTs spot_shipping_at_exactly_5000_is_free, spot_shipping_at_4999_costs_500 |
| R3 | **Prove** | yes | order_total | DC-PRICING-1, DC-PRICING-2 | Verus ensures on order_total; SPOT spot_coupon_applied_before_cutoff_5000_at_10_percent_yields_5000 |
| R4 | **Trust** | no | — | DC-PRICING-4 | // TRUSTED: wrappers in src/boundary.rs; tests/trusted_boundary.rs |
| R5 | **Trust** | no | — | — | // TRUSTED: decode_rule, parse_coupon_percent; TRUSTED-TEST in tests/trusted_boundary.rs; fuzz-boundary.sh |
| R6 | **Test** | no | — | DC-PRICING-3 | tests/differential.rs with the approved-diff allowlist |
| R7 | **Not_applicable** | no | — | — | Outside this functional spec |

Input limits:

- R1: subtotal_cents: minimum 0, maximum 100000000000; percent: minimum 0, maximum 100
- R2: total_after_discount_cents: minimum 0, no maximum, threshold 5000
- R3: subtotal_cents: minimum 0, maximum 100000000000, threshold 5000; percent: minimum 0, maximum 100

## Assumed, not yet approved

None.

## Out of scope

- latency
- memory
- side channels

## Trusted inputs

- caller-supplied subtotal and percent text (accepted by Chaminda Wijayasundara)

## Approval

- ready by **Chaminda Wijayasundara** (role author) on 2026-12-29, plan `plan_sha256` `b1c48131b22a`
- approved by **Chaminda Wijayasundara** (role author) on 2026-12-29, plan `plan_sha256` `b1c48131b22a`
- ready by **Chaminda Wijayasundara** (role author) on 2026-12-30, plan `plan_sha256` `9fc50fa0c5ae`
- approved by **Chaminda Wijayasundara** (role author) on 2026-12-30, plan `plan_sha256` `9fc50fa0c5ae`

Current state: **approved**
