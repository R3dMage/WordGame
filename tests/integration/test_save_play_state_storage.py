from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from application.game_models import GameCreation, Session
from application.game_storage import StalePlayState, StorageError
from application.play_state import SavedPlayer, restore_play_state
from infrastructure.sqlite_game_storage import SqliteGameStorage


def opening_state():
    return restore_play_state(
        placements=(),
        players=(SavedPlayer(seat=1, score=0, rack_tile_ids=(10, 18, 1, 2, 3, 4, 5)),),
        bag_tile_ids=(9, 8, 6, 7, *range(11, 18), *range(19, 101)),
        current_seat=1,
        last_activity_at=1_800_000_000,
        version=0,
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
        self.game_storage.save_creation(GameCreation(
            "game-one", "waiting", 1, "creator-hash", Session("creator-hash", 1_800_003_600), "invite-one",
        ))

    def saved_row(self, game_id="game-one"):
        with closing(sqlite3.connect(self.database_path)) as database:
            database.row_factory = sqlite3.Row
            return database.execute("""
                SELECT game_id, state_json, current_seat, last_activity_at, version
                FROM play_states WHERE game_id = ?
            """, (game_id,)).fetchone()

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
        self.game_storage.save_creation(GameCreation(
            "game-two", "waiting", 1, "creator-hash", None, "invite-two",
        ))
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

    def test_each_save_advances_once_and_stale_retries_leave_the_whole_row_untouched(self):
        state = opening_state()
        for expected_version in range(1, 5):
            state.version = self.game_storage.save_play_state("game-one", state)
            self.assertEqual(state.version, expected_version)

        play_be(state)
        state.version = self.game_storage.save_play_state("game-one", state)
        before = self.saved_row()
        self.assertEqual(before["version"], 5)

        # Retry both the original insert and an update based on version 4.
        for old_version in (0, 4):
            with self.subTest(old_version=old_version):
                stale_state = opening_state()
                stale_state.version = old_version
                with self.assertRaises(StalePlayState):
                    self.game_storage.save_play_state("game-one", stale_state)
                self.assertEqual(self.saved_row(), before)

    def test_update_cannot_create_a_missing_position(self):
        state = opening_state()
        state.version = 1

        with self.assertRaises(StalePlayState):
            self.game_storage.save_play_state("game-one", state)

        self.assertIsNone(self.saved_row())

    def test_competing_saves_from_the_same_version_keep_only_the_winning_move(self):
        move_state = opening_state()
        move_state.version = self.game_storage.save_play_state("game-one", move_state)
        play_be(move_state)
        pass_state = opening_state()
        pass_state.version = move_state.version
        pass_state.current_seat = 2
        pass_state.last_activity_at += 10
        states = [move_state, pass_state]
        start_barrier = Barrier(2)

        def save(state):
            start_barrier.wait(timeout=5)
            try:
                return self.game_storage.save_play_state("game-one", state)
            except StalePlayState:
                return None

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(save, states))

        self.assertCountEqual(results, [2, None])
        winner = states[results.index(2)]
        row = self.saved_row()
        self.assertEqual(row["version"], 2)
        self.assertEqual(row["current_seat"], winner.current_seat)
        self.assertEqual(row["last_activity_at"], winner.last_activity_at)
        player = json.loads(row["state_json"])["players"][0]
        self.assertEqual(player["score"], winner.players_by_seat[1].score)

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
