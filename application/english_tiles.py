"""The shared English tile set, indexed by the IDs used in saved games."""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from application.tile_models import Tile


@dataclass(frozen=True)
class _TileDefinition:
    letter: str | None
    first_id: int
    copies: int
    points: int


_TILE_DEFINITIONS = (
    _TileDefinition(letter="A", first_id=1, copies=9, points=1),
    _TileDefinition(letter="B", first_id=10, copies=2, points=3),
    _TileDefinition(letter="C", first_id=12, copies=2, points=3),
    _TileDefinition(letter="D", first_id=14, copies=4, points=2),
    _TileDefinition(letter="E", first_id=18, copies=12, points=1),
    _TileDefinition(letter="F", first_id=30, copies=2, points=4),
    _TileDefinition(letter="G", first_id=32, copies=3, points=2),
    _TileDefinition(letter="H", first_id=35, copies=2, points=4),
    _TileDefinition(letter="I", first_id=37, copies=9, points=1),
    _TileDefinition(letter="J", first_id=46, copies=1, points=8),
    _TileDefinition(letter="K", first_id=47, copies=1, points=5),
    _TileDefinition(letter="L", first_id=48, copies=4, points=1),
    _TileDefinition(letter="M", first_id=52, copies=2, points=3),
    _TileDefinition(letter="N", first_id=54, copies=6, points=1),
    _TileDefinition(letter="O", first_id=60, copies=8, points=1),
    _TileDefinition(letter="P", first_id=68, copies=2, points=3),
    _TileDefinition(letter="Q", first_id=70, copies=1, points=10),
    _TileDefinition(letter="R", first_id=71, copies=6, points=1),
    _TileDefinition(letter="S", first_id=77, copies=4, points=1),
    _TileDefinition(letter="T", first_id=81, copies=6, points=1),
    _TileDefinition(letter="U", first_id=87, copies=4, points=1),
    _TileDefinition(letter="V", first_id=91, copies=2, points=4),
    _TileDefinition(letter="W", first_id=93, copies=2, points=4),
    _TileDefinition(letter="X", first_id=95, copies=1, points=8),
    _TileDefinition(letter="Y", first_id=96, copies=2, points=4),
    _TileDefinition(letter="Z", first_id=98, copies=1, points=10),
    _TileDefinition(letter=None, first_id=99, copies=2, points=0),
)


def _build_tiles_by_id() -> dict[int, Tile]:
    tiles_by_id = {}
    for definition in _TILE_DEFINITIONS:
        for offset in range(definition.copies):
            tile_id = definition.first_id + offset
            tiles_by_id[tile_id] = Tile(
                tile_id=tile_id,
                letter=definition.letter,
                points=definition.points,
            )
    return tiles_by_id


ENGLISH_TILES_BY_ID: Mapping[int, Tile] = MappingProxyType(_build_tiles_by_id())
