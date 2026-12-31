"""Create a waiting game and its creator's seat without HTTP or SQL dependencies."""

import hashlib

from application.creation_dependencies import IdentifierGenerator
from application.game_models import CreateGameResult, GameCreation
from application.game_storage import GameStorage


class CreateGameService:
    def __init__(self, game_storage: GameStorage, identifier_generator: IdentifierGenerator):
        self.game_storage = game_storage
        self.identifier_generator = identifier_generator

    def execute(self, player_id: str) -> CreateGameResult:
        invite_code = self.identifier_generator.new_invite_code()
        invite_hash = hashlib.sha256(invite_code.encode("utf-8")).hexdigest()
        creation = GameCreation(
            game_id=self.identifier_generator.new_game_id(),
            status="waiting",
            seat=1,
            player_id=player_id,
            invite_hash=invite_hash,
        )
        self.game_storage.save_creation(creation)
        return CreateGameResult(
            game_id=creation.game_id,
            status=creation.status,
            seat=creation.seat,
            invite_code=invite_code,
        )
