"""Create a game for the player identified by this request."""

from flask import Response, jsonify, request
from flask.views import MethodView

from api.errors import error_response, storage_error_response
from api.session_cookie import SESSION_COOKIE_NAME, set_cookie_on_response
from application.create_game import CreateGameService
from application.game_storage import StorageError
from application.identity_models import IdentityRejection
from application.player_identity_provider import PlayerIdentityProvider


class CreateGameHttpHandler(MethodView):
    def __init__(
        self,
        create_game_service: CreateGameService,
        identity_provider: PlayerIdentityProvider,
        secure_cookies: bool,
    ):
        self.create_game_service = create_game_service
        self.identity_provider = identity_provider
        self.secure_cookies = secure_cookies

    def post(self) -> Response:
        session_token = request.cookies.get(SESSION_COOKIE_NAME)
        try:
            identity = self.identity_provider.resolve_or_create(session_token)
        except StorageError as error:
            return storage_error_response(error, "Player identification failed")

        if isinstance(identity, IdentityRejection):
            return error_response("GA-002", "Player access denied.", 403)

        response = self._create_game_response(identity.player_id)
        if identity.new_cookie is not None:
            set_cookie_on_response(response, identity.new_cookie, self.secure_cookies)
        return response

    def _create_game_response(self, player_id: str) -> Response:
        try:
            game = self.create_game_service.execute(player_id)
        except StorageError as error:
            return storage_error_response(error, "Game creation failed")

        response = jsonify(game_id=game.game_id, status=game.status, seat=game.seat, invite_code=game.invite_code)
        response.status_code = 201
        response.headers["Location"] = f"/api/games/{game.game_id}"
        return response
