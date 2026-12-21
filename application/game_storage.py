"""Persistence contract owned by the application, independent of any database."""

from abc import ABC, abstractmethod

from application.game_models import GameCreation, GameJoin, GameLookupResult, Session


class StorageError(Exception):
    """A persistence operation failed without exposing database details to HTTP."""


class StorageUnavailable(StorageError):
    """Storage is temporarily busy; callers may retry the complete operation."""


class InviteUnavailable(Exception):
    """The invitation does not identify a waiting game with an available seat."""


class AlreadyInGame(Exception):
    """The caller already occupies a seat in the invited game."""


class GameStorage(ABC):
    @abstractmethod
    def find_session(self, token_hash: str) -> Session | None:
        """Return a stored session or None; the application decides expiration."""

    @abstractmethod
    def find_game_for_session(self, game_id: str, session_hash: str) -> GameLookupResult | None:
        """Read the game and caller's seat together, without changing stored data.

        Return None for a missing game, or a result with seat=None when the game
        exists but the caller has no seat. The application decides access.
        Raise StorageUnavailable for contention, or StorageError otherwise.
        """

    @abstractmethod
    def save_creation(self, creation: GameCreation) -> None:
        """Atomically save the game, invite, creator seat, and optional new session.

        Failure must leave all previously stored data unchanged. Implementations
        raise StorageUnavailable for contention, or StorageError otherwise.
        Raw session credentials and invite codes must never be persisted.
        """

    @abstractmethod
    def redeem_invite(self, game_join: GameJoin) -> str:
        """Return the joined game ID after committing all join changes together.

        Check invite availability and membership inside the write transaction.
        Success saves the optional new session, assigns seat two in a waiting
        game, marks that game ready, and deletes its outstanding invite.
        Raise InviteUnavailable for an unknown/used invite or unavailable game,
        or AlreadyInGame for existing membership. These expected rejections and
        any storage failure must leave all previously stored data unchanged.
        Raise StorageUnavailable for contention, or StorageError otherwise.
        """
