"""Recognize existing sessions without generating credentials or saving data."""

import hashlib

from application.game_models import Session, SessionRejection
from application.game_storage import GameStorage


MAX_SESSION_TOKEN_LENGTH = 128


class SessionLookup:
    def __init__(self, game_storage: GameStorage):
        self.game_storage = game_storage

    def get_session(self, session_token: str | None, now: int) -> Session | SessionRejection:
        """Return an unexpired session or a fixed internal rejection reason.

        The caller supplies the operation's time so recognition and any
        replacement preparation can use the same instant.
        """
        if session_token is None:
            return SessionRejection("missing_session")
        if not session_token or len(session_token) > MAX_SESSION_TOKEN_LENGTH:
            return SessionRejection("invalid_session")

        supplied_hash = hashlib.sha256(session_token.encode("utf-8")).hexdigest()
        stored_session = self.game_storage.find_session(supplied_hash)
        if stored_session is None:
            return SessionRejection("unknown_session")
        if stored_session.expires_at <= now:
            return SessionRejection("expired_session")
        return stored_session
