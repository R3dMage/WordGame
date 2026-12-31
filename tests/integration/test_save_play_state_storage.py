from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from application.game_models import GameCreation
from application.game_storage import StalePlayState, StorageError
from application.play_state import SavedPlayer, restore_play_state
from infrastructure.sqlite_game_storage import SqliteGameStorage


def opening_state(version=0):
    return restore_play_state(
        placements=(),
        players=(SavedPlayer(seat=1, score=0, rack_tile_ids=(10, 18, 1, 2, 3, 4, 5)),),
        bag_tile_ids=(9, 8, 6, 7, *range(11, 18), *range(19, 101)),
        current_seat=1,
        last_activity_at=1_800_000_000,
        version=version,
    )


def play_be(state):
    player = state.players_by_seat[1]
    state.board.place(player.rack.remove(10), row=7, column=7)
    state.board.place(player.rack.remove(18), row=7, column=8)
    for tile in state.bag.draw(2):
        player.rack.add(tile)
    player.score = 8
    state.current_seat = 2
    state.last_activity_at += 60


class SavePlayStateStorageTests(unittest.TestCase):
    def setUp(self):
        database_directory = TemporaryDirectory()
        self.addCleanup(database_directory.cleanup)
        self.database_path = Path(database_directory.name) / "games.sqlite3"
        self.game_storage = SqliteGameStorage(self.database_path)
        self.game_storage.initialize()
        with closing(sqlite3.connect(self.database_path, autocommit=True)) as database:
            database.execute("INSERT INTO players (id) VALUES ('creator')")
        self.game_storage.save_creation(GameCreation("game-one", "waiting", 1, "creator", "invite-one"))

    def find_saved_row(self, game_id="game-one"):
        with closing(sqlite3.connect(self.database_path)) as database:
            database.row_factory = sqlite3.Row
            return database.execute("""
                SELECT game_id, state_json, current_seat, last_activity_at, version
                FROM play_states WHERE game_id = ?
            """, (game_id,)).fetchone()

    def saved_row(self, game_id="game-one"):
        row = self.find_saved_row(game_id)
        if row is None:
            self.fail(f"Expected a saved position for {game_id}.")
        return row

    def test_first_save_records_the_whole_position_at_version_one(self):
        state = opening_state()

        version = self.game_storage.save_play_state("game-one", state)

        row = self.saved_row()
        self.assertEqual(state.version, 0)
        self.assertEqual(version, 1)
        self.assertEqual(row["version"], 1)
        self.assertEqual(row["current_seat"], 1)
        self.assertEqual(row["last_activity_at"], 1_800_000_000)
        self.assertEqual(json.loads(row["state_json"]), {
            "board": [],
            "players": [{"seat": 1, "score": 0, "rack": [10, 18, 1, 2, 3, 4, 5]}],
            "bag": [9, 8, 6, 7, *range(11, 18), *range(19, 101)],
        })

    def test_update_changes_the_whole_position_only_for_the_selected_game(self):
        self.game_storage.save_creation(GameCreation("game-two", "waiting", 1, "creator", "invite-two"))
        self.game_storage.save_play_state("game-two", opening_state())
        other_game = self.saved_row("game-two")
        state = opening_state()
        state.version = self.game_storage.save_play_state("game-one", state)
        play_be(state)

        version = self.game_storage.save_play_state("game-one", state)

        row = self.saved_row()
        self.assertEqual(version, 2)
        self.assertEqual(row["version"], 2)
        self.assertEqual(row["current_seat"], 2)
        self.assertEqual(row["last_activity_at"], 1_800_000_060)
        self.assertEqual(json.loads(row["state_json"]), {
            "board": [
                {"row": 7, "column": 7, "tile_id": 10},
                {"row": 7, "column": 8, "tile_id": 18},
            ],
            "players": [{"seat": 1, "score": 8, "rack": [1, 2, 3, 4, 5, 9, 8]}],
            "bag": [6, 7, *range(11, 18), *range(19, 101)],
        })
        self.assertEqual(self.saved_row("game-two"), other_game)

    def test_each_successful_save_increments_the_version_once(self):
        state = opening_state()

        for expected_version in (1, 2, 3, 4, 5):
            returned_version = self.game_storage.save_play_state("game-one", state)
            row = self.saved_row()
            self.assertEqual(returned_version, expected_version)
            self.assertEqual(row["version"], expected_version)
            state.version = returned_version

    def test_version_zero_cannot_overwrite_an_existing_position(self):
        state = opening_state()
        play_be(state)
        self.game_storage.save_play_state("game-one", state)
        original_row = self.saved_row()

        with self.assertRaises(StalePlayState):
            self.game_storage.save_play_state("game-one", opening_state())

        self.assertEqual(self.saved_row(), original_row)

    def test_only_the_first_of_two_saves_from_the_same_version_succeeds(self):
        opening_version = self.game_storage.save_play_state("game-one", opening_state())

        # Two tabs start from the same position. One plays BE and the other passes.
        move_state = opening_state(version=opening_version)
        play_be(move_state)
        pass_state = opening_state(version=opening_version)
        pass_state.current_seat = 2  # The second player's turn is next.
        pass_state.last_activity_at += 10

        saved_version = self.game_storage.save_play_state("game-one", move_state)
        row_after_move = self.saved_row()
        self.assertEqual(saved_version, 2)
        self.assertEqual(row_after_move["version"], 2)

        # The pass still expects version 1, so the entire saved move must survive.
        with self.assertRaises(StalePlayState):
            self.game_storage.save_play_state("game-one", pass_state)

        self.assertEqual(self.saved_row(), row_after_move)

    def test_update_cannot_create_a_missing_position(self):
        state = opening_state(version=1)

        with self.assertRaises(StalePlayState):
            self.game_storage.save_play_state("game-one", state)

        self.assertIsNone(self.find_saved_row())

    def test_failure_after_update_rolls_back_the_entire_row(self):
        state = opening_state()
        state.version = self.game_storage.save_play_state("game-one", state)
        before = self.saved_row()
        play_be(state)
        # FAIL leaves the update pending so the transaction must roll it back.
        with closing(sqlite3.connect(self.database_path)) as database, database:
            database.execute("""
                CREATE TRIGGER fail_save AFTER UPDATE ON play_states
                BEGIN SELECT RAISE(FAIL, 'controlled play state failure'); END
            """)

        with self.assertRaises(StorageError):
            self.game_storage.save_play_state("game-one", state)

        self.assertEqual(self.saved_row(), before)
