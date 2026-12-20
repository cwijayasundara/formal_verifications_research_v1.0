# Auth Token Intent Artifact

## Plain-Language Intent

A token is issued with a positive lifetime and starts in `issued`. It becomes `active` only through `activate`. An active token is usable if and only if the current time is strictly before its expiry. `refresh` is accepted only for an active token before expiry; it extends (or changes) the expiry without changing identity or role. `revoke` moves a live token to `revoked`; expiry moves a live token to `expired` once the clock reaches or passes expiry. Revoked and expired are terminal and must never become usable or active again.

## Decision Cards

- **DC-AUTH-1 — Issuance domain.** Zero TTL is invalid; a time-plus-TTL overflow is rejected. **Decision:** issue returns `InvalidTtl` / `Overflow`; valid tokens start `issued`.
- **DC-AUTH-2 — Biconditional usability.** "Wrong tokens are rejected" is one-sided: rejecting everyone would satisfy it. **Decision:** an active token is usable **iff** `now < expires_at`; every issued/revoked/expired token is rejected.
- **DC-AUTH-3 — Terminal states.** Can refresh or activate resurrect a revoked or expired token? **Decision:** no; revoked/expired are absorbing, and reaching them is permanent.
- **DC-AUTH-4 — Identity immutability.** Can refresh change role, id, or issued_at? **Decision:** no; only `expires_at` changes on refresh.

## Spec Landscape

| Requirement | Disposition | Evidence |
| --- | --- | --- |
| State transitions and terminal-state safety | **Model check** | `verification/tla/AuthToken.tla` + TLC invariants |
| Model-to-code conformance over action traces | **Test (trace replay)** | `scripts/tla-traces.py` → `tests/trace_replay.rs` |
| Usability boundary `now < expires_at` | **Test** | `tests/auth_tests.rs` |
| Clock value and caller-supplied `now` | **Trusted input** | Passed explicitly into the state machine; callers own the clock |
| Timing, side channels, persistence | **Not applicable** | Outside this state-machine spec |
