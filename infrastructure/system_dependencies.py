"""Production implementations of the application's time and identifier contracts."""

import secrets
import time
from uuid import uuid4

from application.creation_dependencies import Clock, IdentifierGenerator


class SystemClock(Clock):
    def now(self) -> int:
        return int(time.time())


class SystemIdentifierGenerator(IdentifierGenerator):
    def new_player_id(self) -> str:
        return str(uuid4())

    def new_game_id(self) -> str:
        return str(uuid4())

    def new_session_token(self) -> str:
        return secrets.token_urlsafe(32)

    def new_invite_code(self) -> str:
        return secrets.token_urlsafe(32)
