import test from "node:test";
import assert from "node:assert/strict";
import { AuthError, Token, U64_MAX, type AuthErrorCode, type Role } from "../src/auth.ts";

function activeToken(now = 0n, ttl = 10n): Token {
  const token = Token.issue(1, "user", now, ttl);
  token.activate();
  return token;
}

function expectCode(fn: () => void, code: AuthErrorCode): void {
  assert.throws(fn, (err: unknown) => err instanceof AuthError && err.code === code);
}

test("issue rejects zero ttl and overflow", () => {
  expectCode(() => Token.issue(1, "user", 0n, 0n), "invalid_ttl");
  expectCode(() => Token.issue(1, "user", U64_MAX, 1n), "overflow");
});

test("activate only from issued", () => {
  const token = Token.issue(1, "user", 0n, 10n);
  assert.equal(token.state, "issued");
  token.activate();
  assert.equal(token.state, "active");
  expectCode(() => token.activate(), "not_issued");

  const revoked = activeToken();
  revoked.revoke();
  expectCode(() => revoked.activate(), "revoked");

  const expired = activeToken();
  expired.expireIfDue(10n);
  expectCode(() => expired.activate(), "expired");
});

test("usable boundary", () => {
  const token = activeToken(10n, 5n);
  assert.equal(token.expiresAt, 15n);
  assert.equal(token.isUsable(10n), true);
  assert.equal(token.isUsable(14n), true);
  assert.equal(token.isUsable(15n), false);
  assert.equal(token.isUsable(16n), false);
});

test("revoked is terminal", () => {
  const token = activeToken(0n, 10n);
  token.revoke();
  expectCode(() => token.refresh(1n, 5n), "revoked");
  assert.equal(token.state, "revoked");
  assert.equal(token.isUsable(1n), false);
  expectCode(() => token.activate(), "revoked");
});

test("expired is terminal and refresh marks expired", () => {
  const token = activeToken(0n, 10n);
  expectCode(() => token.refresh(10n, 5n), "expired");
  assert.equal(token.state, "expired");
  expectCode(() => token.refresh(11n, 5n), "expired");
  assert.equal(token.state, "expired");
});

test("expiry may equal the largest u64 but not pass it", () => {
  assert.equal(Token.issue(1, "user", U64_MAX - 1n, 1n).expiresAt, U64_MAX);

  const token = activeToken(U64_MAX - 3n, 2n);
  expectCode(() => token.refresh(U64_MAX - 3n, 4n), "overflow");
  assert.equal(token.state, "active");
  assert.equal(token.expiresAt, U64_MAX - 1n);
  token.refresh(U64_MAX - 3n, 3n);
  assert.equal(token.expiresAt, U64_MAX);
});

test("refresh needs an active token", () => {
  const token = Token.issue(1, "user", 0n, 10n);
  expectCode(() => token.refresh(1n, 5n), "not_active");
  assert.equal(token.state, "issued");
  assert.equal(token.expiresAt, 10n);
});

test("revoking a finished token says how it finished", () => {
  const revoked = activeToken();
  revoked.revoke();
  expectCode(() => revoked.revoke(), "revoked");

  const expired = activeToken(0n, 10n);
  assert.equal(expired.expireIfDue(10n), true);
  expectCode(() => expired.revoke(), "expired");
});

test("expire only when due and not finished", () => {
  const token = activeToken(0n, 10n);
  assert.equal(token.expireIfDue(9n), false);
  assert.equal(token.state, "active");

  const revoked = activeToken(0n, 10n);
  revoked.revoke();
  assert.equal(revoked.expireIfDue(10n), false);
  assert.equal(revoked.state, "revoked");
});

test("role and id are immutable", () => {
  const token = activeToken();
  token.refresh(1n, 5n);
  token.revoke();
  const role: Role = token.role;
  assert.equal(token.id, 1);
  assert.equal(role, "user");
});
