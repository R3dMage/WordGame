"""Read a game for an existing member without HTTP or SQL dependencies."""

from application.creation_dependencies import Clock
from application.game_models import GetGameResult, SessionRejection
from application.game_storage import GameStorage
from application.session_lookup import SessionLookup


class GameUnavailable(Exception):
    """An access rejection whose fixed reason is for internal diagnostics only."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


class GetGameService:
    def __init__(self, game_storage: GameStorage, session_lookup: SessionLookup, clock: Clock):
        self.game_storage = game_storage
        self.session_lookup = session_lookup
        self.clock = clock

    def execute(self, game_id: str, session_token: str | None) -> GetGameResult:
        session_result = self.session_lookup.get_session(session_token, self.clock.now())
        if isinstance(session_result, SessionRejection):
            raise GameUnavailable(session_result.reason)

        game_lookup = self.game_storage.find_game_for_session(game_id, session_result.token_hash)
        if game_lookup is None:
            raise GameUnavailable("missing_game")
        if game_lookup.seat is None:
            raise GameUnavailable("not_in_game")
        return GetGameResult(game_lookup.game_id, game_lookup.status, game_lookup.seat)
