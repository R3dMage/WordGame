"""Persistence for players and their browser sessions."""

from abc import ABC, abstractmethod

from application.identity_models import Player, PlayerSession


class IdentityStorage(ABC):
    @abstractmethod
    def find_session(self, token_hash: str) -> PlayerSession | None:
        """Return the stored session, leaving expiration checks to the caller."""

    @abstractmethod
    def update_session_expiry(self, session: PlayerSession, expires_at: int) -> bool:
        """Update only this session's expiry.

        Return False if the session disappeared or its expiry changed since lookup.
        """

    @abstractmethod
    def save_player_and_session(self, player: Player, session: PlayerSession) -> None:
        """Save a new player and their first session together or neither.

        The session must belong to this player. Never store the raw token.
        """
