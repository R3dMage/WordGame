import json
import unittest

from application.play_state import SavedPlacement, SavedPlayer, restore_play_state
from infrastructure.play_state_json_adapter import PlayStateJsonAdapter


class PlayStateJsonAdapterTests(unittest.TestCase):
    def test_encode_preserves_positions_seats_and_tile_order_without_drawing(self):
        # IDs 1 through 7 all print the same letter but identify different tiles.
        state = restore_play_state(
            placements=(
                SavedPlacement(row=0, column=14, tile_id=2),
                SavedPlacement(row=7, column=8, tile_id=1),
            ),
            players=(
                SavedPlayer(seat=1, score=8, rack_tile_ids=(5, 3, 4)),
                SavedPlayer(seat=2, score=3, rack_tile_ids=(7, 6)),
            ),
            bag_tile_ids=tuple(range(100, 7, -1)),
            current_seat=2,
            last_activity_at=1_800_000_000,
            version=4,
        )
        remaining_tiles = state.bag.remaining_tiles

        saved = json.loads(PlayStateJsonAdapter.encode(state))

        self.assertEqual(saved, {
            "board": [
                {"row": 0, "column": 14, "tile_id": 2},
                {"row": 7, "column": 8, "tile_id": 1},
            ],
            "players": [
                {"seat": 1, "score": 8, "rack": [5, 3, 4]},
                {"seat": 2, "score": 3, "rack": [7, 6]},
            ],
            "bag": list(range(100, 7, -1)),
        })
        self.assertEqual(state.bag.remaining_tiles, remaining_tiles)
