"""Tiles placed on one game's board."""

from application.tile_models import Tile


class GameBoard:
    SIZE = 15

    def __init__(self):
        self._tiles_by_square: dict[tuple[int, int], Tile] = {}

    def tile_at(self, row: int, column: int) -> Tile | None:
        """Return the tile at a zero-based square, or None if it is empty."""
        valid_indices = range(self.SIZE)
        if row not in valid_indices or column not in valid_indices:
            raise RuntimeError(f"Square ({row}, {column}) is outside the board.")

        return self._tiles_by_square.get((row, column))

    def place(self, tile: Tile, row: int, column: int) -> None:
        if self.tile_at(row, column) is not None:
            raise RuntimeError(f"Square ({row}, {column}) is already occupied.")

        for placed_tile in self._tiles_by_square.values():
            if placed_tile.tile_id == tile.tile_id:
                raise RuntimeError(f"Tile {tile.tile_id} is already on the board.")

        self._tiles_by_square[(row, column)] = tile
