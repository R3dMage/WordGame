from flask import Flask

from api.games_blueprint import create_games_blueprint
from application.create_game import CreateGameService
from application.get_game import GetGameService
from application.join_game import JoinGameService
from application.player_identity_provider import PlayerIdentityProvider


def create_app(create_game_service: CreateGameService, join_game_service: JoinGameService,
               get_game_service: GetGameService,
               identity_provider: PlayerIdentityProvider,
               secure_cookies: bool = True,
               public_origin: str | None = None) -> Flask:
    app = Flask(__name__)
    games_blueprint = create_games_blueprint(
        create_game_service, join_game_service, get_game_service, identity_provider, secure_cookies, public_origin
    )
    app.register_blueprint(games_blueprint)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    return app
