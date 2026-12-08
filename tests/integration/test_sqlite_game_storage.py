from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from application.game_models import GameCreation, Session
from application.game_storage import StorageError, StorageUnavailable
from infrastructure.sqlite_game_storage import SqliteGameStorage, UnsupportedSchemaError


class SqliteGameStorageTests(unittest.TestCase):
    def setUp(self):
        database_directory = TemporaryDirectory()
        self.addCleanup(database_directory.cleanup)
        self.database_path = Path(database_directory.name) / "data" / "games.sqlite3"
        self.game_storage = SqliteGameStorage(self.database_path, timeout_seconds=0)
        self.game_storage.initialize()
        self.new_session = Session("session-hash", 1_700_003_600)
        self.creation = GameCreation("game-one", "waiting", 1, "session-hash", self.new_session)

    def test_creation_persists_session_waiting_game_and_first_seat(self):
        self.game_storage.save_creation(self.creation)

        with closing(sqlite3.connect(self.database_path)) as database:
            sessions = database.execute("SELECT token_hash, expires_at FROM sessions").fetchall()
            games = database.execute("SELECT id, status FROM games").fetchall()
            seats = database.execute("SELECT game_id, seat, session_hash FROM game_seats").fetchall()
        self.assertEqual(sessions, [("session-hash", 1_700_003_600)])
        self.assertEqual(games, [("game-one", "waiting")])
        self.assertEqual(seats, [("game-one", 1, "session-hash")])

    def test_session_can_be_found_after_reopening_storage(self):
        self.game_storage.save_creation(self.creation)
        reopened_storage = SqliteGameStorage(self.database_path)
        reopened_storage.initialize()

        stored_session = reopened_storage.find_session("session-hash")

        self.assertEqual(stored_session, self.new_session)

    def test_unknown_session_returns_none(self):
        stored_session = self.game_storage.find_session("unknown-hash")

        self.assertIsNone(stored_session)

    def test_existing_session_can_own_another_game(self):
        self.game_storage.save_creation(self.creation)
        second_creation = GameCreation("game-two", "waiting", 1, "session-hash", None)

        self.game_storage.save_creation(second_creation)

        with closing(sqlite3.connect(self.database_path)) as database:
            session_count = database.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
            games = database.execute("SELECT id FROM games ORDER BY id").fetchall()
            seats = database.execute(
                "SELECT game_id, seat, session_hash FROM game_seats ORDER BY game_id"
            ).fetchall()
        self.assertEqual(session_count, 1)
        self.assertEqual(games, [("game-one",), ("game-two",)])
        self.assertEqual(seats, [("game-one", 1, "session-hash"), ("game-two", 1, "session-hash")])

    def test_mid_operation_failure_rolls_back_new_session_and_game_then_recovers(self):
        self.game_storage.save_creation(self.creation)
        second_creation = GameCreation(
            "game-two", "waiting", 1, "second-hash", Session("second-hash", 1_700_003_600)
        )
        with closing(sqlite3.connect(self.database_path)) as database, database:
            database.execute("""
                CREATE TRIGGER reject_seat BEFORE INSERT ON game_seats
                BEGIN SELECT RAISE(ABORT, 'controlled seat failure'); END
            """)

        with self.assertRaises(StorageError):
            self.game_storage.save_creation(second_creation)

        with closing(sqlite3.connect(self.database_path)) as database, database:
            sessions = database.execute("SELECT token_hash FROM sessions").fetchall()
            games = database.execute("SELECT id FROM games").fetchall()
            seats = database.execute("SELECT game_id FROM game_seats").fetchall()
            database.execute("DROP TRIGGER reject_seat")
        self.assertEqual(sessions, [("session-hash",)])
        self.assertEqual(games, [("game-one",)])
        self.assertEqual(seats, [("game-one",)])

        self.game_storage.save_creation(second_creation)

        recovered_session = self.game_storage.find_session("second-hash")
        self.assertEqual(recovered_session, second_creation.new_session)

    def test_missing_creator_session_cannot_leave_an_orphan_game(self):
        orphan_creation = GameCreation("orphan", "waiting", 1, "missing-hash", None)

        with self.assertRaises(StorageError):
            self.game_storage.save_creation(orphan_creation)

        with closing(sqlite3.connect(self.database_path)) as database:
            game_count = database.execute("SELECT COUNT(*) FROM games").fetchone()[0]
        self.assertEqual(game_count, 0)

    def test_busy_database_reports_retryable_storage_failure(self):
        with closing(sqlite3.connect(self.database_path)) as locked_database:
            locked_database.execute("BEGIN IMMEDIATE")

            with self.assertRaises(StorageUnavailable):
                self.game_storage.save_creation(self.creation)

        stored_session = self.game_storage.find_session("session-hash")
        self.assertIsNone(stored_session)

    def test_read_failure_is_translated_without_exposing_sqlite_exception(self):
        with closing(sqlite3.connect(self.database_path)) as database, database:
            database.execute("DROP TABLE sessions")

        with self.assertRaises(StorageError) as raised_error:
            self.game_storage.find_session("session-hash")

        self.assertIsInstance(raised_error.exception.__cause__, sqlite3.Error)

    def test_unsupported_schema_preserves_existing_records(self):
        self.game_storage.save_creation(self.creation)
        with closing(sqlite3.connect(self.database_path)) as database, database:
            database.execute("PRAGMA user_version = 2")

        with self.assertRaisesRegex(UnsupportedSchemaError, "Unsupported database schema version: 2"):
            self.game_storage.initialize()

        with closing(sqlite3.connect(self.database_path)) as database:
            schema_version = database.execute("PRAGMA user_version").fetchone()[0]
            sessions = database.execute("SELECT token_hash, expires_at FROM sessions").fetchall()
            games = database.execute("SELECT id, status FROM games").fetchall()
            seats = database.execute("SELECT game_id, seat, session_hash FROM game_seats").fetchall()
        self.assertEqual(schema_version, 2)
        self.assertEqual(sessions, [("session-hash", 1_700_003_600)])
        self.assertEqual(games, [("game-one", "waiting")])
        self.assertEqual(seats, [("game-one", 1, "session-hash")])
