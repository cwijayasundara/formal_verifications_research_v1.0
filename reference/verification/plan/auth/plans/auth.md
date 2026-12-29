Status: ready to prove

# Auth Specification

| Author(s) | Tags |
| --- | --- |
| Chaminda Wijayasundara | verification, plan, generated |

# Summary

- A token is issued with a positive lifetime and starts in `issued`. It becomes `active` only through `activate`. An active token is usable if and only if the current time is strictly before its expiry. `refresh` is accepted only for an active token before expiry; it extends the expiry without changing identity or role. `revoke` moves a live token to `revoked`; expiry moves a live token to `expired` once the clock reaches or passes expiry. Revoked and expired are terminal and never become usable or active again.
- Entrypoints: `R1`, `R2`, `R3`, `R4`, `R5`, `R6`

## Scope

State scope, preconditions, postconditions, observable effects and security boundaries here.

## Decisions

### DC-AUTH-1 — Is a zero TTL a valid issue request?

- Option a: Reject: InvalidTtl
- Option b: Accept: a non-expiring token
**Answer:** a — A token must have a positive lifetime. (settled by Chaminda Wijayasundara on 2026-12-29)

### DC-AUTH-2 — Is a token usable at the exact moment `now == expires_at`?

- Option a: Not usable: usable iff active and now &lt; expires_at
- Option b: Usable at expiry
**Answer:** a — Usable strictly before expiry; rejecting everyone must not satisfy the rule. (settled by Chaminda Wijayasundara on 2026-12-29)

### DC-AUTH-3 — Can refresh or activate resurrect a revoked or expired token?

- Option a: No: revoked and expired are terminal
- Option b: Yes: refresh revives a revoked token
**Answer:** a — Revocation is final; terminal states never revive. (settled by Chaminda Wijayasundara on 2026-12-29)

### DC-AUTH-4 — Can refresh change the role, id or issued_at of a token?

- Option a: No: only expires_at changes
- Option b: Refresh may change the role
**Answer:** a — Only expires_at changes on refresh; identity and role are immutable. (settled by Chaminda Wijayasundara on 2026-12-29)

# Entrypoints

## 1. Revoked and expired are terminal: refresh and activate never resurrect them, and refresh changes only expires_at.

- **Description:** Revoked and expired are terminal: refresh and activate never resurrect them, and refresh changes only expires_at.

<details><summary>Formal spec</summary>

```text
// proposed: Token::refresh in reference/src/auth.rs
```

</details>

### Invariants

<details><summary>Revoked and expired are terminal: refresh and activate never resurrect them, and refresh changes only expires_at.</summary>

**Disposition:** prove

<details><summary>Scenario: spot R1 1 (a)</summary>

@test @spot_R1_1

```gherkin
Given action=refresh, now=10, state=revoked
When Token::refresh runs
Then error=Revoked
```

</details>

<details><summary>Scenario: refuted R1 2 (b)</summary>

@test @refuted_R1_2

```gherkin
Given action=refresh, now=10, state=revoked
When Token::refresh runs
Then do not expect state=active
```

</details>

<details><summary>Scenario: spot R1 3 (a)</summary>

@test @spot_R1_3

```gherkin
Given action=refresh, expires_at=10, id=7, issued_at=0, now=5, role=admin, ttl=5
When Token::refresh runs
Then expires_at=10, id=7, issued_at=0, role=admin
```

</details>

<details><summary>Scenario: refuted R1 4 (b)</summary>

@test @refuted_R1_4

```gherkin
Given action=refresh, expires_at=10, id=7, issued_at=0, now=5, role=admin, ttl=5
When Token::refresh runs
Then do not expect expires_at=10, id=7, issued_at=0, role=user
```

</details>

</details>

## 2. A token is usable exactly when it is active and now &lt; expires_at; every other state or time is rejected.

- **Description:** A token is usable exactly when it is active and now &lt; expires_at; every other state or time is rejected.

