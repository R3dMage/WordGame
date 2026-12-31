"""Encode the board, players and bag for play_states.state_json."""

import json

from application.play_state import PlayState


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
