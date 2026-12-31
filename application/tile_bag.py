"""The ordered supply of tiles for one game."""

from collections import deque
from random import Random, SystemRandom

from application.english_tiles import ENGLISH_TILES_BY_ID
from application.tile_models import Tile


class TileBag:
    def __init__(self, tiles_in_draw_order: tuple[Tile, ...]):
        self._tiles = deque(tiles_in_draw_order)

    @property
    def remaining_count(self) -> int:
        return len(self._tiles)

    @property
    def remaining_tiles(self) -> tuple[Tile, ...]:
        """Return a read-only snapshot with the next tile to draw first."""
        return tuple(self._tiles)

    def draw(self, count: int) -> list[Tile]:
        """Remove up to count tiles, returning only what is left if the bag runs low."""
        if count < 0:
            raise ValueError("Cannot draw a negative number of tiles.")

        drawn_tiles = []
        for _ in range(count):
            if not self._tiles:
                break
            drawn_tiles.append(self._tiles.popleft())
        return drawn_tiles


def create_shuffled_bag(random_source: Random | None = None) -> TileBag:
    """Create a new bag with one of each English tile."""
    tiles = list(ENGLISH_TILES_BY_ID.values())
    if random_source is None:
        random_source = SystemRandom()
    random_source.shuffle(tiles)

    return TileBag(tuple(tiles))
