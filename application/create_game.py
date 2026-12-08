"""Create a waiting game and its creator's seat without HTTP or SQL dependencies."""

import hashlib

from application.creation_dependencies import Clock, IdentifierGenerator
from application.game_models import CreateGameResult, GameCreation, Session
from application.game_storage import GameStorage


DEFAULT_SESSION_LIFETIME_SECONDS = 90 * 24 * 60 * 60
MAX_SESSION_TOKEN_LENGTH = 128


class CreateGameService:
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

    def execute(self, session_token: str | None) -> CreateGameResult:
        now = self.clock.now()
        stored_session = None
        if session_token and len(session_token) <= MAX_SESSION_TOKEN_LENGTH:
            supplied_hash = hashlib.sha256(session_token.encode("utf-8")).hexdigest()
            stored_session = self.game_storage.find_session(supplied_hash)

        if stored_session is not None and stored_session.expires_at > now:
            session_hash = stored_session.token_hash
            new_session_token = None
            new_session = None
        else:
            new_session_token = self.identifier_generator.new_session_token()
            session_hash = hashlib.sha256(new_session_token.encode("utf-8")).hexdigest()
            new_session = Session(session_hash, now + self.session_lifetime_seconds)
        invite_code = self.identifier_generator.new_invite_code()
        invite_hash = hashlib.sha256(invite_code.encode("utf-8")).hexdigest()
        creation = GameCreation(
            game_id=self.identifier_generator.new_game_id(),
            status="waiting",
            seat=1,
            session_hash=session_hash,
            new_session=new_session,
            invite_hash=invite_hash,
        )
        self.game_storage.save_creation(creation)
        return CreateGameResult(
            game_id=creation.game_id,
            status=creation.status,
            seat=creation.seat,
            new_session_token=new_session_token,
            session_max_age=self.session_lifetime_seconds,
            invite_code=invite_code,
        )
