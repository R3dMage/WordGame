"""Persistence contract owned by the application, independent of any database."""

from abc import ABC, abstractmethod

from application.game_models import GameCreation, GameJoin, GameLookupResult, Session
from application.play_state import PlayState


class StorageError(Exception):
    """A persistence operation failed without exposing database details to HTTP."""


class StorageUnavailable(StorageError):
    """Storage is temporarily busy; callers may retry the complete operation."""


class InviteUnavailable(Exception):
    """The invitation does not identify a waiting game with an available seat."""


class AlreadyInGame(Exception):
    """The caller already occupies a seat in the invited game."""


class StalePlayState(Exception):
    """The saved game no longer matches the version the caller started from."""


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

    @abstractmethod
    def load_play_state(self, game_id: str) -> PlayState | None:
        """Return the validated position or None if no position has been saved.

        Reading never deals tiles or changes stored data, even for a ready game.
        Raise StorageUnavailable for contention or StorageError for an invalid
        saved position or other storage failure.
        """

    @abstractmethod
    def save_play_state(self, game_id: str, state: PlayState) -> int:
        """Save the whole position atomically and return its committed version.

        Pass state.version = 0 for the first save, which returns 1. Each
        update requires the current version and increments it once. Storage
        leaves the input unchanged. To keep using the same object, assign
        state.version = storage.save_play_state(game_id, state).

        Raise StalePlayState if a first save would overwrite an existing row
        or an update finds no matching version. Raise StorageUnavailable for
        contention or StorageError for other failures. All failures leave the
        previous row untouched.
        """
