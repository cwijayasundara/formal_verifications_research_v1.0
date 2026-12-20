---- MODULE AuthToken ----
EXTENDS Naturals, FiniteSets

VARIABLES state, expiry, now, role, terminal_seen
vars == <<state, expiry, now, role, terminal_seen>>

Init ==
    /\ state = "issued"
    /\ expiry = 2
    /\ now = 0
    /\ role = "user"
    /\ terminal_seen = FALSE

Activate ==
    /\ state = "issued"
    /\ state' = "active"
    /\ UNCHANGED <<expiry, now, role, terminal_seen>>

Refresh ==
    /\ state = "active"
    /\ now < expiry
    /\ \E ttl \in 1..2 :
        /\ now + ttl <= 4
        /\ expiry' = now + ttl
    /\ UNCHANGED <<state, now, role, terminal_seen>>

Revoke ==
    /\ state \in {"issued", "active"}
    /\ state' = "revoked"
    /\ terminal_seen' = TRUE
    /\ UNCHANGED <<expiry, now, role>>

Expire ==
    /\ state \in {"issued", "active"}
    /\ now >= expiry
    /\ state' = "expired"
    /\ terminal_seen' = TRUE
    /\ UNCHANGED <<expiry, now, role>>

Tick ==
    /\ now < 4
    /\ now' = now + 1
    /\ UNCHANGED <<state, expiry, role, terminal_seen>>

Next == Activate \/ Refresh \/ Revoke \/ Expire \/ Tick

Spec == Init /\ [][Next]_vars

TypeOK ==
    /\ state \in {"issued", "active", "revoked", "expired"}
    /\ expiry \in 0..4
    /\ now \in 0..4
    /\ role \in {"user", "admin"}
    /\ terminal_seen \in BOOLEAN

Usable == state = "active" /\ now < expiry

TerminalNeverUsable ==
    (state = "revoked" \/ state = "expired") => ~Usable

IssuedNeverUsable == state = "issued" => ~Usable

NoResurrection == terminal_seen => state \in {"revoked", "expired"}

RoleNeverChanges == role = "user"

====
