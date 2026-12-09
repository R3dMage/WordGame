"""Validate a join request and translate application outcomes into HTTP."""

import re

from flask import current_app, jsonify, request
from flask.views import MethodView
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge

from api.errors import error_response
from api.session_cookie import set_cookie_on_response
from application.game_storage import (
    AlreadyInGame, InviteUnavailable, StorageError, StorageUnavailable,
)
from application.join_game import JoinGameService


JOIN_REQUEST_MAX_BYTES = 8 * 1024


class JoinGameHttpHandler(MethodView):
    def __init__(self, join_game_service: JoinGameService, secure_cookies: bool):
        self.join_game_service = join_game_service
        self.secure_cookies = secure_cookies

    def post(self):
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
        session_token = request.cookies.get("wordgame_session")
        try:
            join_result = self.join_game_service.execute(invite_code, session_token)
        except InviteUnavailable:
            return error_response("GI-001", "This invitation is unavailable.", 404)
        except AlreadyInGame:
            return error_response("GI-002", "You already have a seat in this game.", 409)
        except StorageUnavailable:
            busy_response = error_response(
                "ST-001", "Storage is temporarily busy. Please retry shortly.", 503
            )
            busy_response.headers["Retry-After"] = "1"
            return busy_response
        except StorageError:
            current_app.logger.exception("Game joining failed")
            return error_response("ST-002", "Unable to complete the operation.", 500)
        join_response = jsonify(
            game_id=join_result.game_id, status=join_result.status, seat=join_result.seat
        )
        set_cookie_on_response(
            join_response, join_result.session_token,
            join_result.session_max_age, self.secure_cookies,
        )
        return join_response
