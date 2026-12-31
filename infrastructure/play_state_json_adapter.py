"""Map between playable game objects and the JSON stored in play_states."""

import json

from application.play_state import PlayState, SavedPlacement, SavedPlayer, restore_play_state


class PlayStateJsonAdapter:
    @staticmethod
    def encode(state: PlayState) -> str:
        board = []
        for row in range(state.board.SIZE):
            for column in range(state.board.SIZE):
                tile = state.board.tile_at(row, column)
                if tile is not None:
                    board.append({"row": row, "column": column, "tile_id": tile.tile_id})

        players = [
            {
                "seat": seat,
                "score": player.score,
                "rack": [tile.tile_id for tile in player.rack.tiles],
            }
            for seat, player in state.players_by_seat.items()
        ]
        bag = [tile.tile_id for tile in state.bag.remaining_tiles]
        return json.dumps({"board": board, "players": players, "bag": bag})

    @staticmethod
    def decode(
        state_json: str, *, current_seat: int, last_activity_at: int, version: int,
    ) -> PlayState:
        """Combine the saved JSON with the turn columns. Invalid data raises ValueError."""
        try:
            saved = json.loads(state_json)
            placements = tuple(
                SavedPlacement(row=entry["row"], column=entry["column"], tile_id=entry["tile_id"])
                for entry in _array(saved, "board")
            )
            # Keep duplicate seats visible to restore_play_state.
            players = tuple(_decode_player(entry) for entry in _array(saved, "players"))
            bag_tile_ids = tuple(_array(saved, "bag"))
        except (KeyError, TypeError, RecursionError) as error:
            raise ValueError("Invalid play state JSON structure.") from error

        return restore_play_state(
            placements=placements,
            players=players,
            bag_tile_ids=bag_tile_ids,
            current_seat=current_seat,
            last_activity_at=last_activity_at,
            version=version,
        )


def _array(record: dict, field: str) -> list:
    # Empty strings and objects would otherwise look like empty lists when iterated.
    value = record[field]
    if not isinstance(value, list):
        raise ValueError(f"Expected an array for {field}.")
    return value


def _decode_player(entry: dict) -> SavedPlayer:
    if type(entry["score"]) is not int:
        raise ValueError("Expected an integer score.")
    return SavedPlayer(
        seat=entry["seat"], score=entry["score"], rack_tile_ids=tuple(_array(entry, "rack")),
    )
