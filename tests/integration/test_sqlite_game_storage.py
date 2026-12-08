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
        self.creation = GameCreation(
            "game-one", "waiting", 1, "session-hash", self.new_session,
            invite_hash="invite-hash",
        )

    def test_creation_persists_session_waiting_game_first_seat_and_invite(self):
        self.game_storage.save_creation(self.creation)

        with closing(sqlite3.connect(self.database_path)) as database:
            sessions = database.execute("SELECT token_hash, expires_at FROM sessions").fetchall()
            games = database.execute("SELECT id, status FROM games").fetchall()
            seats = database.execute("SELECT game_id, seat, session_hash FROM game_seats").fetchall()
        self.assertEqual(sessions, [("session-hash", 1_700_003_600)])
        self.assertEqual(games, [("game-one", "waiting")])
        self.assertEqual(seats, [("game-one", 1, "session-hash")])
        with closing(sqlite3.connect(self.database_path)) as database:
            invites = database.execute("SELECT invite_hash, game_id FROM game_invites").fetchall()
            schema_version = database.execute("PRAGMA user_version").fetchone()[0]
        self.assertEqual(invites, [("invite-hash", "game-one")])
        self.assertEqual(schema_version, 2)

    def test_session_can_be_found_after_reopening_storage(self):
        self.game_storage.save_creation(self.creation)
        reopened_storage = SqliteGameStorage(self.database_path)
        reopened_storage.initialize()

        stored_session = reopened_storage.find_session("session-hash")

        self.assertEqual(stored_session, self.new_session)
        with closing(sqlite3.connect(self.database_path)) as database:
            invites = database.execute("SELECT invite_hash, game_id FROM game_invites").fetchall()
        self.assertEqual(invites, [("invite-hash", "game-one")])

    def test_unknown_session_returns_none(self):
        stored_session = self.game_storage.find_session("unknown-hash")

        self.assertIsNone(stored_session)

    def test_existing_session_can_own_another_game(self):
        self.game_storage.save_creation(self.creation)
        second_creation = GameCreation(
            "game-two", "waiting", 1, "session-hash", None,
            invite_hash="second-invite-hash",
        )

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
            "game-two", "waiting", 1, "second-hash", Session("second-hash", 1_700_003_600),
            invite_hash="second-invite-hash",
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
        orphan_creation = GameCreation(
            "orphan", "waiting", 1, "missing-hash", None, invite_hash="orphan-invite-hash",
        )

        with self.assertRaises(StorageError):
            self.game_storage.save_creation(orphan_creation)

        with closing(sqlite3.connect(self.database_path)) as database:
            game_count = database.execute("SELECT COUNT(*) FROM games").fetchone()[0]
        self.assertEqual(game_count, 0)

    def test_duplicate_invite_rolls_back_new_session_game_and_seat(self):
        self.game_storage.save_creation(self.creation)
        second_creation = GameCreation(
            "game-two", "waiting", 1, "second-session-hash",
            Session("second-session-hash", 1_700_003_600), invite_hash="invite-hash",
        )

        with self.assertRaises(StorageError):
            self.game_storage.save_creation(second_creation)

        with closing(sqlite3.connect(self.database_path)) as database:
            sessions = database.execute("SELECT token_hash FROM sessions").fetchall()
            games = database.execute("SELECT id FROM games").fetchall()
            seats = database.execute("SELECT game_id, seat FROM game_seats").fetchall()
            invites = database.execute("SELECT invite_hash, game_id FROM game_invites").fetchall()
        self.assertEqual(sessions, [("session-hash",)])
        self.assertEqual(games, [("game-one",)])
        self.assertEqual(seats, [("game-one", 1)])
        self.assertEqual(invites, [("invite-hash", "game-one")])

    def test_invite_constraints_reject_duplicate_missing_and_null_values(self):
        self.game_storage.save_creation(self.creation)
        with closing(sqlite3.connect(self.database_path)) as database:
            database.execute("PRAGMA foreign_keys = ON")
            with database:
                database.execute("INSERT INTO games (id, status) VALUES ('game-two', 'waiting')")
            invalid_invites = [
                ("duplicate hash", "invite-hash", "game-two"),
                ("duplicate game", "another-invite-hash", "game-one"),
                ("missing game", "another-invite-hash", "missing-game"),
                ("null hash", None, "game-two"),
                ("null game", "another-invite-hash", None),
            ]
            for reason, invite_hash, game_id in invalid_invites:
                with self.subTest(reason=reason):
                    with self.assertRaises(sqlite3.IntegrityError), database:
                        database.execute(
                            "INSERT INTO game_invites (invite_hash, game_id) VALUES (?, ?)",
                            (invite_hash, game_id),
                        )
            invites = database.execute("SELECT invite_hash, game_id FROM game_invites").fetchall()
        self.assertEqual(invites, [("invite-hash", "game-one")])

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
            database.execute("PRAGMA user_version = 3")

        with self.assertRaisesRegex(UnsupportedSchemaError, "Unsupported database schema version: 3"):
            self.game_storage.initialize()

        with closing(sqlite3.connect(self.database_path)) as database:
            schema_version = database.execute("PRAGMA user_version").fetchone()[0]
            sessions = database.execute("SELECT token_hash, expires_at FROM sessions").fetchall()
            games = database.execute("SELECT id, status FROM games").fetchall()
            seats = database.execute("SELECT game_id, seat, session_hash FROM game_seats").fetchall()
        self.assertEqual(schema_version, 3)
        self.assertEqual(sessions, [("session-hash", 1_700_003_600)])
        self.assertEqual(games, [("game-one", "waiting")])
        self.assertEqual(seats, [("game-one", 1, "session-hash")])


