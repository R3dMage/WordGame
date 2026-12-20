import hashlib
import unittest
from unittest.mock import Mock

from application.creation_dependencies import Clock, IdentifierGenerator
from application.game_models import GameJoin, Session
from application.game_storage import AlreadyInGame, GameStorage, InviteUnavailable, StorageError
from application.join_game import JoinGameService
from application.session_lookup import SessionLookup


class JoinGameServiceTests(unittest.TestCase):
    def setUp(self):
        self.game_storage_mock = Mock(spec_set=GameStorage)
        self.game_storage_mock.find_session.return_value = None
        self.game_storage_mock.redeem_invite.return_value = "invited-game"
        self.clock_mock = Mock(spec_set=Clock)
        self.clock_mock.now.return_value = 1_700_000_000
        self.identifier_generator_mock = Mock(spec_set=IdentifierGenerator)
        self.identifier_generator_mock.new_session_token.return_value = "joining-session-token"
        self.join_game_service = JoinGameService(
            self.game_storage_mock, self.clock_mock, self.identifier_generator_mock,
            SessionLookup(self.game_storage_mock),
            session_lifetime_seconds=3600,
        )

    def test_new_visitor_passes_only_hashes_and_prepared_session_to_redemption(self):
        session_hash = hashlib.sha256(b"joining-session-token").hexdigest()

        join_result = self.join_game_service.execute("private-invite", None)

        self.game_storage_mock.redeem_invite.assert_called_once_with(GameJoin(
            hashlib.sha256(b"private-invite").hexdigest(), session_hash,
            Session(session_hash, 1_700_003_600),
        ))
        self.assertEqual(join_result.game_id, "invited-game")
        self.assertEqual(join_result.status, "ready")
        self.assertEqual(join_result.seat, 2)
        self.assertEqual(join_result.session_token, "joining-session-token")
        self.assertEqual(join_result.session_max_age, 3600)
        self.identifier_generator_mock.new_game_id.assert_not_called()
        self.identifier_generator_mock.new_invite_code.assert_not_called()
        self.game_storage_mock.save_creation.assert_not_called()

    def test_existing_session_is_reused_without_preparing_a_new_session(self):
        session_hash = hashlib.sha256(b"existing-token").hexdigest()
        self.game_storage_mock.find_session.return_value = Session(session_hash, 1_700_003_600)

        join_result = self.join_game_service.execute("private-invite", "existing-token")

        self.game_storage_mock.redeem_invite.assert_called_once_with(GameJoin(
            hashlib.sha256(b"private-invite").hexdigest(), session_hash, None,
        ))
        self.assertIsNone(join_result.session_token)
        self.identifier_generator_mock.new_session_token.assert_not_called()

    def test_lookup_failure_prevents_redemption(self):
        self.game_storage_mock.find_session.side_effect = StorageError("lookup failed")

        with self.assertRaises(StorageError):
            self.join_game_service.execute("private-invite", "existing-token")

        self.game_storage_mock.redeem_invite.assert_not_called()

    def test_redemption_rejections_and_failures_reach_the_http_caller(self):
        for failure_type in (InviteUnavailable, AlreadyInGame, StorageError):
            with self.subTest(failure_type=failure_type):
                self.game_storage_mock.redeem_invite.side_effect = failure_type()

                with self.assertRaises(failure_type):
                    self.join_game_service.execute("private-invite", None)
