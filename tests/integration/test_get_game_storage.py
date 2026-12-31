from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from application.game_models import GameCreation, GameJoin, GameLookupResult
from application.game_storage import StorageError, StorageUnavailable
from infrastructure.sqlite_game_storage import SqliteGameStorage


class GetGameStorageTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database_path = Path(directory.name) / "games.sqlite3"
        self.storage = SqliteGameStorage(self.database_path, timeout_seconds=0)
        self.storage.initialize()
        with closing(sqlite3.connect(self.database_path, autocommit=True)) as database:
            database.execute("INSERT INTO players (id) VALUES ('creator'), ('joiner'), ('stranger')")
        self.storage.save_creation(GameCreation("game", "waiting", 1, "creator", "invite-hash"))

    def test_waiting_game_returns_creator_seat(self):
        before = self.database_path.read_bytes()

        result = self.storage.find_game_for_player("game", "creator")

        self.assertEqual(result, GameLookupResult("game", "waiting", 1))
        self.assertEqual(self.database_path.read_bytes(), before)

    def test_missing_game_returns_none(self):
        result = self.storage.find_game_for_player("missing", "creator")

        self.assertIsNone(result)

    def test_lookup_returns_only_the_callers_seat(self):
        self.storage.redeem_invite(GameJoin("invite-hash", "joiner"))

        for player_id, seat in (("creator", 1), ("joiner", 2), ("stranger", None)):
            with self.subTest(player_id=player_id):
                result = self.storage.find_game_for_player("game", player_id)

                self.assertEqual(result, GameLookupResult("game", "ready", seat))

    def test_owning_another_game_does_not_grant_a_seat(self):
        self.storage.save_creation(GameCreation("other-game", "waiting", 1, "stranger", "other-invite"))

        result = self.storage.find_game_for_player("game", "stranger")

        self.assertEqual(result, GameLookupResult("game", "waiting", None))

    def test_exclusive_lock_causes_a_retryable_error(self):
        with closing(sqlite3.connect(self.database_path)) as database:
            database.execute("BEGIN EXCLUSIVE")

            with self.assertRaises(StorageUnavailable):
                self.storage.find_game_for_player("game", "creator")

    def test_read_succeeds_after_lock_is_released(self):
        with closing(sqlite3.connect(self.database_path)) as database:
            database.execute("BEGIN EXCLUSIVE")
            with self.assertRaises(StorageUnavailable):
                self.storage.find_game_for_player("game", "creator")

        result = self.storage.find_game_for_player("game", "creator")

        self.assertEqual(result, GameLookupResult("game", "waiting", 1))

    def test_query_failure_is_translated_to_storage_error(self):
        with closing(sqlite3.connect(self.database_path)) as database:
            database.execute("DROP TABLE game_seats")

        with self.assertRaises(StorageError) as error:
            self.storage.find_game_for_player("game", "creator")

        self.assertIsInstance(error.exception.__cause__, sqlite3.Error)
