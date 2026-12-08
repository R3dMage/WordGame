"""Data exchanged between the creation operation and its dependencies."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Session:
    token_hash: str
    expires_at: int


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
    new_session_token: str | None
    session_max_age: int
    invite_code: str
