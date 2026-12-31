"""Recognize existing sessions without generating credentials or saving data."""

import hashlib

from application.identity_models import IdentityRejection, PlayerSession
from application.identity_storage import IdentityStorage


MAX_SESSION_TOKEN_LENGTH = 128


class SessionLookup:
    def __init__(self, identity_storage: IdentityStorage):
        self.identity_storage = identity_storage

    def get_session(self, session_token: str | None, now: int) -> PlayerSession | IdentityRejection:
        """Check expiry using the same instant as any replacement session."""
        if session_token is None:
            return IdentityRejection("missing_session")
        if not session_token or len(session_token) > MAX_SESSION_TOKEN_LENGTH:
            return IdentityRejection("invalid_session")

        supplied_hash = hashlib.sha256(session_token.encode("utf-8")).hexdigest()
        stored_session = self.identity_storage.find_session(supplied_hash)
        if stored_session is None:
            return IdentityRejection("unknown_session")
        if stored_session.expires_at <= now:
            return IdentityRejection("expired_session")
        return stored_session
