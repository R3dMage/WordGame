import hashlib
import unittest
from unittest.mock import Mock

from application.anonymous_player_identity_provider import AnonymousPlayerIdentityProvider
from application.creation_dependencies import Clock, IdentifierGenerator
from application.game_storage import StorageError
from application.identity_models import (
    IdentityRejection, NewSessionCookie, Player, PlayerIdentity, PlayerSession,
)
from application.identity_storage import IdentityStorage


class AnonymousPlayerIdentityProviderTests(unittest.TestCase):
    def setUp(self):
        self.storage = Mock(spec_set=IdentityStorage)
        self.storage.find_session.return_value = None
        self.clock = Mock(spec_set=Clock)
        self.clock.now.return_value = 100
        self.identifiers = Mock(spec_set=IdentifierGenerator)
        self.identifiers.new_player_id.return_value = "new-player"
        self.identifiers.new_session_token.return_value = "new-token"
        self.provider = AnonymousPlayerIdentityProvider(self.storage, self.clock, self.identifiers)

    def test_new_player_receives_a_ninety_day_cookie(self):
        identity = self.provider.resolve_or_create(None)

        self.assertEqual(identity.player_id, "new-player")
        self.assertEqual(identity.new_cookie, NewSessionCookie("new-token", 90 * 24 * 60 * 60))

    def test_session_stores_the_token_hash_and_cookie_expiry(self):
        provider = AnonymousPlayerIdentityProvider(
            self.storage, self.clock, self.identifiers, session_lifetime_seconds=3600
        )
        token_hash = hashlib.sha256(b"new-token").hexdigest()

        identity = provider.resolve_or_create(None)

        self.storage.save_player_and_session.assert_called_once_with(
            Player("new-player"), PlayerSession("new-player", token_hash, expires_at=100 + 3600)
        )
        self.assertEqual(identity.new_cookie.max_age_seconds, 3600)
        self.clock.now.assert_called_once_with()

    def test_read_accepts_a_token_at_the_length_limit(self):
        token = "x" * 128
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        self.storage.find_session.return_value = PlayerSession("known", token_hash, expires_at=101)

        identity = self.provider.resolve(token)

        self.assertEqual(identity, PlayerIdentity("known"))
        self.storage.find_session.assert_called_once_with(token_hash)
        self.storage.save_player_and_session.assert_not_called()

    def test_valid_session_keeps_its_player_and_cookie(self):
        token_hash = hashlib.sha256(b"existing").hexdigest()
        self.storage.find_session.return_value = PlayerSession("known", token_hash, expires_at=101)

        identity = self.provider.resolve_or_create("existing")

        self.assertEqual(identity, PlayerIdentity("known"))
        self.identifiers.new_session_token.assert_not_called()
        self.storage.save_player_and_session.assert_not_called()

    def test_missing_or_malformed_cookie_needs_no_database_lookup(self):
        for token, reason in ((None, "missing_session"), ("", "invalid_session"), ("x" * 129, "invalid_session")):
            with self.subTest(reason=reason):
                result = self.provider.resolve(token)

                self.assertEqual(result, IdentityRejection(reason))
                self.storage.find_session.assert_not_called()
                self.storage.save_player_and_session.assert_not_called()

    def test_write_starts_a_session_for_an_unrecognized_browser(self):
        for token in (None, "", "x" * 129, "unknown"):
            with self.subTest(token=token):
                identity = self.provider.resolve_or_create(token)

                self.assertEqual(identity.player_id, "new-player")
                self.assertEqual(identity.new_cookie.token, "new-token")

    def test_read_rejects_an_unknown_token(self):
        result = self.provider.resolve("unknown")

        self.assertEqual(result, IdentityRejection("unknown_session"))
        self.storage.save_player_and_session.assert_not_called()

    def test_read_rejects_a_session_at_its_expiry(self):
        self.storage.find_session.return_value = PlayerSession("old", "hash", expires_at=100)

        result = self.provider.resolve("expired")

        self.assertEqual(result, IdentityRejection("expired_session"))
        self.storage.save_player_and_session.assert_not_called()

    def test_write_assigns_a_new_player_after_expiry(self):
        self.storage.find_session.return_value = PlayerSession("old", "hash", expires_at=99)

        identity = self.provider.resolve_or_create("expired")

        self.assertEqual(identity.player_id, "new-player")
        self.assertEqual(identity.new_cookie.token, "new-token")

    def test_lookup_failure_never_creates_a_player(self):
        self.storage.find_session.side_effect = StorageError

        with self.assertRaises(StorageError):
            self.provider.resolve_or_create("token")

        self.storage.save_player_and_session.assert_not_called()

    def test_save_failure_reaches_the_caller(self):
        self.storage.save_player_and_session.side_effect = StorageError

        with self.assertRaises(StorageError):
            self.provider.resolve_or_create(None)

    def test_lifetime_must_be_positive(self):
        for lifetime in (0, -1):
            with self.subTest(lifetime=lifetime):
                with self.assertRaises(ValueError):
                    AnonymousPlayerIdentityProvider(self.storage, self.clock, self.identifiers, lifetime)
