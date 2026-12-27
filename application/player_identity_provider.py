"""Contract for establishing a player's identity."""

from abc import ABC, abstractmethod

from application.identity_models import IdentityRejection, PlayerIdentity


class PlayerIdentityProvider(ABC):
    @abstractmethod
    def resolve(self, credential: str | None) -> PlayerIdentity | IdentityRejection:
        """Recognize an existing player without writing data or issuing a cookie."""

    @abstractmethod
    def resolve_or_create(self, credential: str | None) -> PlayerIdentity | IdentityRejection:
        """Recognize a player or create one if the provider permits it.

        A new identity is saved before returning, independently of game success.
        """