<details><summary>Formal spec</summary>

```text
// proposed: Token::is_usable in reference/src/auth.rs
```

</details>

### Invariants

<details><summary>A token is usable exactly when it is active and now &lt; expires_at; every other state or time is rejected.</summary>

**Disposition:** test

<details><summary>Scenario: spot R2 1 (a)</summary>

@test @spot_R2_1

```gherkin
Given expires_at=10, now=10, state=active
When Token::is_usable runs
Then usable=False
```

</details>

<details><summary>Scenario: spot R2 2 (a)</summary>

@test @spot_R2_2

```gherkin
Given expires_at=10, now=9, state=active
When Token::is_usable runs
Then usable=True
```

</details>

<details><summary>Scenario: refuted R2 3 (b)</summary>

@test @refuted_R2_3

```gherkin
Given expires_at=10, now=10, state=active
When Token::is_usable runs
Then do not expect usable=True
```

</details>

</details>

## 3. issue rejects a zero TTL and a time-plus-TTL overflow; valid tokens start issued.

- **Description:** issue rejects a zero TTL and a time-plus-TTL overflow; valid tokens start issued.

<details><summary>Formal spec</summary>

```text
// proposed: Token::issue in reference/src/auth.rs
```

</details>

### Invariants

<details><summary>issue rejects a zero TTL and a time-plus-TTL overflow; valid tokens start issued.</summary>

**Disposition:** test

<details><summary>Scenario: spot R3 1 (a)</summary>

@test @spot_R3_1

```gherkin
Given now=0, ttl=0
When Token::issue runs
Then error=InvalidTtl
```

</details>

<details><summary>Scenario: refuted R3 2 (b)</summary>

@test @refuted_R3_2

```gherkin
Given now=0, ttl=0
When Token::issue runs
Then do not expect expires_at=None, state=issued
```

</details>

</details>

## 4. The implementation conforms to the TLA+ model over every action path the model checker explored.

- **Description:** The implementation conforms to the TLA+ model over every action path the model checker explored.

<details><summary>Formal spec</summary>

```text
// not written yet
```

</details>

### Invariants

<details><summary>The implementation conforms to the TLA+ model over every action path the model checker explored.</summary>

**Disposition:** test

</details>

## 5. The clock value `now` is supplied by the caller.

- **Description:** The clock value `now` is supplied by the caller.

<details><summary>Formal spec</summary>

```text
// not written yet
```

</details>

### Invariants

<details><summary>The clock value `now` is supplied by the caller.</summary>

**Disposition:** trust

</details>

## 6. Timing, side channels, persistence.

- **Description:** Timing, side channels, persistence.

<details><summary>Formal spec</summary>

```text
// not written yet
```

</details>

### Invariants

<details><summary>Timing, side channels, persistence.</summary>

**Disposition:** not_applicable

</details>

# Glossary

<details><summary>Glossary</summary>

Shared vocabulary for humans and agents.

- **DC-AUTH-1**:Is a zero TTL a valid issue request?
- **DC-AUTH-2**:Is a token usable at the exact moment `now == expires_at`?
- **DC-AUTH-3**:Can refresh or activate resurrect a revoked or expired token?
- **DC-AUTH-4**:Can refresh change the role, id or issued_at of a token?
- **Token::refresh**:Revoked and expired are terminal: refresh and activate never resurrect them, and refresh changes only expires_at.
- **Token::is_usable**:A token is usable exactly when it is active and now &lt; expires_at; every other state or time is rejected.
- **Token::issue**:issue rejects a zero TTL and a time-plus-TTL overflow; valid tokens start issued.

</details>

## Trusted Computing Base

- caller-supplied clock (now) (caller-owned input; tested, not proved)
- **R5**:The clock value `now` is supplied by the caller. (`// TRUSTED:` boundary with an empirical test)

## Flagged ambiguities

- None.
