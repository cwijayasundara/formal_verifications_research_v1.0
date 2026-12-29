# auth Intent Artifact

Generated from `PLAN.json` by `plan.py`. Do not edit by hand; edit the plan and run `plan.py render`.

## Intent

A token is issued with a positive lifetime and starts in `issued`. It becomes `active` only through `activate`. An active token is usable if and only if the current time is strictly before its expiry. `refresh` is accepted only for an active token before expiry; it extends the expiry without changing identity or role. `revoke` moves a live token to `revoked`; expiry moves a live token to `expired` once the clock reaches or passes expiry. Revoked and expired are terminal and never become usable or active again.

## Decision cards

### DC-AUTH-1 — Is a zero TTL a valid issue request?

- **Status:** settled
- **Why it matters:** With zero TTL rejected nothing can be issued that is already expired.
- **Option a: Reject: InvalidTtl** — A token must have a positive lifetime

  | Input | Output | Outcome |
  | --- | --- | --- |
  | now=0, ttl=0 | error=InvalidTtl | accepts |

- **Option b: Accept: a non-expiring token** — Needs an expires_at that never passes

  | Input | Output | Outcome |
  | --- | --- | --- |
  | now=0, ttl=0 | expires_at=None, state=issued | accepts |

- **Decision:** Reject: InvalidTtl, settled by **Chaminda Wijayasundara** (role author) on 2026-12-29.
- **Why:** A token must have a positive lifetime.

History: opened by intent-elicitor on 2026-12-29; settled by Chaminda Wijayasundara on 2026-12-29

### DC-AUTH-2 — Is a token usable at the exact moment `now == expires_at`?

- **Status:** settled
- **Why it matters:** The boundary decides whether the last instant of validity works.
- **Option a: Not usable: usable iff active and now &lt; expires_at** — Strictly before expiry only

  | Input | Output | Outcome |
  | --- | --- | --- |
  | expires_at=10, now=10, state=active | usable=False | accepts |
  | expires_at=10, now=9, state=active | usable=True | accepts |

- **Option b: Usable at expiry** — Inclusive at the boundary

  | Input | Output | Outcome |
  | --- | --- | --- |
  | expires_at=10, now=10, state=active | usable=True | accepts |

- **Decision:** Not usable: usable iff active and now &lt; expires_at, settled by **Chaminda Wijayasundara** (role author) on 2026-12-29.
- **Why:** Usable strictly before expiry; rejecting everyone must not satisfy the rule.

History: opened by intent-elicitor on 2026-12-29; settled by Chaminda Wijayasundara on 2026-12-29

### DC-AUTH-3 — Can refresh or activate resurrect a revoked or expired token?

- **Status:** settled
- **Why it matters:** If yes, revocation is not final.
- **Option a: No: revoked and expired are terminal** — Reaching a terminal state is permanent

  | Input | Output | Outcome |
  | --- | --- | --- |
  | action=refresh, now=10, state=revoked | error=Revoked | accepts |

- **Option b: Yes: refresh revives a revoked token** — Convenient for sessions, unsafe for revocation

  | Input | Output | Outcome |
  | --- | --- | --- |
  | action=refresh, now=10, state=revoked | state=active | accepts |

- **Decision:** No: revoked and expired are terminal, settled by **Chaminda Wijayasundara** (role author) on 2026-12-29.
- **Why:** Revocation is final; terminal states never revive.

History: opened by intent-elicitor on 2026-12-29; settled by Chaminda Wijayasundara on 2026-12-29

### DC-AUTH-4 — Can refresh change the role, id or issued_at of a token?

- **Status:** settled
- **Why it matters:** A role change on refresh would be a privilege escalation.
- **Option a: No: only expires_at changes** — Identity and role are immutable

  | Input | Output | Outcome |
  | --- | --- | --- |
  | action=refresh, expires_at=10, id=7, issued_at=0, now=5, role=admin, ttl=5 | expires_at=10, id=7, issued_at=0, role=admin | accepts |

- **Option b: Refresh may change the role** — Lets a refresh escalate privileges

  | Input | Output | Outcome |
  | --- | --- | --- |
  | action=refresh, expires_at=10, id=7, issued_at=0, now=5, role=admin, ttl=5 | expires_at=10, id=7, issued_at=0, role=user | accepts |

- **Decision:** No: only expires_at changes, settled by **Chaminda Wijayasundara** (role author) on 2026-12-29.
- **Why:** Only expires_at changes on refresh; identity and role are immutable.

History: opened by intent-elicitor on 2026-12-29; settled by Chaminda Wijayasundara on 2026-12-29

## Spec landscape

| Requirement | Disposition | Critical | Entrypoint | Decisions | Evidence |
| --- | --- | --- | --- | --- | --- |
| R1 | **Prove** | yes | Token::refresh | DC-AUTH-3, DC-AUTH-4 | TLA+/TLC invariants TerminalNeverUsable, NoResurrection, RoleNeverChanges; trace replay |
| R2 | **Test** | yes | Token::is_usable | DC-AUTH-2 | tests/auth_tests.rs |
| R3 | **Test** | yes | Token::issue | DC-AUTH-1 | tests/auth_tests.rs |
| R4 | **Test** | yes | — | — | tests/trace_replay.rs: 95 traces, 0 divergences (reference/RESULTS.md) |
| R5 | **Trust** | no | — | — | Explicit parameter; callers own the clock |
| R6 | **Not_applicable** | no | — | — | Outside this state-machine spec |

## Assumed, not yet approved

None.

## Out of scope

- timing
- side channels
- persistence

## Trusted inputs

- caller-supplied clock (now) (not signed off)

## Approval

- ready by **Chaminda Wijayasundara** (role author) on 2026-12-29, plan `plan_sha256` `ce7a47b59ae2`
- approved by **Chaminda Wijayasundara** (role author) on 2026-12-29, plan `plan_sha256` `ce7a47b59ae2`

Current state: **approved**
