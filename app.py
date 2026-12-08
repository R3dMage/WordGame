from flask import Flask

from api.games_blueprint import create_games_blueprint
from application.create_game import CreateGameService


def create_app(create_game_service: CreateGameService, secure_cookies: bool = True,
               public_origin: str | None = None) -> Flask:
    app = Flask(__name__)
    games_blueprint = create_games_blueprint(create_game_service, secure_cookies, public_origin)
    app.register_blueprint(games_blueprint)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    return app
