export const U64_MAX = (1n << 64n) - 1n;

export type Role = "user" | "admin";
export type TokenState = "issued" | "active" | "revoked" | "expired";
export type AuthErrorCode =
  | "invalid_ttl"
  | "not_issued"
  | "not_active"
  | "revoked"
  | "expired"
  | "overflow";

export class AuthError extends Error {
  readonly code: AuthErrorCode;

  constructor(code: AuthErrorCode) {
    super(code);
    this.code = code;
  }
}

export class Token {
  id: number;
  role: Role;
  state: TokenState;
  issuedAt: bigint;
  expiresAt: bigint;

  constructor(id: number, role: Role, state: TokenState, issuedAt: bigint, expiresAt: bigint) {
    this.id = id;
    this.role = role;
    this.state = state;
    this.issuedAt = issuedAt;
    this.expiresAt = expiresAt;
  }

  static issue(id: number, role: Role, now: bigint, ttl: bigint): Token {
    if (ttl === 0n) {
      throw new AuthError("invalid_ttl");
    }
    const expiresAt = now + ttl;
    if (expiresAt > U64_MAX) {
      throw new AuthError("overflow");
    }
    return new Token(id, role, "issued", now, expiresAt);
  }

  activate(): void {
    if (this.state === "issued") {
      this.state = "active";
      return;
    }
    if (this.state === "active") {
      throw new AuthError("not_issued");
    }
    if (this.state === "revoked") {
      throw new AuthError("revoked");
    }
    throw new AuthError("expired");
  }

  refresh(now: bigint, ttl: bigint): void {
    if (ttl === 0n) {
      throw new AuthError("invalid_ttl");
    }
    if (this.state === "revoked") {
      throw new AuthError("revoked");
    }
    if (this.state === "expired") {
      throw new AuthError("expired");
    }
    if (this.state === "issued") {
      throw new AuthError("not_active");
    }
    if (now >= this.expiresAt) {
      this.state = "expired";
      throw new AuthError("expired");
    }
    const expiresAt = now + ttl;
    if (expiresAt > U64_MAX) {
      throw new AuthError("overflow");
    }
    this.expiresAt = expiresAt;
  }

  revoke(): void {
    if (this.state === "active" || this.state === "issued") {
      this.state = "revoked";
      return;
    }
    if (this.state === "revoked") {
      throw new AuthError("revoked");
    }
    throw new AuthError("expired");
  }

  expireIfDue(now: bigint): boolean {
    if ((this.state === "active" || this.state === "issued") && now >= this.expiresAt) {
      this.state = "expired";
      return true;
    }
    return false;
  }

  isUsable(now: bigint): boolean {
    return this.state === "active" && now < this.expiresAt;
  }
}
