"""Reuse a recognized browser session or prepare a replacement without saving it."""

import hashlib

from application.creation_dependencies import Clock, IdentifierGenerator
from application.game_models import Session, SessionIdentity
from application.session_lookup import SessionLookup


DEFAULT_SESSION_LIFETIME_SECONDS = 90 * 24 * 60 * 60


class SessionIdentityResolver:
    def __init__(
        self,
        session_lookup: SessionLookup,
        clock: Clock,
        identifier_generator: IdentifierGenerator,
        session_lifetime_seconds: int = DEFAULT_SESSION_LIFETIME_SECONDS,
    ):
        if session_lifetime_seconds <= 0:
            raise ValueError("session_lifetime_seconds must be positive")
        self.session_lookup = session_lookup
        self.clock = clock
        self.identifier_generator = identifier_generator
        self.session_lifetime_seconds = session_lifetime_seconds

    def resolve(self, session_token: str | None) -> SessionIdentity:
        now = self.clock.now()
        session_result = self.session_lookup.get_session(session_token, now)

        if isinstance(session_result, Session):
            return SessionIdentity(
                session_result.token_hash, None, None, self.session_lifetime_seconds
            )

        new_session_token = self.identifier_generator.new_session_token()
        session_hash = hashlib.sha256(new_session_token.encode("utf-8")).hexdigest()
        new_session = Session(session_hash, now + self.session_lifetime_seconds)
        return SessionIdentity(
            session_hash, new_session, new_session_token, self.session_lifetime_seconds
        )
