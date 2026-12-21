from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from application.create_game import CreateGameService
from application.creation_dependencies import Clock
from application.game_models import GetGameResult
from application.get_game import GameUnavailable, GetGameService
from application.join_game import JoinGameService
from application.session_lookup import SessionLookup
from infrastructure.sqlite_game_storage import SqliteGameStorage
from infrastructure.system_dependencies import SystemIdentifierGenerator


class GetGameServiceIntegrationTests(unittest.TestCase):
    def setUp(self):
        database_directory = TemporaryDirectory()
        self.addCleanup(database_directory.cleanup)
        self.database_path = Path(database_directory.name) / "games.sqlite3"
        self.game_storage = SqliteGameStorage(self.database_path)
        self.game_storage.initialize()
        self.clock_mock = Mock(spec_set=Clock)
        self.clock_mock.now.return_value = 1_700_000_000
        self.session_lookup = SessionLookup(self.game_storage)
        self.create_game_service = CreateGameService(
            self.game_storage, self.clock_mock, SystemIdentifierGenerator(), self.session_lookup,
            session_lifetime_seconds=3600,
        )
        self.join_game_service = JoinGameService(
            self.game_storage, self.clock_mock, SystemIdentifierGenerator(), self.session_lookup,
            session_lifetime_seconds=3600,
        )
        self.get_game_service = GetGameService(self.game_storage, self.session_lookup, self.clock_mock)
        self.creation_result = self.create_game_service.execute(None)

    def test_create_read_join_and_read_both_seats_without_mutating_on_reads(self):
        game_id = self.creation_result.game_id
        before_waiting_read = self.database_path.read_bytes()

        waiting_game = self.get_game_service.execute(game_id, self.creation_result.session_token)

        self.assertEqual(waiting_game, GetGameResult(game_id, "waiting", 1))
        self.assertEqual(self.database_path.read_bytes(), before_waiting_read)
        join_result = self.join_game_service.execute(self.creation_result.invite_code, None)
        before_ready_reads = self.database_path.read_bytes()

        creator_game = self.get_game_service.execute(game_id, self.creation_result.session_token)
        joiner_game = self.get_game_service.execute(game_id, join_result.session_token)

        self.assertEqual(creator_game, GetGameResult(game_id, "ready", 1))
        self.assertEqual(joiner_game, GetGameResult(game_id, "ready", 2))
        self.assertEqual(self.database_path.read_bytes(), before_ready_reads)

    def test_access_survives_reopening_storage_and_creating_another_game(self):
        second_creation = self.create_game_service.execute(self.creation_result.session_token)
        reopened_storage = SqliteGameStorage(self.database_path)
        reopened_storage.initialize()
        returning_service = GetGameService(reopened_storage, SessionLookup(reopened_storage), self.clock_mock)
        before_reads = self.database_path.read_bytes()

        for game_id in (self.creation_result.game_id, second_creation.game_id):
            with self.subTest(game_id=game_id):
                self.assertEqual(
                    returning_service.execute(game_id, self.creation_result.session_token),
                    GetGameResult(game_id, "waiting", 1),
                )
        self.assertEqual(self.database_path.read_bytes(), before_reads)

    def test_rejected_reads_do_not_create_sessions_or_change_games_seats_or_invites(self):
        stranger_creation = self.create_game_service.execute(None)
        before_reads = self.database_path.read_bytes()
        for game_id, session_token, reason in (
            (self.creation_result.game_id, None, "missing_session"),
            (self.creation_result.game_id, "", "invalid_session"),
            (self.creation_result.game_id, "x" * 129, "invalid_session"),
            (self.creation_result.game_id, "unknown-token", "unknown_session"),
            ("missing-game", self.creation_result.session_token, "missing_game"),
            (self.creation_result.game_id, stranger_creation.session_token, "not_in_game"),
        ):
            with self.subTest(reason=reason):
                with self.assertRaises(GameUnavailable) as raised_error:
                    self.get_game_service.execute(game_id, session_token)

                self.assertEqual(raised_error.exception.reason, reason)
                self.assertEqual(self.database_path.read_bytes(), before_reads)

    def test_expired_session_is_rejected_without_renewal_or_replacement(self):
        self.clock_mock.now.return_value += 3600
        before_read = self.database_path.read_bytes()

        with self.assertRaises(GameUnavailable) as raised_error:
            self.get_game_service.execute(self.creation_result.game_id, self.creation_result.session_token)

        self.assertEqual(raised_error.exception.reason, "expired_session")
        self.assertEqual(self.database_path.read_bytes(), before_read)
