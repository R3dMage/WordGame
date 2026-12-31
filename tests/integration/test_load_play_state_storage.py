from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from application.game_models import GameCreation, GameJoin, Session
from application.game_storage import StorageError
from application.play_state import SavedPlacement, SavedPlayer, restore_play_state
from infrastructure.sqlite_game_storage import SqliteGameStorage


class LoadPlayStateStorageTests(unittest.TestCase):
    def setUp(self):
        database_directory = TemporaryDirectory()
        self.addCleanup(database_directory.cleanup)
        self.database_path = Path(database_directory.name) / "games.sqlite3"
        self.game_storage = SqliteGameStorage(self.database_path)
        self.game_storage.initialize()

    def test_load_ready_game_returns_saved_play_state(self):
        # Arrange
        game_id = self.create_ready_game()
        saved_state = create_two_player_play_state()
        # Saving returns the new version and leaves the in-memory state unchanged.
        saved_state.version = self.game_storage.save_play_state(game_id, saved_state)

        # Act
        loaded_state = self.game_storage.load_play_state(game_id)

        # Assert
        self.assert_play_states_equal(saved_state, loaded_state)

    def test_load_waiting_game_returns_saved_play_state(self):
        # Arrange
        game_id = self.create_waiting_game()
        saved_state = create_play_state_for_creator_only()
        saved_state.version = self.game_storage.save_play_state(game_id, saved_state)

        # Act
        loaded_state = self.game_storage.load_play_state(game_id)

        # Assert
        self.assert_play_states_equal(saved_state, loaded_state)

    def test_reopening_database_preserves_tile_draw_order(self):
        # Arrange
        game_id = self.create_ready_game()
        saved_state = create_two_player_play_state()
        self.game_storage.save_play_state(game_id, saved_state)
        expected_tile_ids = [42, 7, 100]  # The first three tiles in the saved bag.

        # Act
        reopened_storage = self.reopen_database()
        loaded_state = reopened_storage.load_play_state(game_id)
        drawn_tiles = loaded_state.bag.draw(3)

        # Assert
        self.assertEqual([tile.tile_id for tile in drawn_tiles], expected_tile_ids)

    def test_reopening_database_keeps_two_games_separate(self):
        # Arrange
        ready_game_id = self.create_ready_game("ready-game")
        ready_state = create_two_player_play_state()
        ready_state.version = self.game_storage.save_play_state(ready_game_id, ready_state)

        waiting_game_id = self.create_waiting_game("waiting-game")
        waiting_state = create_play_state_for_creator_only()
        waiting_state.version = self.game_storage.save_play_state(waiting_game_id, waiting_state)

        # Act
        reopened_storage = self.reopen_database()
        loaded_ready_state = reopened_storage.load_play_state(ready_game_id)
        loaded_waiting_state = reopened_storage.load_play_state(waiting_game_id)

        # Assert
        self.assert_play_states_equal(ready_state, loaded_ready_state)
        self.assert_play_states_equal(waiting_state, loaded_waiting_state)

    def test_load_ready_game_without_saved_play_state_returns_none(self):
        # Arrange
        game_id = self.create_ready_game()

        # Act
        loaded_state = self.game_storage.load_play_state(game_id)

        # Assert
        self.assertIsNone(loaded_state)

    def test_load_waiting_game_without_saved_play_state_returns_none(self):
        # Arrange
        game_id = self.create_waiting_game()

        # Act
        loaded_state = self.game_storage.load_play_state(game_id)

        # Assert
        self.assertIsNone(loaded_state)

    def test_load_does_not_create_a_play_state(self):
        # Arrange
        game_id = self.create_ready_game()

        # Act
        self.game_storage.load_play_state(game_id)

        # Assert
        self.assertIsNone(self.read_play_state_row(game_id))

    def test_load_does_not_change_saved_play_state(self):
        # Arrange
        game_id = self.create_ready_game()
        self.game_storage.save_play_state(game_id, create_two_player_play_state())
        saved_row = self.read_play_state_row(game_id)

        # Act
        self.game_storage.load_play_state(game_id)

        # Assert
        self.assertEqual(self.read_play_state_row(game_id), saved_row)

    def create_waiting_game(self, game_id="game-one"):
        creator_session = Session(f"creator-{game_id}", 1_800_003_600)
        self.game_storage.save_creation(GameCreation(
            game_id=game_id,
            status="waiting",
            seat=1,
            session_hash=creator_session.token_hash,
            new_session=creator_session,
            invite_hash=f"invite-{game_id}",
        ))
        return game_id

    def create_ready_game(self, game_id="game-one"):
        self.create_waiting_game(game_id)
        joining_session = Session(f"joining-{game_id}", 1_800_003_600)
        self.game_storage.redeem_invite(GameJoin(
            invite_hash=f"invite-{game_id}",
            session_hash=joining_session.token_hash,
            new_session=joining_session,
        ))
        return game_id

    def reopen_database(self):
        reopened_storage = SqliteGameStorage(self.database_path)
        reopened_storage.initialize()
        return reopened_storage

    def read_play_state_row(self, game_id):
        """Check the saved data directly, without calling the method under test."""
        with closing(sqlite3.connect(self.database_path)) as database:
            return database.execute("""
                SELECT state_json, current_seat, last_activity_at, version
                FROM play_states WHERE game_id = ?
            """, (game_id,)).fetchone()

    def insert_play_state_row(
        self, game_id, *, state_json=None, current_seat=1, last_activity_at=1_800_000_000, version=1,
    ):
        """Write a row directly so a test can supply one invalid value."""
        if state_json is None:
            state_json = creator_play_state_json()
        with closing(sqlite3.connect(self.database_path)) as database, database:
            database.execute("""
                INSERT INTO play_states (game_id, state_json, current_seat, last_activity_at, version)
                VALUES (?, ?, ?, ?, ?)
            """, (game_id, state_json, current_seat, last_activity_at, version))

    def assert_play_states_equal(self, expected, actual):
        self.assertIsNotNone(actual)
        self.assertEqual(actual.current_seat, expected.current_seat)
        self.assertEqual(actual.last_activity_at, expected.last_activity_at)
        self.assertEqual(actual.version, expected.version)
        self.assertEqual(actual.bag.remaining_tiles, expected.bag.remaining_tiles)

        self.assertEqual(actual.players_by_seat.keys(), expected.players_by_seat.keys())
        for seat, expected_player in expected.players_by_seat.items():
            actual_player = actual.players_by_seat[seat]
            self.assertEqual(actual_player.score, expected_player.score)
            self.assertEqual(actual_player.rack.tiles, expected_player.rack.tiles)

        for row in range(expected.board.SIZE):
            for column in range(expected.board.SIZE):
                self.assertEqual(actual.board.tile_at(row, column), expected.board.tile_at(row, column))


