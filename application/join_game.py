"""Join an invited game without HTTP or SQL dependencies."""

import hashlib

from application.creation_dependencies import Clock, IdentifierGenerator
from application.game_models import GameJoin, JoinGameResult
from application.game_storage import GameStorage
from application.session_identity import DEFAULT_SESSION_LIFETIME_SECONDS, SessionIdentityResolver
from application.session_lookup import SessionLookup


class JoinGameService:
    def __init__(
        self,
        game_storage: GameStorage,
        clock: Clock,
        identifier_generator: IdentifierGenerator,
        session_lookup: SessionLookup,
        session_lifetime_seconds: int = DEFAULT_SESSION_LIFETIME_SECONDS,
    ):
        self.game_storage = game_storage
        self.session_resolver = SessionIdentityResolver(
            session_lookup, clock, identifier_generator, session_lifetime_seconds
        )

    def execute(self, invite_code: str, session_token: str | None) -> JoinGameResult:
        session_identity = self.session_resolver.resolve(session_token)
        game_join = GameJoin(
            invite_hash=hashlib.sha256(invite_code.encode("utf-8")).hexdigest(),
            session_hash=session_identity.session_hash,
            new_session=session_identity.new_session,
        )
        game_id = self.game_storage.redeem_invite(game_join)
        return JoinGameResult(
            game_id=game_id,
            status="ready",
            seat=2,
            session_token=session_identity.session_token,
            session_max_age=session_identity.session_max_age,
        )
