"""Auth token lifecycle state machine mirroring Rust `src/auth.rs` and the TLA+ model."""

from dataclasses import dataclass
from enum import Enum

U64_MAX = (1 << 64) - 1


class Role(Enum):
    USER = "user"
    ADMIN = "admin"


class TokenState(Enum):
    ISSUED = "issued"
    ACTIVE = "active"
    REVOKED = "revoked"
    EXPIRED = "expired"


class AuthErrorCode(Enum):
    INVALID_TTL = "invalid_ttl"
    NOT_ISSUED = "not_issued"
    NOT_ACTIVE = "not_active"
    REVOKED = "revoked"
    EXPIRED = "expired"
    OVERFLOW = "overflow"


class AuthError(Exception):
    def __init__(self, code: AuthErrorCode):
        super().__init__(code.value)
        self.code = code


@dataclass
class Token:
    id: int
    role: Role
    state: TokenState
    issued_at: int
    expires_at: int

    @classmethod
    def issue(cls, id: int, role: Role, now: int, ttl: int) -> "Token":
        if ttl == 0:
            raise AuthError(AuthErrorCode.INVALID_TTL)
        expires_at = now + ttl
        if expires_at > U64_MAX:
            raise AuthError(AuthErrorCode.OVERFLOW)
        return cls(id=id, role=role, state=TokenState.ISSUED, issued_at=now, expires_at=expires_at)

    def activate(self) -> None:
        if self.state == TokenState.ISSUED:
            self.state = TokenState.ACTIVE
            return
        if self.state == TokenState.ACTIVE:
            raise AuthError(AuthErrorCode.NOT_ISSUED)
        if self.state == TokenState.REVOKED:
            raise AuthError(AuthErrorCode.REVOKED)
        raise AuthError(AuthErrorCode.EXPIRED)

    def refresh(self, now: int, ttl: int) -> None:
        if ttl == 0:
            raise AuthError(AuthErrorCode.INVALID_TTL)
        if self.state == TokenState.REVOKED:
            raise AuthError(AuthErrorCode.REVOKED)
        if self.state == TokenState.EXPIRED:
            raise AuthError(AuthErrorCode.EXPIRED)
        if self.state == TokenState.ISSUED:
            raise AuthError(AuthErrorCode.NOT_ACTIVE)
        if now >= self.expires_at:
            self.state = TokenState.EXPIRED
            raise AuthError(AuthErrorCode.EXPIRED)
        expires_at = now + ttl
        if expires_at > U64_MAX:
            raise AuthError(AuthErrorCode.OVERFLOW)
        self.expires_at = expires_at

    def revoke(self) -> None:
        if self.state in (TokenState.ACTIVE, TokenState.ISSUED):
            self.state = TokenState.REVOKED
            return
        if self.state == TokenState.REVOKED:
            raise AuthError(AuthErrorCode.REVOKED)
        raise AuthError(AuthErrorCode.EXPIRED)

    def expire_if_due(self, now: int) -> bool:
        if self.state in (TokenState.ACTIVE, TokenState.ISSUED) and now >= self.expires_at:
            self.state = TokenState.EXPIRED
            return True
        return False

    def is_usable(self, now: int) -> bool:
        return self.state == TokenState.ACTIVE and now < self.expires_at
