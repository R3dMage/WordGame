"""Tiles shared by the bag, racks, and board."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Tile:
    """A tile's ID is stable within its tile set. A blank has no printed letter."""

    tile_id: int
    letter: str | None
    points: int
