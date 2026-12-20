"""Data exchanged between game operations and their dependencies."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Session:
    token_hash: str
    expires_at: int


@dataclass(frozen=True)
class SessionRejection:
    """An internal recognition failure, containing no session credential."""

    reason: str


@dataclass(frozen=True)
class SessionIdentity:
    session_hash: str
    new_session: Session | None
    session_token: str | None
    session_max_age: int


@dataclass(frozen=True)
class GameCreation:
    game_id: str
    status: str
    seat: int
    session_hash: str
    new_session: Session | None
    invite_hash: str


@dataclass(frozen=True)
class CreateGameResult:
    game_id: str
    status: str
    seat: int
    session_token: str | None
    session_max_age: int
    invite_code: str


@dataclass(frozen=True)
class GameJoin:
    invite_hash: str
    session_hash: str
    new_session: Session | None


@dataclass(frozen=True)
class JoinGameResult:
    game_id: str
    status: str
    seat: int
    session_token: str | None
    session_max_age: int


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
