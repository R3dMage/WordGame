"""The tiles held by one player."""

from application.tile_models import Tile


class PlayerRack:
    CAPACITY = 7

    def __init__(self):
        self._tiles_by_id: dict[int, Tile] = {}

    @property
    def tiles(self) -> tuple[Tile, ...]:
        """Return a read-only snapshot of the tiles in the order they were added."""
        return tuple(self._tiles_by_id.values())

    def add(self, tile: Tile) -> None:
        if tile.tile_id in self._tiles_by_id:
            raise RuntimeError(f"Tile {tile.tile_id} is already on the rack.")
        if len(self._tiles_by_id) >= self.CAPACITY:
            raise RuntimeError("Cannot add a tile to a full rack.")

        self._tiles_by_id[tile.tile_id] = tile

    def remove(self, tile_id: int) -> Tile:
        if tile_id not in self._tiles_by_id:
            raise RuntimeError(f"Tile {tile_id} is not on the rack.")

        return self._tiles_by_id.pop(tile_id)
