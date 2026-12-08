"""Explicit contracts for environmental values used during game creation."""

from abc import ABC, abstractmethod


class Clock(ABC):
    @abstractmethod
    def now(self) -> int:
        """Return the current Unix timestamp in whole seconds."""


class IdentifierGenerator(ABC):
    @abstractmethod
    def new_game_id(self) -> str:
        """Return a unique public game identifier."""

    @abstractmethod
    def new_session_token(self) -> str:
        """Return an unguessable private session credential."""

    @abstractmethod
    def new_invite_code(self) -> str:
        """Return an unguessable private game invitation code."""
