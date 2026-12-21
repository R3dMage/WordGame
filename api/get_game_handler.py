"""Translate a game retrieval request and application outcomes into HTTP."""

from flask import current_app, jsonify, request
from flask.views import MethodView

from api.errors import error_response
from application.game_storage import StorageError, StorageUnavailable
from application.get_game import GameUnavailable, GetGameService


class GetGameHttpHandler(MethodView):
    def __init__(self, get_game_service: GetGameService):
        self.get_game_service = get_game_service

    def get(self, game_id: str):
        session_token = request.cookies.get("wordgame_session")
        try:
            game_result = self.get_game_service.execute(game_id, session_token)
        except GameUnavailable as access_error:
            current_app.logger.warning("Game retrieval rejected: %s", access_error.reason)
            return error_response("GA-001", "This game is unavailable.", 404)
        except StorageUnavailable:
            busy_response = error_response(
                "ST-001", "Storage is temporarily busy. Please retry shortly.", 503
            )
            busy_response.headers["Retry-After"] = "1"
            return busy_response
        except StorageError:
            current_app.logger.exception("Game retrieval failed")
            return error_response("ST-002", "Unable to complete the operation.", 500)

        return jsonify(game_id=game_result.game_id, status=game_result.status, seat=game_result.seat)
