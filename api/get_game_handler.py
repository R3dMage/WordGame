"""Read a game without creating or renewing a session."""

from flask import Response, current_app, jsonify, request
from flask.views import MethodView

from api.errors import error_response, storage_error_response
from api.session_cookie import SESSION_COOKIE_NAME
from application.game_storage import StorageError
from application.get_game import GameUnavailable, GetGameService
from application.identity_models import IdentityRejection
from application.player_identity_provider import PlayerIdentityProvider


class GetGameHttpHandler(MethodView):
    def __init__(self, get_game_service: GetGameService, identity_provider: PlayerIdentityProvider):
        self.get_game_service = get_game_service
        self.identity_provider = identity_provider

    def get(self, game_id: str) -> Response:
        session_token = request.cookies.get(SESSION_COOKIE_NAME)
        try:
            identity = self.identity_provider.resolve(session_token)
            if isinstance(identity, IdentityRejection):
                return self._unavailable_response(identity.reason)

            game = self.get_game_service.execute(game_id, identity.player_id)
        except GameUnavailable as error:
            return self._unavailable_response(error.reason)
        except StorageError as error:
            return storage_error_response(error, "Game retrieval failed")

        return jsonify(game_id=game.game_id, status=game.status, seat=game.seat)

    def _unavailable_response(self, reason: str) -> Response:
        current_app.logger.warning("Game retrieval rejected: %s", reason)
        return error_response("GA-001", "This game is unavailable.", 404)
