Status: ready to prove

# Pricing Specification

| Author(s) | Tags |
| --- | --- |
| Chaminda Wijayasundara | verification, plan, generated |

# Summary

- Customers receive a percentage coupon on a subtotal in cents. The discounted total is rounded down to whole cents. Shipping costs $5.00 unless the discounted total is at least $50.00, in which case shipping is free. The order total is the discounted subtotal plus the shipping fee. Inputs outside the supported domain (subtotal above MAX_SUBTOTAL_CENTS or percent above 100) are rejected at the trusted boundary.
- Entrypoints: `R1`, `R2`, `R3`, `R4`, `R5`, `R6`, `R7`

## Scope

State scope, preconditions, postconditions, observable effects and security boundaries here.

## Decisions

### DC-PRICING-1 — Is exactly $50.00 (5000 cents) free shipping, evaluated after the coupon?

- Option a: Inclusive: free at total &gt;= 5000
- Option b: Exclusive: free only above 5000
**Answer:** a — Exactly $50.00 after the coupon ships free; the boundary is inclusive. (settled by Chaminda Wijayasundara on 2026-12-29)

### DC-PRICING-2 — When a percentage coupon does not divide evenly, what is rounded and which way?

- Option a: Round the discount down
- Option b: Floor the discounted total
**Answer:** b — Keep the shipped, proved behaviour; the intent wording is corrected to match it. (settled by Chaminda Wijayasundara on 2026-12-29)

### DC-PRICING-3 — Is the legacy behaviour (cutoff checked before the coupon) a bug or an intended change?

- Option a: Intended change: the cutoff applies to the discounted total
- Option b: Keep parity with the legacy order
**Answer:** a — The cutoff applies to the discounted total; this is the one allowlisted migration change. (settled by Chaminda Wijayasundara on 2026-12-29)

### DC-PRICING-4 — What happens above the supported maximum subtotal or above 100 percent?

- Option a: Reject at the trusted boundary
- Option b: Accept any subtotal
**Answer:** a — The verified core assumes valid input; the trusted boundary rejects the rest. (settled by Chaminda Wijayasundara on 2026-12-29)

# Entrypoints

## 1. apply_coupon leaves floor(subtotal x (100 - percent) / 100) cents payable for every subtotal &lt;= MAX_SUBTOTAL_CENTS and percent &lt;= 100.

- **Description:** apply_coupon leaves floor(subtotal x (100 - percent) / 100) cents payable for every subtotal &lt;= MAX_SUBTOTAL_CENTS and percent &lt;= 100.

- **Input limits:** subtotal_cents: minimum 0, maximum 100000000000; percent: minimum 0, maximum 100

<details><summary>Formal spec</summary>

```text
// proposed: apply_coupon in reference/src/pricing.rs
```

</details>

### Invariants

<details><summary>apply_coupon leaves floor(subtotal x (100 - percent) / 100) cents payable for every subtotal &lt;= MAX_SUBTOTAL_CENTS and percent &lt;= 100.</summary>

**Disposition:** prove

<details><summary>Scenario: refuted R1 1 (a)</summary>

@test @refuted_R1_1

```gherkin
Given percent=10, subtotal_cents=101
When apply_coupon runs
Then do not expect discount_cents=10, payable_cents=91
```

</details>

<details><summary>Scenario: spot R1 2 (b)</summary>

@test @spot_R1_2

```gherkin
Given percent=10, subtotal_cents=101
When apply_coupon runs
Then discount_cents=11, payable_cents=90
```

</details>

</details>

## 2. shipping_fee(total) == 0 exactly when total &gt;= 5000, and 500 otherwise.

- **Description:** shipping_fee(total) == 0 exactly when total &gt;= 5000, and 500 otherwise.

- **Input limits:** total_after_discount_cents: minimum 0, no maximum, threshold 5000

<details><summary>Formal spec</summary>

```text
// proposed: shipping_fee in reference/src/pricing.rs
```

</details>

### Invariants

<details><summary>shipping_fee(total) == 0 exactly when total &gt;= 5000, and 500 otherwise.</summary>

**Disposition:** prove

<details><summary>Scenario: spot R2 1 (a)</summary>

@test @spot_R2_1

```gherkin
Given percent=0, subtotal_cents=5000
When shipping_fee runs
Then shipping_cents=0, total_cents=5000
```

</details>

<details><summary>Scenario: refuted R2 2 (b)</summary>

@test @refuted_R2_2

```gherkin
Given percent=0, subtotal_cents=5000
When shipping_fee runs
Then do not expect shipping_cents=500, total_cents=5500
```

</details>

</details>

## 3. order_total applies the coupon first and then the shipping cutoff to the discounted total.

- **Description:** order_total applies the coupon first and then the shipping cutoff to the discounted total.

- **Input limits:** subtotal_cents: minimum 0, maximum 100000000000, threshold 5000; percent: minimum 0, maximum 100

<details><summary>Formal spec</summary>

```text
// proposed: order_total in reference/src/pricing.rs
```

</details>

### Invariants

<details><summary>order_total applies the coupon first and then the shipping cutoff to the discounted total.</summary>

**Disposition:** prove

<details><summary>Scenario: spot R3 1 (a)</summary>

