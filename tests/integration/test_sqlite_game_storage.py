from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from application.game_models import GameCreation
from application.game_storage import StorageError, StorageUnavailable
from application.identity_models import Player, PlayerSession
from infrastructure.sqlite_game_storage import SqliteGameStorage, UnsupportedSchemaError


class DatabaseInitializationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database_path = Path(directory.name) / "data" / "games.sqlite3"
        self.storage = SqliteGameStorage(self.database_path)

    def test_first_start_creates_the_five_tables(self):
        self.storage.initialize()

        with closing(sqlite3.connect(self.database_path)) as database:
            tables = database.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
            version = database.execute("PRAGMA user_version").fetchone()[0]
        self.assertCountEqual(tables, [
            ("players",), ("sessions",), ("games",), ("game_seats",), ("game_invites",),
        ])
        self.assertEqual(version, 3)

    def test_restart_preserves_existing_data(self):
        self.storage.initialize()
        self.storage.save_player_and_session(Player("creator"), PlayerSession("creator", "hash", 100))
        self.storage.save_creation(GameCreation("game", "waiting", 1, "creator", "invite-hash"))
        before = self.database_path.read_bytes()

        self.storage.initialize()

        self.assertEqual(self.database_path.read_bytes(), before)

    def test_incompatible_database_is_left_untouched(self):
        self.database_path.parent.mkdir()
        for version in (1, 2, 4):
            with self.subTest(version=version):
                with closing(sqlite3.connect(self.database_path, autocommit=True)) as database:
                    database.execute(f"PRAGMA user_version = {version}")
                    database.execute("CREATE TABLE IF NOT EXISTS existing_data (id INTEGER)")
                    database.execute("INSERT INTO existing_data VALUES (1)")
                before = self.database_path.read_bytes()

                with self.assertRaises(UnsupportedSchemaError):
                    self.storage.initialize()

                self.assertEqual(self.database_path.read_bytes(), before)


class SqliteIdentityStorageTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database_path = Path(directory.name) / "games.sqlite3"
        self.storage = SqliteGameStorage(self.database_path)
        self.storage.initialize()
        self.player = Player("creator")
        self.session = PlayerSession("creator", "session-hash", expires_at=100)

    def test_anonymous_player_needs_no_display_name(self):
        self.storage.save_player_and_session(self.player, self.session)

        with closing(sqlite3.connect(self.database_path)) as database:
            players = database.execute("SELECT id, display_name FROM players").fetchall()
        self.assertEqual(players, [("creator", None)])

    def test_player_can_have_a_display_name(self):
        self.storage.save_player_and_session(Player("creator", "Violet"), self.session)

        with closing(sqlite3.connect(self.database_path)) as database:
            name = database.execute("SELECT display_name FROM players WHERE id = 'creator'").fetchone()
        self.assertEqual(name, ("Violet",))

    def test_session_can_be_found_after_reopening_storage(self):
        self.storage.save_player_and_session(self.player, self.session)
        reopened = SqliteGameStorage(self.database_path)
        reopened.initialize()

        session = reopened.find_session("session-hash")

        self.assertEqual(session, self.session)

    def test_unknown_session_returns_none(self):
        session = self.storage.find_session("unknown-hash")

        self.assertIsNone(session)

    def test_session_is_required_to_belong_to_the_new_player(self):
        other_player = Player("friend")

        with self.assertRaises(ValueError):
            self.storage.save_player_and_session(other_player, self.session)

        self.assertIsNone(self.storage.find_session("session-hash"))

    def test_duplicate_session_hash_rolls_back_the_new_player(self):
        self.storage.save_player_and_session(self.player, self.session)
        duplicate = PlayerSession("friend", "session-hash", expires_at=200)

        with self.assertRaises(StorageError):
            self.storage.save_player_and_session(Player("friend"), duplicate)

        with closing(sqlite3.connect(self.database_path)) as database:
            players = database.execute("SELECT id FROM players").fetchall()
        self.assertEqual(players, [("creator",)])
        self.assertEqual(self.storage.find_session("session-hash"), self.session)

    def test_lookup_reports_a_storage_error_if_the_table_is_missing(self):
        with closing(sqlite3.connect(self.database_path)) as database:
            database.execute("DROP TABLE sessions")

        with self.assertRaises(StorageError) as error:
            self.storage.find_session("session-hash")

        self.assertIsInstance(error.exception.__cause__, sqlite3.Error)


class SqliteGameStorageTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database_path = Path(directory.name) / "games.sqlite3"
        self.storage = SqliteGameStorage(self.database_path, timeout_seconds=0)
        self.storage.initialize()
        self.database = sqlite3.connect(self.database_path, autocommit=True)
        self.addCleanup(self.database.close)
        self.database.execute("PRAGMA foreign_keys = ON")
        self.storage.save_player_and_session(Player("creator"), PlayerSession("creator", "session-hash", 100))
        self.creation = GameCreation("game", "waiting", 1, "creator", "invite-hash")

    def test_creation_saves_a_waiting_game_with_one_seat_and_one_invite(self):
        self.storage.save_creation(self.creation)

        games = self.database.execute("SELECT id, status FROM games").fetchall()
        seats = self.database.execute("SELECT game_id, seat, player_id FROM game_seats").fetchall()
        invites = self.database.execute("SELECT game_id, invite_hash FROM game_invites").fetchall()
        self.assertEqual(games, [("game", "waiting")])
        self.assertEqual(seats, [("game", 1, "creator")])
        self.assertEqual(invites, [("game", "invite-hash")])

    def test_one_player_can_own_seats_in_multiple_games(self):
        self.storage.save_creation(self.creation)
        second_game = GameCreation("other-game", "waiting", 1, "creator", "other-invite")

        self.storage.save_creation(second_game)

        seats = self.database.execute("SELECT game_id, seat, player_id FROM game_seats")
        self.assertCountEqual(seats, [("game", 1, "creator"), ("other-game", 1, "creator")])

    def test_deleting_a_session_leaves_the_players_seat_intact(self):
        self.storage.save_creation(self.creation)

        self.database.execute("DELETE FROM sessions")

        self.assertEqual(self.storage.find_game_for_player("game", "creator").seat, 1)

    def test_database_rejects_two_seats_for_the_same_player(self):
        self.storage.save_creation(self.creation)

        with self.assertRaises(sqlite3.IntegrityError):
            self.database.execute("INSERT INTO game_seats VALUES ('game', 2, 'creator')")

    def test_missing_creator_rolls_back_game_creation(self):
        invalid_game = GameCreation("game", "waiting", 1, "missing-player", "invite-hash")
        before = self.database_path.read_bytes()

        with self.assertRaises(StorageError):
            self.storage.save_creation(invalid_game)

        self.assertEqual(self.database_path.read_bytes(), before)

    def test_duplicate_invite_rolls_back_game_and_seat(self):
        self.storage.save_creation(self.creation)
        duplicate = GameCreation("other-game", "waiting", 1, "creator", "invite-hash")
        before = self.database_path.read_bytes()

        with self.assertRaises(StorageError):
            self.storage.save_creation(duplicate)

        self.assertEqual(self.database_path.read_bytes(), before)

    def test_game_creation_can_be_retried_with_a_fresh_invite(self):
        self.storage.save_creation(self.creation)
        duplicate = GameCreation("other-game", "waiting", 1, "creator", "invite-hash")
        with self.assertRaises(StorageError):
            self.storage.save_creation(duplicate)
        retry = GameCreation("other-game", "waiting", 1, "creator", "fresh-invite")

        self.storage.save_creation(retry)

        self.assertEqual(self.storage.find_game_for_player("other-game", "creator").seat, 1)

    def test_invalid_invites_are_rejected_by_the_database(self):
        self.storage.save_creation(self.creation)
        self.database.execute("INSERT INTO games VALUES ('other-game', 'waiting')")
        invalid_invites = [
            ("invite-hash", "other-game"),
            ("other-hash", "game"),
            ("other-hash", "missing-game"),
            (None, "other-game"),
            ("other-hash", None),
        ]

        for invite_hash, game_id in invalid_invites:
            with self.subTest(invite_hash=invite_hash, game_id=game_id):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.database.execute(
                        "INSERT INTO game_invites (invite_hash, game_id) VALUES (?, ?)",
                        (invite_hash, game_id),
                    )

    def test_busy_database_reports_retryable_failure(self):
        with closing(sqlite3.connect(self.database_path)) as database:
            database.execute("BEGIN IMMEDIATE")

            with self.assertRaises(StorageUnavailable):
                self.storage.save_creation(self.creation)
