"""Join an invited game without HTTP or SQL dependencies."""

import hashlib

from application.game_models import GameJoin, JoinGameResult
from application.game_storage import GameStorage


class JoinGameService:
    def __init__(self, game_storage: GameStorage):
        self.game_storage = game_storage

    def execute(self, invite_code: str, player_id: str) -> JoinGameResult:
        game_join = GameJoin(
            invite_hash=hashlib.sha256(invite_code.encode("utf-8")).hexdigest(),
            player_id=player_id,
        )
        game_id = self.game_storage.redeem_invite(game_join)
        return JoinGameResult(
            game_id=game_id,
            status="ready",
            seat=2,
        )
