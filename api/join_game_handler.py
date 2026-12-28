"""Validate an invitation and join the game as the identified player."""

import re

from flask import Response, jsonify, request
from flask.views import MethodView
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge

from api.errors import error_response, storage_error_response
from api.session_cookie import SESSION_COOKIE_NAME, set_cookie_on_response
from application.game_storage import AlreadyInGame, InviteUnavailable, StorageError
from application.identity_models import IdentityRejection
from application.join_game import JoinGameService
from application.player_identity_provider import PlayerIdentityProvider


JOIN_REQUEST_MAX_BYTES = 8 * 1024


class JoinGameHttpHandler(MethodView):
    def __init__(
        self,
        join_game_service: JoinGameService,
        identity_provider: PlayerIdentityProvider,
        secure_cookies: bool,
    ):
        self.join_game_service = join_game_service
        self.identity_provider = identity_provider
        self.secure_cookies = secure_cookies

    def post(self) -> Response:
        invite_code = self._read_invite_code()
        if isinstance(invite_code, Response):
            return invite_code

        session_token = request.cookies.get(SESSION_COOKIE_NAME)
        try:
            identity = self.identity_provider.resolve_or_create(session_token)
        except StorageError as error:
            return storage_error_response(error, "Player identification failed")

        if isinstance(identity, IdentityRejection):
            return error_response("GA-002", "Player access denied.", 403)

        response = self._join_game_response(invite_code, identity.player_id)
        if identity.new_cookie is not None:
            set_cookie_on_response(response, identity.new_cookie, self.secure_cookies)
        return response

    def _read_invite_code(self) -> str | Response:
        """Return the code or a validation error before creating any player."""
        if request.mimetype != "application/json":
            return error_response("RQ-002", "Content-Type must be application/json.", 415)
        # Read at most one extra byte so bodies sent without a length can be checked, too.
        request.max_content_length = JOIN_REQUEST_MAX_BYTES + 1
        try:
            if len(request.get_data()) > JOIN_REQUEST_MAX_BYTES:
                raise RequestEntityTooLarge()
            request_body = request.get_json()
        except RequestEntityTooLarge:
            return error_response(
                "RQ-003", f"Request body must be at most {JOIN_REQUEST_MAX_BYTES} bytes.", 413
            )
        except BadRequest:
            return error_response("RQ-001", "Provide a valid JSON object with an invite_code.", 400)
        invite_code = request_body.get("invite_code") if isinstance(request_body, dict) else None
        if not isinstance(invite_code, str) or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", invite_code) is None:
            return error_response(
                "RQ-001",
                "invite_code must contain 1-128 ASCII letters, digits, underscores, or hyphens.",
                400,
            )
        return invite_code

    def _join_game_response(self, invite_code: str, player_id: str) -> Response:
        try:
            game = self.join_game_service.execute(invite_code, player_id)
        except InviteUnavailable:
            return error_response("GI-001", "This invitation is unavailable.", 404)
        except AlreadyInGame:
            return error_response("GI-002", "You already have a seat in this game.", 409)
        except StorageError as error:
            return storage_error_response(error, "Game joining failed")

        return jsonify(game_id=game.game_id, status=game.status, seat=game.seat)