def creator_play_state_json():
    return json.dumps({
        "board": [],
        "players": [{"seat": 1, "score": 0, "rack": []}],
        "bag": list(range(1, 101)),
    })


def create_two_player_play_state():
    """Build a PlayState in memory after the second player extends BE to BET."""
    return restore_play_state(
        placements=(
            SavedPlacement(row=7, column=7, tile_id=10),
            SavedPlacement(row=7, column=8, tile_id=18),
            SavedPlacement(row=7, column=9, tile_id=81),
        ),
        players=(
            SavedPlayer(seat=1, score=8, rack_tile_ids=(19, 3, 14, 35, 51, 73, 83)),
            SavedPlayer(seat=2, score=5, rack_tile_ids=(21, 12, 54, 99, 5, 62, 78)),
        ),
        # The bag contains every tile left after filling the board and both racks, next draw first.
        bag_tile_ids=(
            42, 7, 100, 1, 2, 4, 6, 8, 9, 11, 13, 15, 16, 17,
            20, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34,
            36, 37, 38, 39, 40, 41, 43, 44, 45, 46, 47, 48, 49, 50,
            52, 53, 55, 56, 57, 58, 59, 60, 61, 63, 64, 65, 66, 67,
            68, 69, 70, 71, 72, 74, 75, 76, 77, 79, 80, 82, 84, 85,
            86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98,
        ),
        current_seat=1,
        last_activity_at=1_800_000_000,
        version=0,
    )


def create_play_state_for_creator_only():
    """The creator played BE. Seat 2 is next even though nobody has joined yet."""
    return restore_play_state(
        placements=(
            SavedPlacement(row=7, column=7, tile_id=10),
            SavedPlacement(row=7, column=8, tile_id=18),
        ),
        players=(SavedPlayer(seat=1, score=8, rack_tile_ids=(1, 2, 3, 4, 5, 9, 8)),),
        bag_tile_ids=(6, 7, *range(11, 18), *range(19, 101)),
        current_seat=2,
        last_activity_at=1_799_999_900,
        version=0,
    )
