from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from application.game_models import GameCreation, GameJoin, GameLookupResult, Session
from application.game_storage import StorageError, StorageUnavailable
from infrastructure.sqlite_game_storage import SqliteGameStorage


class GetGameStorageTests(unittest.TestCase):
    def setUp(self):
        database_directory = TemporaryDirectory()
        self.addCleanup(database_directory.cleanup)
        self.database_path = Path(database_directory.name) / "games.sqlite3"
        self.game_storage = SqliteGameStorage(self.database_path, timeout_seconds=0)
        self.game_storage.initialize()
        self.game_storage.save_creation(GameCreation(
            "game-one", "waiting", 1, "creator-hash", Session("creator-hash", 1_700_003_600),
            "invite-hash",
        ))

    def test_waiting_game_returns_creator_seat_without_changing_database(self):
        before_read = self.database_path.read_bytes()

        game_lookup = self.game_storage.find_game_for_session("game-one", "creator-hash")

        self.assertEqual(game_lookup, GameLookupResult("game-one", "waiting", 1))
        self.assertEqual(self.database_path.read_bytes(), before_read)

    def test_missing_game_and_missing_membership_remain_distinguishable(self):
        before_read = self.database_path.read_bytes()

        missing_game = self.game_storage.find_game_for_session("missing-game", "creator-hash")
        nonmember_game = self.game_storage.find_game_for_session("game-one", "stranger-hash")

        self.assertIsNone(missing_game)
        self.assertEqual(nonmember_game, GameLookupResult("game-one", "waiting", None))
        self.assertEqual(self.database_path.read_bytes(), before_read)

    def test_joined_game_returns_each_callers_seat_and_no_seat_for_a_stranger(self):
        self.game_storage.redeem_invite(GameJoin(
            "invite-hash", "joining-hash", Session("joining-hash", 1_700_003_600),
        ))

        for session_hash, seat in (("creator-hash", 1), ("joining-hash", 2), ("stranger-hash", None)):
            with self.subTest(session_hash=session_hash):
                self.assertEqual(
                    self.game_storage.find_game_for_session("game-one", session_hash),
                    GameLookupResult("game-one", "ready", seat),
                )

    def test_membership_in_another_game_does_not_grant_a_seat(self):
        self.game_storage.save_creation(GameCreation(
            "game-two", "waiting", 1, "other-creator-hash",
            Session("other-creator-hash", 1_700_003_600), "other-invite-hash",
        ))

        game_lookup = self.game_storage.find_game_for_session("game-one", "other-creator-hash")

        self.assertEqual(game_lookup, GameLookupResult("game-one", "waiting", None))

    def test_exclusive_lock_reports_retryable_read_failure_and_read_recovers(self):
        with closing(sqlite3.connect(self.database_path)) as locked_database:
            locked_database.execute("BEGIN EXCLUSIVE")

            with self.assertRaises(StorageUnavailable):
                self.game_storage.find_game_for_session("game-one", "creator-hash")

        self.assertEqual(
            self.game_storage.find_game_for_session("game-one", "creator-hash"),
            GameLookupResult("game-one", "waiting", 1),
        )

    def test_query_failure_is_translated_to_storage_error(self):
        with closing(sqlite3.connect(self.database_path)) as database, database:
            database.execute("DROP TABLE game_seats")

        with self.assertRaises(StorageError) as raised_error:
            self.game_storage.find_game_for_session("game-one", "creator-hash")

        self.assertIsInstance(raised_error.exception.__cause__, sqlite3.Error)