@test @spot_R3_1

```gherkin
Given percent=0, subtotal_cents=5000
When order_total runs
Then shipping_cents=0, total_cents=5000
```

</details>

<details><summary>Scenario: refuted R3 2 (b)</summary>

@test @refuted_R3_2

```gherkin
Given percent=0, subtotal_cents=5000
When order_total runs
Then do not expect shipping_cents=500, total_cents=5500
```

</details>

<details><summary>Scenario: refuted R3 3 (a)</summary>

@test @refuted_R3_3

```gherkin
Given percent=10, subtotal_cents=101
When order_total runs
Then do not expect discount_cents=10, payable_cents=91
```

</details>

<details><summary>Scenario: spot R3 4 (b)</summary>

@test @spot_R3_4

```gherkin
Given percent=10, subtotal_cents=101
When order_total runs
Then discount_cents=11, payable_cents=90
```

</details>

</details>

## 4. Subtotals above MAX_SUBTOTAL_CENTS or percents above 100 are rejected at the trusted boundary before the verified core runs.

- **Description:** Subtotals above MAX_SUBTOTAL_CENTS or percents above 100 are rejected at the trusted boundary before the verified core runs.

<details><summary>Formal spec</summary>

```text
// not written yet
```

</details>

### Invariants

<details><summary>Subtotals above MAX_SUBTOTAL_CENTS or percents above 100 are rejected at the trusted boundary before the verified core runs.</summary>

**Disposition:** trust

<details><summary>Scenario: spot R4 1 (a)</summary>

@test @spot_R4_1

```gherkin
Given percent=10, subtotal_cents=100
When R4 runs
Then payable_cents=90
```

</details>

<details><summary>Scenario: spot R4 2 (a)</summary>

@test @spot_R4_2

```gherkin
Given percent=10, subtotal_cents=100000000001
When R4 runs
Then rejected=subtotal exceeds supported maximum
```

</details>

<details><summary>Scenario: refuted R4 3 (b)</summary>

@test @refuted_R4_3

```gherkin
Given percent=10, subtotal_cents=100000000001
When R4 runs
Then do not expect payable_cents=90000000000
```

</details>

</details>

## 5. External rule text and coupon-percent text are parsed by trusted wrappers with empirical tests.

- **Description:** External rule text and coupon-percent text are parsed by trusted wrappers with empirical tests.

<details><summary>Formal spec</summary>

```text
// not written yet
```

</details>

### Invariants

<details><summary>External rule text and coupon-percent text are parsed by trusted wrappers with empirical tests.</summary>

**Disposition:** trust

</details>

## 6. The new order total matches the legacy oracle except for the one intended change: the cutoff is checked after the coupon.

- **Description:** The new order total matches the legacy oracle except for the one intended change: the cutoff is checked after the coupon.

<details><summary>Formal spec</summary>

```text
// not written yet
```

</details>

### Invariants

<details><summary>The new order total matches the legacy oracle except for the one intended change: the cutoff is checked after the coupon.</summary>

**Disposition:** test

<details><summary>Scenario: spot R6 1 (a)</summary>

@test @spot_R6_1

```gherkin
Given percent=10, subtotal_cents=5000
When R6 runs
Then legacy_total_cents=4500, new_total_cents=5000
```

</details>

<details><summary>Scenario: refuted R6 2 (b)</summary>

@test @refuted_R6_2

```gherkin
Given percent=10, subtotal_cents=5000
When R6 runs
Then do not expect legacy_total_cents=4500, new_total_cents=4500
```

</details>

</details>

## 7. Latency, memory and side channels.

- **Description:** Latency, memory and side channels.

<details><summary>Formal spec</summary>

```text
// not written yet
```

</details>

### Invariants

<details><summary>Latency, memory and side channels.</summary>

**Disposition:** not_applicable

</details>

# Glossary

<details><summary>Glossary</summary>

Shared vocabulary for humans and agents.

- **DC-PRICING-1**:Is exactly $50.00 (5000 cents) free shipping, evaluated after the coupon?
- **DC-PRICING-2**:When a percentage coupon does not divide evenly, what is rounded and which way?
- **DC-PRICING-3**:Is the legacy behaviour (cutoff checked before the coupon) a bug or an intended change?
- **DC-PRICING-4**:What happens above the supported maximum subtotal or above 100 percent?
- **apply_coupon**:apply_coupon leaves floor(subtotal x (100 - percent) / 100) cents payable for every subtotal &lt;= MAX_SUBTOTAL_CENTS and percent &lt;= 100.
- **shipping_fee**:shipping_fee(total) == 0 exactly when total &gt;= 5000, and 500 otherwise.
- **order_total**:order_total applies the coupon first and then the shipping cutoff to the discounted total.

</details>

## Trusted Computing Base

- caller-supplied subtotal and percent text (caller-owned input; tested, not proved)
- **R4**:Subtotals above MAX_SUBTOTAL_CENTS or percents above 100 are rejected at the trusted boundary before the verified core runs. (`// TRUSTED:` boundary with an empirical test)
- **R5**:External rule text and coupon-percent text are parsed by trusted wrappers with empirical tests. (`// TRUSTED:` boundary with an empirical test)

## Flagged ambiguities

- None.
