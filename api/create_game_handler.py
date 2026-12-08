"""Class-based HTTP handler; dependencies are explicit constructor arguments."""

from flask import current_app, jsonify, request
from flask.views import MethodView

from application.create_game import CreateGameService
from application.game_storage import StorageError, StorageUnavailable


class CreateGameHttpHandler(MethodView):
    def __init__(self, create_game_service: CreateGameService, secure_cookies: bool):
        self.create_game_service = create_game_service
        self.secure_cookies = secure_cookies

    def post(self):
        session_token = request.cookies.get("wordgame_session")
        try:
            creation_result = self.create_game_service.execute(session_token)
        except StorageUnavailable:
            busy_response = jsonify(error="storage_busy")
            busy_response.status_code = 503
            busy_response.headers["Retry-After"] = "1"
            return busy_response
        except StorageError:
            current_app.logger.exception("Game creation failed")
            return jsonify(error="storage_failure"), 500

        creation_response = jsonify(
            game_id=creation_result.game_id,
            status=creation_result.status,
            seat=creation_result.seat,
            invite_code=creation_result.invite_code,
        )
        creation_response.status_code = 201
        creation_response.headers["Location"] = f"/api/games/{creation_result.game_id}"
        if creation_result.new_session_token is not None:
            creation_response.set_cookie(
                "wordgame_session", creation_result.new_session_token,
                max_age=creation_result.session_max_age,
                secure=self.secure_cookies,
                httponly=True,
                samesite="Lax",
                path="/",
            )
        return creation_response
