use prooflab::auth::{Role, Token, TokenState};

include!("../verification/tla/traces.rs");

fn state_str(state: TokenState) -> &'static str {
    match state {
        TokenState::Issued => "issued",
        TokenState::Active => "active",
        TokenState::Revoked => "revoked",
        TokenState::Expired => "expired",
    }
}

fn role_str(role: Role) -> &'static str {
    match role {
        Role::User => "user",
        Role::Admin => "admin",
    }
}

#[test]
fn replays_every_tla_trace_without_divergence() {
    assert!(!TRACES.is_empty(), "expected TLA+-generated traces");

    let mut steps = 0usize;
    for trace in TRACES {
        let init = &trace.states[0];
        assert_eq!(init.state, "issued");
        let ttl = (init.expiry - init.now) as u64;
        let mut token = Token::issue(1, Role::User, init.now as u64, ttl)
            .expect("model start state must be a valid issued token");
        let mut terminal_seen = false;

        assert_eq!(state_str(token.state), init.state);
        assert_eq!(token.expires_at as u32, init.expiry);
        assert_eq!(role_str(token.role), init.role);
        assert_eq!(terminal_seen, init.terminal_seen);

        for (step, action) in trace.actions.iter().enumerate() {
            let next = &trace.states[step + 1];
            match *action {
                "Activate" => {
                    token
                        .activate()
                        .expect("Activate guard must hold in replay");
                }
                "Refresh" => {
                    let new_ttl = next.expiry as u64 - next.now as u64;
                    assert!(new_ttl > 0);
                    token
                        .refresh(next.now as u64, new_ttl)
                        .expect("Refresh guard must hold in replay");
                }
                "Revoke" => {
                    token.revoke().expect("Revoke guard must hold in replay");
                }
                "Expire" => {
                    assert!(
                        token.expire_if_due(next.now as u64),
                        "Expire guard must transition the token"
                    );
                }
                "Tick" => {}
                other => panic!("unknown TLA+ action in trace: {other}"),
            }

            if matches!(token.state, TokenState::Revoked | TokenState::Expired) {
                terminal_seen = true;
            }

            assert_eq!(state_str(token.state), next.state, "action {action}");
            assert_eq!(token.expires_at as u32, next.expiry, "action {action}");
            assert_eq!(role_str(token.role), next.role, "action {action}");
            assert_eq!(terminal_seen, next.terminal_seen, "action {action}");
        }
        steps += trace.actions.len();
    }

    println!(
        "trace replay: {} traces, {} steps, 0 divergences",
        TRACES.len(),
        steps
    );
}
