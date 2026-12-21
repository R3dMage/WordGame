import hashlib
import unittest
from unittest.mock import Mock

from application.create_game import CreateGameService
from application.creation_dependencies import Clock, IdentifierGenerator
from application.game_models import GameCreation, Session
from application.game_storage import GameStorage, StorageError
from application.session_lookup import SessionLookup


class CreateGameServiceTests(unittest.TestCase):
    def setUp(self):
        self.game_storage_mock = Mock(spec_set=GameStorage)
        self.game_storage_mock.find_session.return_value = None
        self.session_lookup = SessionLookup(self.game_storage_mock)
        self.clock_mock = Mock(spec_set=Clock)
        self.clock_mock.now.return_value = 1_700_000_000
        self.identifier_generator_mock = Mock(spec_set=IdentifierGenerator)
        self.identifier_generator_mock.new_session_token.return_value = "new-session-token"
        self.identifier_generator_mock.new_game_id.return_value = "new-game-id"
        self.identifier_generator_mock.new_invite_code.return_value = "new-invite-code"
        self.create_game_service = CreateGameService(
            self.game_storage_mock,
            clock=self.clock_mock,
            identifier_generator=self.identifier_generator_mock,
            session_lookup=self.session_lookup,
            session_lifetime_seconds=3600,
        )

    def test_first_visitor_gets_waiting_game_seat_and_new_session(self):
        expected_session_hash = hashlib.sha256(b"new-session-token").hexdigest()
        expected_session = Session(expected_session_hash, 1_700_003_600)
        expected_creation = GameCreation(
            "new-game-id", "waiting", 1, expected_session_hash, expected_session,
            invite_hash=hashlib.sha256(b"new-invite-code").hexdigest(),
        )

        creation_result = self.create_game_service.execute(None)

        self.assertEqual(creation_result.game_id, "new-game-id")
        self.assertEqual(creation_result.status, "waiting")
        self.assertEqual(creation_result.seat, 1)
        self.assertEqual(creation_result.session_token, "new-session-token")
        self.assertEqual(creation_result.session_max_age, 3600)
        self.assertEqual(creation_result.invite_code, "new-invite-code")
        self.identifier_generator_mock.new_invite_code.assert_called_once_with()
        self.game_storage_mock.find_session.assert_not_called()
        self.game_storage_mock.save_creation.assert_called_once_with(expected_creation)

    def test_valid_session_is_reused_for_another_game(self):
        existing_hash = hashlib.sha256(b"existing-token").hexdigest()
        self.game_storage_mock.find_session.return_value = Session(existing_hash, 1_700_000_001)
        expected_creation = GameCreation(
            "new-game-id", "waiting", 1, existing_hash, None,
            invite_hash=hashlib.sha256(b"new-invite-code").hexdigest(),
        )

        creation_result = self.create_game_service.execute("existing-token")

        self.assertIsNone(creation_result.session_token)
        self.assertEqual(creation_result.invite_code, "new-invite-code")
        self.identifier_generator_mock.new_invite_code.assert_called_once_with()
        self.game_storage_mock.find_session.assert_called_once_with(existing_hash)
        self.game_storage_mock.save_creation.assert_called_once_with(expected_creation)
        self.identifier_generator_mock.new_session_token.assert_not_called()

    def test_expired_session_is_replaced(self):
        expired_hash = hashlib.sha256(b"expired-token").hexdigest()
        self.game_storage_mock.find_session.return_value = Session(expired_hash, 1_699_999_999)

        creation_result = self.create_game_service.execute("expired-token")

        self.assertEqual(creation_result.session_token, "new-session-token")
        self.game_storage_mock.find_session.assert_called_once_with(expired_hash)

    def test_session_expiring_now_is_replaced(self):
        expired_hash = hashlib.sha256(b"expired-token").hexdigest()
        self.game_storage_mock.find_session.return_value = Session(expired_hash, 1_700_000_000)

        creation_result = self.create_game_service.execute("expired-token")

        self.assertEqual(creation_result.session_token, "new-session-token")
        self.game_storage_mock.find_session.assert_called_once_with(expired_hash)

    def test_unknown_session_is_replaced_after_lookup(self):
        unknown_hash = hashlib.sha256(b"unknown-token").hexdigest()

        creation_result = self.create_game_service.execute("unknown-token")

        self.assertEqual(creation_result.session_token, "new-session-token")
        self.game_storage_mock.find_session.assert_called_once_with(unknown_hash)

    def test_empty_cookie_starts_a_session_without_lookup(self):
        creation_result = self.create_game_service.execute("")

        self.assertEqual(creation_result.session_token, "new-session-token")
        self.game_storage_mock.find_session.assert_not_called()

    def test_oversized_cookie_starts_a_session_without_lookup(self):
        creation_result = self.create_game_service.execute("x" * 129)

        self.assertEqual(creation_result.session_token, "new-session-token")
        self.game_storage_mock.find_session.assert_not_called()

    def test_session_lookup_failure_does_not_attempt_a_write(self):
        self.game_storage_mock.find_session.side_effect = StorageError("lookup failed")

        with self.assertRaises(StorageError):
            self.create_game_service.execute("existing-token")

        self.game_storage_mock.save_creation.assert_not_called()

    def test_save_failure_is_reported_to_the_caller(self):
        self.game_storage_mock.save_creation.side_effect = StorageError("write failed")

        with self.assertRaises(StorageError):
            self.create_game_service.execute(None)

    def test_default_session_lifetime_is_ninety_days(self):
        default_service = CreateGameService(
            self.game_storage_mock, self.clock_mock, self.identifier_generator_mock, self.session_lookup
        )

        creation_result = default_service.execute(None)

        saved_creation = self.game_storage_mock.save_creation.call_args.args[0]
        expected_hash = hashlib.sha256(creation_result.session_token.encode()).hexdigest()
        self.assertEqual(creation_result.session_max_age, 90 * 24 * 60 * 60)
        self.assertEqual(saved_creation.session_hash, expected_hash)
        self.assertEqual(saved_creation.new_session.expires_at, 1_700_000_000 + 90 * 24 * 60 * 60)

    def test_zero_session_lifetime_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "session_lifetime_seconds must be positive"):
            CreateGameService(
                self.game_storage_mock, self.clock_mock, self.identifier_generator_mock,
                self.session_lookup,
                session_lifetime_seconds=0,
            )

    def test_negative_session_lifetime_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "session_lifetime_seconds must be positive"):
            CreateGameService(
                self.game_storage_mock, self.clock_mock, self.identifier_generator_mock,
                self.session_lookup,
                session_lifetime_seconds=-1,
            )

    def test_maximum_length_cookie_is_looked_up(self):
        supplied_token = "x" * 128
        expected_hash = hashlib.sha256(supplied_token.encode()).hexdigest()

        self.create_game_service.execute(supplied_token)

        self.game_storage_mock.find_session.assert_called_once_with(expected_hash)
