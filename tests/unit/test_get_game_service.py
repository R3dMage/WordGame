import hashlib
import unittest
from unittest.mock import Mock

from application.creation_dependencies import Clock
from application.game_models import GameLookupResult, GetGameResult, Session
from application.game_storage import GameStorage, StorageError, StorageUnavailable
from application.get_game import GameUnavailable, GetGameService
from application.session_lookup import SessionLookup


class GetGameServiceTests(unittest.TestCase):
    def setUp(self):
        self.now = 1_700_000_000
        self.session_token = "existing-session-token"
        self.session_hash = hashlib.sha256(self.session_token.encode()).hexdigest()
        self.game_storage_mock = Mock(spec_set=GameStorage)
        self.game_storage_mock.find_session.return_value = Session(self.session_hash, self.now + 1)
        self.game_storage_mock.find_game_for_session.return_value = GameLookupResult("game-one", "waiting", 1)
        self.clock_mock = Mock(spec_set=Clock)
        self.clock_mock.now.return_value = self.now
        self.session_lookup = SessionLookup(self.game_storage_mock)
        self.get_game_service = GetGameService(
            self.game_storage_mock, self.session_lookup, self.clock_mock,
        )

    def test_member_receives_only_game_status_and_own_seat(self):
        for status, seat in (("waiting", 1), ("ready", 1), ("ready", 2)):
            with self.subTest(status=status, seat=seat):
                self.game_storage_mock.find_game_for_session.return_value = GameLookupResult(
                    "game-one", status, seat,
                )

                game_result = self.get_game_service.execute("game-one", self.session_token)

                self.assertEqual(game_result, GetGameResult("game-one", status, seat))
        self.game_storage_mock.find_session.assert_called_with(self.session_hash)
        self.game_storage_mock.find_game_for_session.assert_called_with("game-one", self.session_hash)

    def test_missing_or_invalid_session_is_rejected_without_storage_lookup(self):
        for session_token, reason in (
            (None, "missing_session"), ("", "invalid_session"), ("x" * 129, "invalid_session"),
        ):
            with self.subTest(reason=reason, token_length=len(session_token or "")):
                with self.assertRaises(GameUnavailable) as raised_error:
                    self.get_game_service.execute("game-one", session_token)

                self.assertEqual(raised_error.exception.reason, reason)
                self.assertEqual(str(raised_error.exception), reason)
        self.game_storage_mock.find_session.assert_not_called()
        self.game_storage_mock.find_game_for_session.assert_not_called()

    def test_unknown_session_is_rejected_before_game_lookup(self):
        self.game_storage_mock.find_session.return_value = None

        with self.assertRaises(GameUnavailable) as raised_error:
            self.get_game_service.execute("game-one", self.session_token)

        self.assertEqual(raised_error.exception.reason, "unknown_session")
        self.game_storage_mock.find_game_for_session.assert_not_called()

    def test_session_expiring_at_or_before_now_is_rejected_before_game_lookup(self):
        for expires_at in (self.now - 1, self.now):
            with self.subTest(expires_at=expires_at):
                self.game_storage_mock.find_session.return_value = Session(self.session_hash, expires_at)

                with self.assertRaises(GameUnavailable) as raised_error:
                    self.get_game_service.execute("game-one", self.session_token)

                self.assertEqual(raised_error.exception.reason, "expired_session")
        self.game_storage_mock.find_game_for_session.assert_not_called()

    def test_maximum_length_session_token_is_looked_up(self):
        session_token = "x" * 128
        session_hash = hashlib.sha256(session_token.encode()).hexdigest()
        self.game_storage_mock.find_session.return_value = Session(session_hash, self.now + 1)

        self.get_game_service.execute("game-one", session_token)

        self.game_storage_mock.find_session.assert_called_once_with(session_hash)
        self.game_storage_mock.find_game_for_session.assert_called_once_with("game-one", session_hash)
        self.clock_mock.now.assert_called_once_with()

    def test_missing_game_and_missing_membership_have_distinct_internal_reasons(self):
        for game_lookup, reason in (
            (None, "missing_game"),
            (GameLookupResult("game-one", "waiting", None), "not_in_game"),
        ):
            with self.subTest(reason=reason):
                self.game_storage_mock.find_game_for_session.return_value = game_lookup

                with self.assertRaises(GameUnavailable) as raised_error:
                    self.get_game_service.execute("game-one", self.session_token)

                self.assertEqual(raised_error.exception.reason, reason)

    def test_storage_failures_are_not_disguised_as_access_rejections(self):
        for operation in ("find_session", "find_game_for_session"):
            for failure_type in (StorageUnavailable, StorageError):
                with self.subTest(operation=operation, failure_type=failure_type):
                    storage_method = getattr(self.game_storage_mock, operation)
                    storage_method.side_effect = failure_type("controlled storage failure")

                    with self.assertRaises(failure_type):
                        self.get_game_service.execute("game-one", self.session_token)

                    storage_method.side_effect = None
