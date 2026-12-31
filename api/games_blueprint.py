"""Games Blueprint registering a dedicated HTTP handler class."""

from flask import Blueprint, request

from api.errors import error_response
from application.create_game import CreateGameService
from application.get_game import GetGameService
from application.join_game import JoinGameService
from application.player_identity_provider import PlayerIdentityProvider
from api.create_game_handler import CreateGameHttpHandler
from api.get_game_handler import GetGameHttpHandler
from api.join_game_handler import JoinGameHttpHandler


def create_games_blueprint(create_game_service: CreateGameService,
                           join_game_service: JoinGameService,
                           get_game_service: GetGameService,
                           identity_provider: PlayerIdentityProvider,
                           secure_cookies: bool, public_origin: str | None) -> Blueprint:
    games_blueprint = Blueprint("games", __name__)

    @games_blueprint.before_request
    def check_origin():
        supplied_origin = request.headers.get("Origin")
        expected_origin = public_origin or request.host_url.rstrip("/")
        if supplied_origin is not None and supplied_origin != expected_origin:
            return error_response("SC-001", "Request origin is not allowed.", 403)

    @games_blueprint.after_request
    def prevent_private_response_caching(response):
        response.headers["Cache-Control"] = "no-store"
        return response

    create_game_view = CreateGameHttpHandler.as_view(
        "create_game",
        create_game_service=create_game_service,
        identity_provider=identity_provider,
        secure_cookies=secure_cookies,
    )
    games_blueprint.add_url_rule("/api/games", view_func=create_game_view)
    join_game_view = JoinGameHttpHandler.as_view(
        "join_game",
        join_game_service=join_game_service,
        identity_provider=identity_provider,
        secure_cookies=secure_cookies,
    )
    games_blueprint.add_url_rule("/api/games/join", view_func=join_game_view)
    get_game_view = GetGameHttpHandler.as_view(
        "get_game",
        get_game_service=get_game_service,
        identity_provider=identity_provider,
    )
    games_blueprint.add_url_rule("/api/games/<game_id>", view_func=get_game_view)
    return games_blueprint
