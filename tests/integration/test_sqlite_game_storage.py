from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from application.game_models import GameCreation, GameJoin, GameLookupResult
from application.game_storage import StorageError, StorageUnavailable
from application.identity_models import Player, PlayerSession
from infrastructure.sqlite_game_storage import SqliteGameStorage


INSERT_PLAY_STATE = """
    INSERT INTO play_states (game_id, state_json, current_seat, last_activity_at, version)
    VALUES (?, ?, ?, ?, ?)
"""


class DatabaseInitializationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database_path = Path(directory.name) / "data" / "games.sqlite3"
        self.storage = SqliteGameStorage(self.database_path)

    def test_first_start_creates_all_tables_in_strict_mode(self):
        self.storage.initialize()

        with closing(sqlite3.connect(self.database_path)) as database:
            tables = database.execute("""
                SELECT name, strict FROM pragma_table_list
                WHERE schema = 'main' AND name NOT GLOB 'sqlite_*'
            """).fetchall()
        self.assertCountEqual(tables, [
            ("players", 1), ("sessions", 1), ("games", 1),
            ("game_seats", 1), ("game_invites", 1), ("play_states", 1),
        ])

    def test_restart_preserves_player_session_game_seat_and_invite(self):
        self.storage.initialize()
        session = PlayerSession("creator", "session-hash", 100)
        self.storage.save_player_and_session(Player("creator"), session)
        self.storage.save_creation(GameCreation("game", "waiting", 1, "creator", "invite-hash"))
        before = self.database_path.read_bytes()

        reopened_storage = SqliteGameStorage(self.database_path)
        reopened_storage.initialize()

        self.assertEqual(self.database_path.read_bytes(), before)
        self.assertEqual(reopened_storage.find_session("session-hash"), session)
        self.assertEqual(
            reopened_storage.find_game_for_player("game", "creator"),
            GameLookupResult("game", "waiting", 1),
        )
        with closing(sqlite3.connect(self.database_path)) as database:
            invites = database.execute("SELECT invite_hash, game_id FROM game_invites").fetchall()
        self.assertEqual(invites, [("invite-hash", "game")])

    def test_initialization_leaves_an_existing_schema_untouched(self):
        self.database_path.parent.mkdir()
        with closing(sqlite3.connect(self.database_path)) as database:
            database.execute("CREATE TABLE notes (text TEXT)")
        before_startup = self.database_path.read_bytes()

        self.storage.initialize()

        self.assertEqual(self.database_path.read_bytes(), before_startup)

    def test_manual_reset_creates_a_fresh_usable_database_on_restart(self):
        self.storage.initialize()
        session = PlayerSession("creator", "session-hash", 100)
        self.storage.save_player_and_session(Player("creator"), session)
        creation = GameCreation("game", "waiting", 1, "creator", "invite-hash")
        self.storage.save_creation(creation)
        self.database_path.unlink()

        reopened_storage = SqliteGameStorage(self.database_path)
        reopened_storage.initialize()

        self.assertIsNone(reopened_storage.find_session("session-hash"))
        reopened_storage.save_player_and_session(Player("creator"), session)
        reopened_storage.save_creation(creation)
        self.assertEqual(reopened_storage.find_session("session-hash"), session)
        self.assertEqual(reopened_storage.find_game_for_player("game", "creator").seat, 1)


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

    def test_renewal_extends_only_the_selected_session(self):
        # Arrange
        creator_session = PlayerSession("creator", "creator-hash", expires_at=100)
        friend_session = PlayerSession("friend", "friend-hash", expires_at=100)
        self.storage.save_player_and_session(Player("creator"), creator_session)
        self.storage.save_player_and_session(Player("friend"), friend_session)

        # Act
        self.storage.update_session_expiry(creator_session, expires_at=200)

        # Assert
        saved_creator_session = self.storage.find_session(creator_session.token_hash)
        saved_friend_session = self.storage.find_session(friend_session.token_hash)
        self.assertEqual(saved_creator_session.expires_at, 200)
        self.assertEqual(saved_friend_session.expires_at, 100)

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
        play_states = self.database.execute("SELECT game_id FROM play_states").fetchall()
        self.assertEqual(games, [("game", "waiting")])
        self.assertEqual(seats, [("game", 1, "creator")])
        self.assertEqual(invites, [("game", "invite-hash")])
        self.assertEqual(play_states, [])

    def test_waiting_game_can_record_seat_two_as_next_before_anyone_joins(self):
        self.storage.save_creation(self.creation)
        play_state = ("game", '{"board":[]}', 2, 1_700_000_000, 1)

        self.database.execute(INSERT_PLAY_STATE, play_state)

        stored_state = self.database.execute("""
            SELECT game_id, state_json, current_seat, last_activity_at, version
            FROM play_states
        """).fetchone()
        self.assertEqual(stored_state, play_state)

    def test_schema_allows_a_third_seat_and_its_turn(self):
        self.storage.save_creation(self.creation)
        self.database.execute("INSERT INTO players (id) VALUES ('second'), ('third')")
        self.storage.redeem_invite(GameJoin("invite-hash", "second"))

        # Only the application limits games to two players.
        self.database.execute("INSERT INTO game_seats (game_id, seat, player_id) VALUES ('game', 3, 'third')")
        self.database.execute(INSERT_PLAY_STATE, ("game", "{}", 3, 1_700_000_000, 1))

        seats = self.database.execute("SELECT seat FROM game_seats ORDER BY seat").fetchall()
        current_seat = self.database.execute("SELECT current_seat FROM play_states").fetchone()[0]
        self.assertEqual(seats, [(1,), (2,), (3,)])
        self.assertEqual(current_seat, 3)

    def test_seat_numbers_must_be_positive_integers(self):
        self.storage.save_creation(self.creation)

        for seat in (None, -1, 0, 1.5, "three"):
            with self.subTest(column="game_seats.seat", seat=seat):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.database.execute("UPDATE game_seats SET seat = ?", (seat,))
            with self.subTest(column="play_states.current_seat", seat=seat):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.database.execute(INSERT_PLAY_STATE, ("game", "{}", seat, 1_700_000_000, 1))

    def test_play_state_rejects_a_second_row_for_the_same_game(self):
        self.storage.save_creation(self.creation)
        self.database.execute(INSERT_PLAY_STATE, ("game", "{}", 1, 1_700_000_000, 1))

        with self.assertRaises(sqlite3.IntegrityError):
            self.database.execute(INSERT_PLAY_STATE, ("game", '{"board":[]}', 2, 1_700_000_100, 2))

    def test_play_state_requires_an_existing_game(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.database.execute(INSERT_PLAY_STATE, ("missing-game", "{}", 1, 1_700_000_000, 1))

    def test_play_state_rejects_null_fields(self):
        self.storage.save_creation(self.creation)
        invalid_states = [
            ("null game", (None, "{}", 1, 1_700_000_000, 1)),
            ("null JSON", ("game", None, 1, 1_700_000_000, 1)),
            ("null activity time", ("game", "{}", 1, None, 1)),
            ("null version", ("game", "{}", 1, 1_700_000_000, None)),
        ]

        for reason, play_state in invalid_states:
            with self.subTest(reason=reason):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.database.execute(INSERT_PLAY_STATE, play_state)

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
