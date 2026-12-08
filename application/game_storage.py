"""Persistence contract owned by the application, independent of any database."""

from abc import ABC, abstractmethod

from application.game_models import GameCreation, Session


class StorageError(Exception):
    """A persistence operation failed without exposing database details to HTTP."""


class StorageUnavailable(StorageError):
    """Storage is temporarily busy; callers may retry the complete operation."""


class GameStorage(ABC):
    @abstractmethod
    def find_session(self, token_hash: str) -> Session | None:
        """Return a stored session or None; the application decides expiration."""

    @abstractmethod
    def save_creation(self, creation: GameCreation) -> None:
        """Atomically save the game, invite, creator seat, and optional new session.

        Failure must leave all previously stored data unchanged. Implementations
        raise StorageUnavailable for contention, or StorageError otherwise.
        Raw session credentials and invite codes must never be persisted.
        """
