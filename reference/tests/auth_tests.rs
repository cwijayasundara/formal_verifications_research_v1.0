use prooflab::auth::{AuthError, Role, Token, TokenState};

fn active_token(now: u64, ttl: u64) -> Token {
    let mut token = Token::issue(1, Role::User, now, ttl).expect("valid token");
    token.activate().expect("activate issued token");
    token
}

#[test]
fn issue_rejects_zero_ttl_and_overflow() {
    assert_eq!(
        Token::issue(1, Role::User, 0, 0),
        Err(AuthError::InvalidTtl)
    );
    assert_eq!(
        Token::issue(1, Role::User, u64::MAX, 1),
        Err(AuthError::Overflow)
    );
}

#[test]
fn activate_only_from_issued() {
    let mut token = Token::issue(1, Role::User, 0, 10).unwrap();
    assert_eq!(token.state, TokenState::Issued);
    assert!(token.activate().is_ok());
    assert_eq!(token.state, TokenState::Active);
    assert_eq!(token.activate(), Err(AuthError::NotIssued));

    let mut revoked = active_token(0, 10);
    revoked.revoke().unwrap();
    assert_eq!(revoked.activate(), Err(AuthError::Revoked));

    let mut expired = active_token(0, 10);
    expired.expire_if_due(10);
    assert_eq!(expired.activate(), Err(AuthError::Expired));
}

#[test]
fn active_unexpired_token_is_usable_and_usable_at_boundary_is_false() {
    let token = active_token(10, 5);
    assert_eq!(token.expires_at, 15);
    assert!(token.is_usable(10));
    assert!(token.is_usable(14));
    assert!(!token.is_usable(15));
    assert!(!token.is_usable(16));
}

#[test]
fn refresh_after_revoke_returns_revoked_and_never_resurrects() {
    let mut token = active_token(0, 10);
    token.revoke().unwrap();
    assert_eq!(token.refresh(1, 5), Err(AuthError::Revoked));
    assert_eq!(token.state, TokenState::Revoked);
    assert!(!token.is_usable(1));
    assert_eq!(token.activate(), Err(AuthError::Revoked));
}

#[test]
fn refresh_after_expiry_returns_expired_and_marks_expired() {
    let mut token = active_token(0, 10);
    assert_eq!(token.refresh(10, 5), Err(AuthError::Expired));
    assert_eq!(token.state, TokenState::Expired);
    assert_eq!(token.refresh(1, 5), Err(AuthError::Expired));
    assert!(!token.is_usable(1));
}

#[test]
fn refresh_from_issued_rejected() {
    let mut token = Token::issue(1, Role::User, 0, 10).unwrap();
    assert_eq!(token.refresh(1, 5), Err(AuthError::NotActive));
    assert_eq!(token.state, TokenState::Issued);
}

#[test]
fn revoke_is_terminal() {
    let mut token = active_token(0, 10);
    token.revoke().unwrap();
    assert_eq!(token.activate(), Err(AuthError::Revoked));
    assert_eq!(token.refresh(1, 5), Err(AuthError::Revoked));
    assert_eq!(token.revoke(), Err(AuthError::Revoked));
    assert!(!token.expire_if_due(100));
    assert_eq!(token.state, TokenState::Revoked);
}

#[test]
fn role_and_identity_immutable_across_refresh() {
    let mut token = Token::issue(7, Role::Admin, 0, 10).unwrap();
    token.activate().unwrap();
    token.refresh(1, 20).unwrap();
    assert_eq!(token.id, 7);
    assert_eq!(token.role, Role::Admin);
    assert_eq!(token.issued_at, 0);
    assert_eq!(token.expires_at, 21);
    assert_eq!(token.state, TokenState::Active);
}

#[test]
fn expire_if_due_transitions_once() {
    let mut token = Token::issue(1, Role::User, 0, 5).unwrap();
    assert!(!token.expire_if_due(4));
    assert!(token.expire_if_due(5));
    assert_eq!(token.state, TokenState::Expired);
    assert!(!token.expire_if_due(6));
    assert_eq!(token.state, TokenState::Expired);
}
