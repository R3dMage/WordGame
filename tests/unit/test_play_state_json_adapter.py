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

    def test_decode_places_tile_on_saved_square(self):
        # Arrange
        state_json = json.dumps({
            "board": [{"row": 0, "column": 14, "tile_id": 1}],
            "players": [{"seat": 1, "score": 0, "rack": []}],
            "bag": list(range(2, 101)),
        })

        # Act
        state = PlayStateJsonAdapter.decode(
            state_json, current_seat=1, last_activity_at=1_800_000_000, version=1,
        )

        # Assert
        self.assertEqual(state.board.tile_at(0, 14).tile_id, 1)

    def test_decode_assigns_scores_by_seat(self):
        # Arrange
        saved = play_state_with_all_tiles_in_bag()
        saved["players"] = [
            {"seat": 2, "score": 3, "rack": []},
            {"seat": 1, "score": 8, "rack": []},
        ]
        state_json = json.dumps(saved)

        # Act
        state = PlayStateJsonAdapter.decode(
            state_json, current_seat=1, last_activity_at=1_800_000_000, version=1,
        )

        # Assert
        self.assertEqual(state.players_by_seat[1].score, 8)
        self.assertEqual(state.players_by_seat[2].score, 3)

    def test_decode_assigns_racks_by_seat(self):
        # Arrange
        state_json = json.dumps({
            "board": [],
            "players": [
                {"seat": 2, "score": 0, "rack": [4, 3]},
                {"seat": 1, "score": 0, "rack": [2, 1]},
            ],
            "bag": list(range(5, 101)),
        })

        # Act
        state = PlayStateJsonAdapter.decode(
            state_json, current_seat=1, last_activity_at=1_800_000_000, version=1,
        )

        # Assert
        seat_one_rack = state.players_by_seat[1].rack
        seat_two_rack = state.players_by_seat[2].rack
        self.assertEqual([tile.tile_id for tile in seat_one_rack.tiles], [2, 1])
        self.assertEqual([tile.tile_id for tile in seat_two_rack.tiles], [4, 3])

    def test_decode_preserves_bag_order(self):
        # Arrange
        saved = play_state_with_all_tiles_in_bag()
        saved["bag"] = list(range(100, 0, -1))
        state_json = json.dumps(saved)

        # Act
        state = PlayStateJsonAdapter.decode(
            state_json, current_seat=1, last_activity_at=1_800_000_000, version=1,
        )

        # Assert
        tile_ids = [tile.tile_id for tile in state.bag.remaining_tiles]
        self.assertEqual(tile_ids, saved["bag"])

    def test_decode_rejects_duplicate_seats(self):
        # Arrange
        saved = play_state_with_all_tiles_in_bag()
        saved["players"].append({"seat": 1, "score": 8, "rack": []})
        state_json = json.dumps(saved)

        # Act and assert
        with self.assertRaisesRegex(ValueError, "Duplicate seat"):
            PlayStateJsonAdapter.decode(
                state_json, current_seat=1, last_activity_at=1_800_000_000, version=1,
            )

    def test_decode_rejects_board_stored_as_a_json_object(self):
        # Arrange
        saved = play_state_with_all_tiles_in_bag()
        saved["board"] = {}
        state_json = json.dumps(saved)

        # Act and assert
        with self.assertRaises(ValueError):
            PlayStateJsonAdapter.decode(
                state_json, current_seat=1, last_activity_at=1_800_000_000, version=1,
            )

    def test_decode_rejects_null_board_entry(self):
        # Arrange
        saved = play_state_with_all_tiles_in_bag()
        saved["board"] = [None]
        state_json = json.dumps(saved)

        # Act and assert
        with self.assertRaises(ValueError):
            PlayStateJsonAdapter.decode(
                state_json, current_seat=1, last_activity_at=1_800_000_000, version=1,
            )

    def test_decode_rejects_player_without_score(self):
        # Arrange
        saved = play_state_with_all_tiles_in_bag()
        del saved["players"][0]["score"]
        state_json = json.dumps(saved)

        # Act and assert
        with self.assertRaises(ValueError):
            PlayStateJsonAdapter.decode(
                state_json, current_seat=1, last_activity_at=1_800_000_000, version=1,
            )

    def test_decode_rejects_boolean_score(self):
        # Arrange
        saved = play_state_with_all_tiles_in_bag()
        saved["players"][0]["score"] = True
        state_json = json.dumps(saved)

        # Act and assert
        with self.assertRaises(ValueError):
            PlayStateJsonAdapter.decode(
                state_json, current_seat=1, last_activity_at=1_800_000_000, version=1,
            )

    def test_decode_rejects_score_stored_as_text(self):
        # Arrange
        saved = play_state_with_all_tiles_in_bag()
        saved["players"][0]["score"] = "8"
        state_json = json.dumps(saved)

        # Act and assert
        with self.assertRaises(ValueError):
            PlayStateJsonAdapter.decode(
                state_json, current_seat=1, last_activity_at=1_800_000_000, version=1,
            )

    def test_decode_rejects_rack_stored_as_text(self):
        # Arrange
        saved = play_state_with_all_tiles_in_bag()
        saved["players"][0]["rack"] = ""
        state_json = json.dumps(saved)

        # Act and assert
        with self.assertRaises(ValueError):
            PlayStateJsonAdapter.decode(
                state_json, current_seat=1, last_activity_at=1_800_000_000, version=1,
            )


def play_state_with_all_tiles_in_bag():
    return {
        "board": [],
        "players": [{"seat": 1, "score": 0, "rack": []}],
        "bag": list(range(1, 101)),
    }
