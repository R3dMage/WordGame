"""Read a game for an existing member without HTTP or SQL dependencies."""

from application.game_models import GetGameResult
from application.game_storage import GameStorage


class GameUnavailable(Exception):
    """An access rejection whose fixed reason is for internal diagnostics only."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


class GetGameService:
    def __init__(self, game_storage: GameStorage):
        self.game_storage = game_storage

    def execute(self, game_id: str, player_id: str) -> GetGameResult:
        game_lookup = self.game_storage.find_game_for_player(game_id, player_id)
        if game_lookup is None:
            raise GameUnavailable("missing_game")
        if game_lookup.seat is None:
            raise GameUnavailable("not_in_game")
        return GetGameResult(game_lookup.game_id, game_lookup.status, game_lookup.seat)
