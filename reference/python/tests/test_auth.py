import unittest

from prooflab.auth import AuthError, AuthErrorCode, Role, Token, TokenState, U64_MAX


def active_token(now=0, ttl=10):
    token = Token.issue(1, Role.USER, now, ttl)
    token.activate()
    return token


class AuthTests(unittest.TestCase):
    def test_issue_rejects_zero_ttl_and_overflow(self):
        with self.assertRaises(AuthError) as ctx:
            Token.issue(1, Role.USER, 0, 0)
        self.assertEqual(ctx.exception.code, AuthErrorCode.INVALID_TTL)
        with self.assertRaises(AuthError) as ctx:
            Token.issue(1, Role.USER, U64_MAX, 1)
        self.assertEqual(ctx.exception.code, AuthErrorCode.OVERFLOW)

    def test_activate_only_from_issued(self):
        token = Token.issue(1, Role.USER, 0, 10)
        self.assertEqual(token.state, TokenState.ISSUED)
        token.activate()
        self.assertEqual(token.state, TokenState.ACTIVE)
        with self.assertRaises(AuthError) as ctx:
            token.activate()
        self.assertEqual(ctx.exception.code, AuthErrorCode.NOT_ISSUED)

        revoked = active_token()
        revoked.revoke()
        with self.assertRaises(AuthError) as ctx:
            revoked.activate()
        self.assertEqual(ctx.exception.code, AuthErrorCode.REVOKED)

        expired = active_token()
        expired.expire_if_due(10)
        with self.assertRaises(AuthError) as ctx:
            expired.activate()
        self.assertEqual(ctx.exception.code, AuthErrorCode.EXPIRED)

    def test_usable_boundary(self):
        token = active_token(now=10, ttl=5)
        self.assertEqual(token.expires_at, 15)
        self.assertTrue(token.is_usable(10))
        self.assertTrue(token.is_usable(14))
        self.assertFalse(token.is_usable(15))
        self.assertFalse(token.is_usable(16))

    def test_revoked_is_terminal(self):
        token = active_token(now=0, ttl=10)
        token.revoke()
        with self.assertRaises(AuthError) as ctx:
            token.refresh(1, 5)
        self.assertEqual(ctx.exception.code, AuthErrorCode.REVOKED)
        self.assertEqual(token.state, TokenState.REVOKED)
        self.assertFalse(token.is_usable(1))
        with self.assertRaises(AuthError) as ctx:
            token.activate()
        self.assertEqual(ctx.exception.code, AuthErrorCode.REVOKED)

    def test_expired_is_terminal_and_refresh_marks_expired(self):
        token = active_token(now=0, ttl=10)
        with self.assertRaises(AuthError) as ctx:
            token.refresh(10, 5)
        self.assertEqual(ctx.exception.code, AuthErrorCode.EXPIRED)
        self.assertEqual(token.state, TokenState.EXPIRED)
        with self.assertRaises(AuthError) as ctx:
            token.refresh(11, 5)
        self.assertEqual(ctx.exception.code, AuthErrorCode.EXPIRED)
        self.assertEqual(token.state, TokenState.EXPIRED)

    def test_expiry_may_equal_the_largest_u64_but_not_pass_it(self):
        issued = Token.issue(1, Role.USER, U64_MAX - 1, 1)
        self.assertEqual(issued.expires_at, U64_MAX)

        token = active_token(now=U64_MAX - 3, ttl=2)
        with self.assertRaises(AuthError) as ctx:
            token.refresh(U64_MAX - 3, 4)
        self.assertEqual(ctx.exception.code, AuthErrorCode.OVERFLOW)
        self.assertEqual((token.state, token.expires_at), (TokenState.ACTIVE, U64_MAX - 1))
        token.refresh(U64_MAX - 3, 3)
        self.assertEqual(token.expires_at, U64_MAX)

    def test_refresh_needs_an_active_token(self):
        token = Token.issue(1, Role.USER, 0, 10)
        with self.assertRaises(AuthError) as ctx:
            token.refresh(1, 5)
        self.assertEqual(ctx.exception.code, AuthErrorCode.NOT_ACTIVE)
        self.assertEqual((token.state, token.expires_at), (TokenState.ISSUED, 10))

    def test_revoking_a_finished_token_says_how_it_finished(self):
        revoked = active_token()
        revoked.revoke()
        with self.assertRaises(AuthError) as ctx:
            revoked.revoke()
        self.assertEqual(ctx.exception.code, AuthErrorCode.REVOKED)

        expired = active_token(now=0, ttl=10)
        self.assertTrue(expired.expire_if_due(10))
        with self.assertRaises(AuthError) as ctx:
            expired.revoke()
        self.assertEqual(ctx.exception.code, AuthErrorCode.EXPIRED)

    def test_expire_only_when_due_and_not_finished(self):
        token = active_token(now=0, ttl=10)
        self.assertFalse(token.expire_if_due(9))
        self.assertEqual(token.state, TokenState.ACTIVE)

        revoked = active_token(now=0, ttl=10)
        revoked.revoke()
        self.assertFalse(revoked.expire_if_due(10))
        self.assertEqual(revoked.state, TokenState.REVOKED)

    def test_role_and_id_are_immutable(self):
        token = active_token(now=0, ttl=10)
        token.refresh(1, 5)
        token.revoke()
        self.assertEqual(token.id, 1)
        self.assertEqual(token.role, Role.USER)
