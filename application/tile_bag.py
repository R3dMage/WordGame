"""The shuffled supply of tiles for one game."""

from random import Random, SystemRandom

from application.english_tiles import ENGLISH_TILES_BY_ID
from application.tile_models import Tile


class TileBag:
    def __init__(self, random_source: Random | None = None):
        self._tiles = list(ENGLISH_TILES_BY_ID.values())

        if random_source is None:
            random_source = SystemRandom()
        random_source.shuffle(self._tiles)

    @property
    def remaining_count(self) -> int:
        return len(self._tiles)

    def draw(self, count: int) -> list[Tile]:
        """Remove up to count tiles, returning only what is left if the bag runs low."""
        if count < 0:
            raise ValueError("Cannot draw a negative number of tiles.")

        drawn_tiles = []
        for _ in range(count):
            if not self._tiles:
                break
            drawn_tiles.append(self._tiles.pop())
        return drawn_tiles
