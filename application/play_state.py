"""Reconstruct a playable game from its saved tile IDs and turn information."""

from dataclasses import dataclass

from application.english_tiles import ENGLISH_TILES_BY_ID
from application.game_board import GameBoard
from application.player_rack import PlayerRack
from application.tile_bag import TileBag
from application.tile_models import Tile


@dataclass(frozen=True, kw_only=True)
class SavedPlacement:
    row: int
    column: int
    tile_id: int


@dataclass(frozen=True, kw_only=True)
class SavedPlayer:
    seat: int
    score: int
    rack_tile_ids: tuple[int, ...]


@dataclass(kw_only=True)
class PlayerState:
    rack: PlayerRack
    score: int


@dataclass(kw_only=True)
class PlayState:
    board: GameBoard
    players_by_seat: dict[int, PlayerState]
    bag: TileBag
    current_seat: int
    last_activity_at: int
    version: int


def restore_play_state(
    *,
    placements: tuple[SavedPlacement, ...],
    players: tuple[SavedPlayer, ...],
    bag_tile_ids: tuple[int, ...],
    current_seat: int,
    last_activity_at: int,
    version: int,
) -> PlayState:
    """Restore a game from typed inputs, with the next draw first in bag_tile_ids.

    Report invalid seats, placements, racks and tile accounting as ValueError.
    """
    # Seat 2 can be next to play before the second player has joined.
    _validate_seat(current_seat)

    # Each claim removes one ID from this game's copy, leaving the shared tiles intact.
    unclaimed_tiles = dict(ENGLISH_TILES_BY_ID)

    def claim_tile(tile_id: int) -> Tile:
        # A dictionary lookup alone would accept True or 1.0 as tile 1.
        if type(tile_id) is not int or tile_id not in ENGLISH_TILES_BY_ID:
            raise ValueError(f"Unknown tile ID {tile_id!r}.")
        if tile_id not in unclaimed_tiles:
            raise ValueError(f"Duplicate tile ID {tile_id}.")
        return unclaimed_tiles.pop(tile_id)

    board = GameBoard()
    for placement in placements:
        if type(placement.row) is not int or type(placement.column) is not int:
            raise ValueError("Board coordinates must be integers.")
        tile = claim_tile(placement.tile_id)
        try:
            board.place(tile, row=placement.row, column=placement.column)
        except RuntimeError as error:
            raise ValueError(str(error)) from error

    players_by_seat: dict[int, PlayerState] = {}
    for player in players:
        _validate_seat(player.seat)
        if player.seat in players_by_seat:
            raise ValueError(f"Duplicate seat {player.seat}.")

        rack = PlayerRack()
        for tile_id in player.rack_tile_ids:
            tile = claim_tile(tile_id)
            try:
                rack.add(tile)
            except RuntimeError as error:
                raise ValueError(str(error)) from error
        players_by_seat[player.seat] = PlayerState(rack=rack, score=player.score)

    if 1 not in players_by_seat:
        raise ValueError("The creator must occupy seat 1.")

    bag_tiles = tuple(claim_tile(tile_id) for tile_id in bag_tile_ids)
    if unclaimed_tiles:
        raise ValueError(f"Missing tile IDs {sorted(unclaimed_tiles)}.")

    return PlayState(
        board=board,
        players_by_seat=players_by_seat,
        bag=TileBag(bag_tiles),
        current_seat=current_seat,
        last_activity_at=last_activity_at,
        version=version,
    )


def _validate_seat(seat: int) -> None:
    if type(seat) is not int or seat not in (1, 2):
        raise ValueError(f"Invalid seat {seat!r}.")
