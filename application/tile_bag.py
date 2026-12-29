"""The shuffled supply of tiles for one game."""

from dataclasses import dataclass
from random import Random, SystemRandom

from application.tile_models import Tile


@dataclass(frozen=True)
class _TileDefinition:
    letter: str | None
    copies: int
    points: int


ENGLISH_TILES = (
    _TileDefinition(letter="A", copies=9, points=1),
    _TileDefinition(letter="B", copies=2, points=3),
    _TileDefinition(letter="C", copies=2, points=3),
    _TileDefinition(letter="D", copies=4, points=2),
    _TileDefinition(letter="E", copies=12, points=1),
    _TileDefinition(letter="F", copies=2, points=4),
    _TileDefinition(letter="G", copies=3, points=2),
    _TileDefinition(letter="H", copies=2, points=4),
    _TileDefinition(letter="I", copies=9, points=1),
    _TileDefinition(letter="J", copies=1, points=8),
    _TileDefinition(letter="K", copies=1, points=5),
    _TileDefinition(letter="L", copies=4, points=1),
    _TileDefinition(letter="M", copies=2, points=3),
    _TileDefinition(letter="N", copies=6, points=1),
    _TileDefinition(letter="O", copies=8, points=1),
    _TileDefinition(letter="P", copies=2, points=3),
    _TileDefinition(letter="Q", copies=1, points=10),
    _TileDefinition(letter="R", copies=6, points=1),
    _TileDefinition(letter="S", copies=4, points=1),
    _TileDefinition(letter="T", copies=6, points=1),
    _TileDefinition(letter="U", copies=4, points=1),
    _TileDefinition(letter="V", copies=2, points=4),
    _TileDefinition(letter="W", copies=2, points=4),
    _TileDefinition(letter="X", copies=1, points=8),
    _TileDefinition(letter="Y", copies=2, points=4),
    _TileDefinition(letter="Z", copies=1, points=10),
    _TileDefinition(letter=None, copies=2, points=0),
)


class TileBag:
    def __init__(self, random_source: Random | None = None):
        self._tiles: list[Tile] = []
        next_tile_id = 1
        for definition in ENGLISH_TILES:
            for _ in range(definition.copies):
                tile = Tile(
                    tile_id=next_tile_id,
                    letter=definition.letter,
                    points=definition.points,
                )
                self._tiles.append(tile)
                next_tile_id += 1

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
