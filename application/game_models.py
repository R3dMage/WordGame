"""Data exchanged between game operations and their dependencies."""

from dataclasses import dataclass


@dataclass(frozen=True)
class GameCreation:
    game_id: str
    status: str
    seat: int
    player_id: str
    invite_hash: str


@dataclass(frozen=True)
class CreateGameResult:
    game_id: str
    status: str
    seat: int
    invite_code: str


@dataclass(frozen=True)
class GameJoin:
    invite_hash: str
    player_id: str


@dataclass(frozen=True)
class JoinGameResult:
    game_id: str
    status: str
    seat: int


@dataclass(frozen=True)
class GameLookupResult:
    """A stored game and the caller's seat, if the caller has one."""

    game_id: str
    status: str
    seat: int | None


@dataclass(frozen=True)
class GetGameResult:
    """Game information for a caller whose membership has been established."""

    game_id: str
    status: str
    seat: int
