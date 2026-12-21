"""Create a waiting game and its creator's seat without HTTP or SQL dependencies."""

import hashlib

from application.creation_dependencies import Clock, IdentifierGenerator
from application.game_models import CreateGameResult, GameCreation
from application.game_storage import GameStorage
from application.session_identity import DEFAULT_SESSION_LIFETIME_SECONDS, SessionIdentityResolver
from application.session_lookup import SessionLookup


class CreateGameService:
    def __init__(
        self,
        game_storage: GameStorage,
        clock: Clock,
        identifier_generator: IdentifierGenerator,
        session_lookup: SessionLookup,
        session_lifetime_seconds: int = DEFAULT_SESSION_LIFETIME_SECONDS,
    ):
        self.game_storage = game_storage
        self.identifier_generator = identifier_generator
        self.session_resolver = SessionIdentityResolver(
            session_lookup, clock, identifier_generator, session_lifetime_seconds
        )

    def execute(self, session_token: str | None) -> CreateGameResult:
        session_identity = self.session_resolver.resolve(session_token)
        invite_code = self.identifier_generator.new_invite_code()
        invite_hash = hashlib.sha256(invite_code.encode("utf-8")).hexdigest()
        creation = GameCreation(
            game_id=self.identifier_generator.new_game_id(),
            status="waiting",
            seat=1,
            session_hash=session_identity.session_hash,
            new_session=session_identity.new_session,
            invite_hash=invite_hash,
        )
        self.game_storage.save_creation(creation)
        return CreateGameResult(
            game_id=creation.game_id,
            status=creation.status,
            seat=creation.seat,
            session_token=session_identity.session_token,
            session_max_age=session_identity.session_max_age,
            invite_code=invite_code,
        )
