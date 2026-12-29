"""Tiles shared by the bag, racks, and board."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Tile:
    """Each tile has a unique ID within its bag. A blank has no printed letter."""

    tile_id: int
    letter: str | None
    points: int
