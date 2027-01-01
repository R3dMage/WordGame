"""Recognize and renew browser sessions and establish anonymous players."""

import hashlib

from application.creation_dependencies import Clock, IdentifierGenerator
from application.identity_models import (
    IdentityRejection, NewSessionCookie, Player, PlayerIdentity, PlayerSession,
)
from application.identity_storage import IdentityStorage
from application.player_identity_provider import PlayerIdentityProvider
from application.session_lookup import SessionLookup


DEFAULT_SESSION_LIFETIME_SECONDS = 90 * 24 * 60 * 60
DEFAULT_RENEWAL_INTERVAL_SECONDS = 0


class AnonymousPlayerIdentityProvider(PlayerIdentityProvider):
    def __init__(
        self,
        identity_storage: IdentityStorage,
        clock: Clock,
        identifier_generator: IdentifierGenerator,
        session_lifetime_seconds: int = DEFAULT_SESSION_LIFETIME_SECONDS,
        renewal_interval_seconds: int = DEFAULT_RENEWAL_INTERVAL_SECONDS,
    ):
        if session_lifetime_seconds <= 0:
            raise ValueError("session_lifetime_seconds must be positive")
        if renewal_interval_seconds < 0:
            raise ValueError("renewal_interval_seconds cannot be negative")
        self.identity_storage = identity_storage
        self.session_lookup = SessionLookup(identity_storage)
        self.clock = clock
        self.identifier_generator = identifier_generator
        self.session_lifetime_seconds = session_lifetime_seconds
        self.renewal_interval_seconds = renewal_interval_seconds

    def resolve(self, credential: str | None) -> PlayerIdentity | IdentityRejection:
        session = self.session_lookup.get_session(credential, self.clock.now())
        if isinstance(session, IdentityRejection):
            return session
        return PlayerIdentity(session.player_id)

    def resolve_or_create(self, credential: str | None) -> PlayerIdentity:
        now = self.clock.now()
        session = self.session_lookup.get_session(credential, now)
        if isinstance(session, PlayerSession):
            return PlayerIdentity(session.player_id)

        return self._create_player(now)

    def renew_session(self, credential: str) -> NewSessionCookie | None:
        """Call after qualifying activity. Return a cookie only if renewal succeeded."""
        now = self.clock.now()
        session = self.session_lookup.get_session(credential, now)
        if isinstance(session, IdentityRejection) or not self._should_renew(session, now):
            return None

        expires_at = now + self.session_lifetime_seconds
        if not self.identity_storage.update_session_expiry(session, expires_at):
            return None
        return NewSessionCookie(credential, self.session_lifetime_seconds)

    def _should_renew(self, session: PlayerSession, now: int) -> bool:
        # This assumes the configured lifetime is the one used to set this expiry.
        last_renewal = session.expires_at - self.session_lifetime_seconds
        return now - last_renewal >= self.renewal_interval_seconds

    def _create_player(self, now: int) -> PlayerIdentity:
        player = Player(self.identifier_generator.new_player_id())
        token = self.identifier_generator.new_session_token()
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        session = PlayerSession(
            player_id=player.id,
            token_hash=token_hash,
            expires_at=now + self.session_lifetime_seconds,
        )
        self.identity_storage.save_player_and_session(player, session)

        cookie = NewSessionCookie(token, self.session_lifetime_seconds)
        return PlayerIdentity(player.id, cookie)
