"""Recognize a browser session or prepare a replacement without saving it."""

from dataclasses import dataclass
import hashlib

from application.creation_dependencies import Clock, IdentifierGenerator
from application.game_models import Session
from application.game_storage import GameStorage


DEFAULT_SESSION_LIFETIME_SECONDS = 90 * 24 * 60 * 60
MAX_SESSION_TOKEN_LENGTH = 128


@dataclass(frozen=True)
class SessionIdentity:
    session_hash: str
    new_session: Session | None
    new_session_token: str | None
    session_max_age: int


class SessionIdentityResolver:
    def __init__(
        self,
        game_storage: GameStorage,
        clock: Clock,
        identifier_generator: IdentifierGenerator,
        session_lifetime_seconds: int = DEFAULT_SESSION_LIFETIME_SECONDS,
    ):
        if session_lifetime_seconds <= 0:
            raise ValueError("session_lifetime_seconds must be positive")
        self.game_storage = game_storage
        self.clock = clock
        self.identifier_generator = identifier_generator
        self.session_lifetime_seconds = session_lifetime_seconds

    def resolve(self, session_token: str | None) -> SessionIdentity:
        now = self.clock.now()
        stored_session = None
        if session_token and len(session_token) <= MAX_SESSION_TOKEN_LENGTH:
            supplied_hash = hashlib.sha256(session_token.encode("utf-8")).hexdigest()
            stored_session = self.game_storage.find_session(supplied_hash)

        if stored_session is not None and stored_session.expires_at > now:
            return SessionIdentity(
                stored_session.token_hash, None, None, self.session_lifetime_seconds
            )

        new_session_token = self.identifier_generator.new_session_token()
        session_hash = hashlib.sha256(new_session_token.encode("utf-8")).hexdigest()
        new_session = Session(session_hash, now + self.session_lifetime_seconds)
        return SessionIdentity(
            session_hash, new_session, new_session_token, self.session_lifetime_seconds
        )