class SqliteSchemaUpgradeTests(unittest.TestCase):
    def setUp(self):
        database_directory = TemporaryDirectory()
        self.addCleanup(database_directory.cleanup)
        self.database_path = Path(database_directory.name) / "version-one.sqlite3"
        self.game_storage = SqliteGameStorage(self.database_path)
        # This fixture is the version-1 schema, independent of current initialization.
        with closing(sqlite3.connect(self.database_path)) as database:
            database.executescript("""
                CREATE TABLE sessions (
                    token_hash TEXT PRIMARY KEY,
                    expires_at INTEGER NOT NULL
                );
                CREATE TABLE games (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL CHECK (status IN ('waiting', 'ready'))
                );
                CREATE TABLE game_seats (
                    game_id TEXT NOT NULL REFERENCES games(id),
                    seat INTEGER NOT NULL CHECK (seat IN (1, 2)),
                    session_hash TEXT NOT NULL REFERENCES sessions(token_hash),
                    PRIMARY KEY (game_id, seat),
                    UNIQUE (game_id, session_hash)
                );
                PRAGMA user_version = 1;
            """)

    def test_empty_version_one_database_is_upgraded(self):
        self.game_storage.initialize()

        with closing(sqlite3.connect(self.database_path)) as database:
            version = database.execute("PRAGMA user_version").fetchone()[0]
            invites = database.execute("SELECT invite_hash, game_id FROM game_invites").fetchall()
            counts = [database.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                      for table in ("sessions", "games", "game_seats")]
        self.assertEqual(version, 2)
        self.assertEqual(invites, [])
        self.assertEqual(counts, [0, 0, 0])

    def test_upgrade_preserves_existing_data_and_accepts_new_invites(self):
        with closing(sqlite3.connect(self.database_path)) as database, database:
            database.execute("INSERT INTO sessions VALUES ('existing-session-hash', 1700003600)")
            database.execute("INSERT INTO games VALUES ('existing-game', 'waiting')")
            database.execute("INSERT INTO game_seats VALUES ('existing-game', 1, 'existing-session-hash')")

        self.game_storage.initialize()
        self.game_storage.initialize()

        with closing(sqlite3.connect(self.database_path)) as database:
            version = database.execute("PRAGMA user_version").fetchone()[0]
            sessions = database.execute("SELECT token_hash, expires_at FROM sessions").fetchall()
            games = database.execute("SELECT id, status FROM games").fetchall()
            seats = database.execute("SELECT game_id, seat, session_hash FROM game_seats").fetchall()
            invites = database.execute("SELECT invite_hash, game_id FROM game_invites").fetchall()
        self.assertEqual(version, 2)
        self.assertEqual(sessions, [("existing-session-hash", 1_700_003_600)])
        self.assertEqual(games, [("existing-game", "waiting")])
        self.assertEqual(seats, [("existing-game", 1, "existing-session-hash")])
        self.assertEqual(invites, [])

        self.game_storage.save_creation(GameCreation(
            "new-game", "waiting", 1, "existing-session-hash", None,
            invite_hash="new-invite-hash",
        ))

        with closing(sqlite3.connect(self.database_path)) as database:
            invites = database.execute("SELECT invite_hash, game_id FROM game_invites").fetchall()
        self.assertEqual(invites, [("new-invite-hash", "new-game")])

    def test_failed_upgrade_keeps_previous_version_and_can_be_retried(self):
        with closing(sqlite3.connect(self.database_path)) as database, database:
            database.execute("CREATE VIEW game_invites AS SELECT id FROM games")

        with self.assertRaises(StorageError):
            self.game_storage.initialize()

        with closing(sqlite3.connect(self.database_path)) as database, database:
            version = database.execute("PRAGMA user_version").fetchone()[0]
            tables = database.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
            ).fetchall()
            database.execute("DROP VIEW game_invites")
        self.assertEqual(version, 1)
        self.assertEqual(tables, [("game_seats",), ("games",), ("sessions",)])

        self.game_storage.initialize()

        with closing(sqlite3.connect(self.database_path)) as database:
            version = database.execute("PRAGMA user_version").fetchone()[0]
        self.assertEqual(version, 2)
