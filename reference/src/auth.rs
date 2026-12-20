//! Auth token lifecycle state machine (TLA+ trace-replay target).

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Role {
    User,
    Admin,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TokenState {
    Issued,
    Active,
    Revoked,
    Expired,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AuthError {
    InvalidTtl,
    NotIssued,
    NotActive,
    Revoked,
    Expired,
    Overflow,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Token {
    pub id: u8,
    pub role: Role,
    pub state: TokenState,
    pub issued_at: u64,
    pub expires_at: u64,
}

impl Token {
    pub fn issue(id: u8, role: Role, now: u64, ttl: u64) -> Result<Token, AuthError> {
        if ttl == 0 {
            return Err(AuthError::InvalidTtl);
        }
        let expires_at = now.checked_add(ttl).ok_or(AuthError::Overflow)?;
        Ok(Token {
            id,
            role,
            state: TokenState::Issued,
            issued_at: now,
            expires_at,
        })
    }

    pub fn activate(&mut self) -> Result<(), AuthError> {
        match self.state {
            TokenState::Issued => {
                self.state = TokenState::Active;
                Ok(())
            }
            TokenState::Active => Err(AuthError::NotIssued),
            TokenState::Revoked => Err(AuthError::Revoked),
            TokenState::Expired => Err(AuthError::Expired),
        }
    }

    pub fn refresh(&mut self, now: u64, ttl: u64) -> Result<(), AuthError> {
        if ttl == 0 {
            return Err(AuthError::InvalidTtl);
        }
        match self.state {
            TokenState::Revoked => Err(AuthError::Revoked),
            TokenState::Expired => Err(AuthError::Expired),
            TokenState::Issued => Err(AuthError::NotActive),
            TokenState::Active => {
                if now >= self.expires_at {
                    self.state = TokenState::Expired;
                    return Err(AuthError::Expired);
                }
                let expires_at = now.checked_add(ttl).ok_or(AuthError::Overflow)?;
                self.expires_at = expires_at;
                Ok(())
            }
        }
    }

    pub fn revoke(&mut self) -> Result<(), AuthError> {
        match self.state {
            TokenState::Active | TokenState::Issued => {
                self.state = TokenState::Revoked;
                Ok(())
            }
            TokenState::Revoked => Err(AuthError::Revoked),
            TokenState::Expired => Err(AuthError::Expired),
        }
    }

    pub fn expire_if_due(&mut self, now: u64) -> bool {
        match self.state {
            TokenState::Active | TokenState::Issued if now >= self.expires_at => {
                self.state = TokenState::Expired;
                true
            }
            _ => false,
        }
    }

    pub fn is_usable(&self, now: u64) -> bool {
        self.state == TokenState::Active && now < self.expires_at
    }
}
