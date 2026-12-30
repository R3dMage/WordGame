from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from application.game_models import GameCreation, GameJoin, GameLookupResult, Session
from application.game_storage import StorageError, StorageUnavailable
from infrastructure.sqlite_game_storage import SqliteGameStorage


INSERT_PLAY_STATE = """
    INSERT INTO play_states (game_id, state_json, current_seat, last_activity_at, version)
    VALUES (?, ?, ?, ?, ?)
"""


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
            invites = database.execute("SELECT invite_hash, game_id FROM game_invites").fetchall()
            play_states = database.execute("SELECT game_id FROM play_states").fetchall()
        self.assertEqual(sessions, [("session-hash", 1_700_003_600)])
        self.assertEqual(games, [("game-one", "waiting")])
        self.assertEqual(seats, [("game-one", 1, "session-hash")])
        self.assertEqual(invites, [("invite-hash", "game-one")])
        self.assertEqual(play_states, [])

    def test_waiting_game_can_record_seat_two_as_next_before_anyone_joins(self):
        self.game_storage.save_creation(self.creation)
        play_state = ("game-one", '{"board":[]}', 2, 1_700_000_000, 1)

        with closing(sqlite3.connect(self.database_path)) as database:
            database.execute("PRAGMA foreign_keys = ON")
            with database:
                database.execute(INSERT_PLAY_STATE, play_state)

            stored_state = database.execute("""
                SELECT game_id, state_json, current_seat, last_activity_at, version
                FROM play_states
            """).fetchone()
        self.assertEqual(stored_state, play_state)

    def test_schema_allows_a_third_seat_and_its_turn(self):
        self.game_storage.save_creation(self.creation)
        self.game_storage.redeem_invite(GameJoin(
            "invite-hash", "second-hash", Session("second-hash", 1_700_003_600),
        ))

        # Only the application limits games to two players.
        with closing(sqlite3.connect(self.database_path)) as database:
            database.execute("PRAGMA foreign_keys = ON")
            with database:
                database.execute(
                    "INSERT INTO sessions (token_hash, expires_at) VALUES (?, ?)",
                    ("third-hash", 1_700_003_600),
                )
                database.execute(
                    "INSERT INTO game_seats (game_id, seat, session_hash) VALUES (?, ?, ?)",
                    ("game-one", 3, "third-hash"),
                )
                database.execute(INSERT_PLAY_STATE, ("game-one", "{}", 3, 1_700_000_000, 1))

            seats = database.execute("SELECT seat FROM game_seats ORDER BY seat").fetchall()
            current_seat = database.execute("SELECT current_seat FROM play_states").fetchone()[0]
        self.assertEqual(seats, [(1,), (2,), (3,)])
        self.assertEqual(current_seat, 3)

    def test_seat_numbers_must_be_positive_integers(self):
        self.game_storage.save_creation(self.creation)
        with closing(sqlite3.connect(self.database_path)) as database:
            database.execute("PRAGMA foreign_keys = ON")
            for seat in (None, -1, 0, 1.5, "three"):
                with self.subTest(column="game_seats.seat", seat=seat):
                    with self.assertRaises(sqlite3.IntegrityError), database:
                        database.execute("UPDATE game_seats SET seat = ?", (seat,))
                with self.subTest(column="play_states.current_seat", seat=seat):
                    with self.assertRaises(sqlite3.IntegrityError), database:
                        database.execute(INSERT_PLAY_STATE, ("game-one", "{}", seat, 1_700_000_000, 1))

    def test_play_state_rejects_a_second_row_for_the_same_game(self):
        self.game_storage.save_creation(self.creation)
        with closing(sqlite3.connect(self.database_path)) as database:
            database.execute("PRAGMA foreign_keys = ON")
            with database:
                database.execute(INSERT_PLAY_STATE, ("game-one", "{}", 1, 1_700_000_000, 1))

            with self.assertRaises(sqlite3.IntegrityError), database:
                database.execute(INSERT_PLAY_STATE, ("game-one", '{"board":[]}', 2, 1_700_000_100, 2))

    def test_play_state_requires_an_existing_game(self):
        with closing(sqlite3.connect(self.database_path)) as database:
            database.execute("PRAGMA foreign_keys = ON")
            with self.assertRaises(sqlite3.IntegrityError), database:
                database.execute(INSERT_PLAY_STATE, ("missing-game", "{}", 1, 1_700_000_000, 1))

    def test_play_state_rejects_null_fields(self):
        self.game_storage.save_creation(self.creation)
        invalid_states = [
            ("null game", (None, "{}", 1, 1_700_000_000, 1)),
            ("null JSON", ("game-one", None, 1, 1_700_000_000, 1)),
            ("null activity time", ("game-one", "{}", 1, None, 1)),
            ("null version", ("game-one", "{}", 1, 1_700_000_000, None)),
        ]
        with closing(sqlite3.connect(self.database_path)) as database:
            database.execute("PRAGMA foreign_keys = ON")
            for reason, play_state in invalid_states:
                with self.subTest(reason=reason):
                    with self.assertRaises(sqlite3.IntegrityError), database:
                        database.execute(INSERT_PLAY_STATE, play_state)

    def test_reopening_storage_preserves_session_game_seat_and_invite(self):
        self.game_storage.save_creation(self.creation)
        reopened_storage = SqliteGameStorage(self.database_path)
        reopened_storage.initialize()

        stored_session = reopened_storage.find_session("session-hash")
        stored_game = reopened_storage.find_game_for_session("game-one", "session-hash")

        self.assertEqual(stored_session, self.new_session)
        self.assertEqual(stored_game, GameLookupResult("game-one", "waiting", 1))
        with closing(sqlite3.connect(self.database_path)) as database:
            invites = database.execute("SELECT invite_hash, game_id FROM game_invites").fetchall()
        self.assertEqual(invites, [("invite-hash", "game-one")])

    def test_initialization_leaves_an_existing_schema_untouched(self):
        existing_path = self.database_path.with_name("existing.sqlite3")
        with closing(sqlite3.connect(existing_path)) as database:
            database.execute("CREATE TABLE notes (text TEXT)")
        before_startup = existing_path.read_bytes()

        SqliteGameStorage(existing_path).initialize()

        self.assertEqual(existing_path.read_bytes(), before_startup)

    def test_manual_reset_creates_a_fresh_usable_database_on_restart(self):
        self.game_storage.save_creation(self.creation)
        self.database_path.unlink()

        reopened_storage = SqliteGameStorage(self.database_path)
        reopened_storage.initialize()

        self.assertIsNone(reopened_storage.find_session("session-hash"))
        reopened_storage.save_creation(self.creation)
        self.assertEqual(reopened_storage.find_session("session-hash"), self.new_session)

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
