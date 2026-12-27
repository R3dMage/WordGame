"""Data shared by identity providers, storage, and HTTP handlers."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Player:
    id: str
    display_name: str | None = None


@dataclass(frozen=True)
class PlayerSession:
    player_id: str
    token_hash: str
    expires_at: int


@dataclass(frozen=True)
class NewSessionCookie:
    """A credential for the HTTP response only. Keep its value out of logs."""

    token: str = field(repr=False)
    max_age_seconds: int


@dataclass(frozen=True)
class PlayerIdentity:
    """Only player_id is passed on to game services."""

    player_id: str
    new_cookie: NewSessionCookie | None = None


@dataclass(frozen=True)
class IdentityRejection:
    """An internal reason for denying access, without credentials."""

    reason: str
