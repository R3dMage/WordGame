"""Exercise real HTTP handlers and game services with no browser sessions."""

from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from app import create_app
from application.create_game import CreateGameService
from application.get_game import GetGameService
from application.identity_models import PlayerIdentity
from application.join_game import JoinGameService
from application.player_identity_provider import PlayerIdentityProvider
from infrastructure.sqlite_game_storage import SqliteGameStorage
from infrastructure.system_dependencies import SystemIdentifierGenerator


class FixedPlayerProvider(PlayerIdentityProvider):
    """Represent one signed-in player for the lifetime of a test client."""

    def __init__(self, player_id):
        self.identity = PlayerIdentity(player_id)

    def resolve(self, credential):
        return self.identity

    def resolve_or_create(self, credential):
        return self.identity


class IdentityProviderIntegrationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        database_path = Path(directory.name) / "games.sqlite3"
        self.storage = SqliteGameStorage(database_path)
        self.storage.initialize()
        with closing(sqlite3.connect(database_path, autocommit=True)) as database:
            database.execute("INSERT INTO players (id) VALUES ('creator'), ('friend')")

        self.creator_client = self.client_for_player("creator")
        self.friend_client = self.client_for_player("friend")

    def client_for_player(self, player_id):
        app = create_app(
            create_game_service=CreateGameService(self.storage, SystemIdentifierGenerator()),
            join_game_service=JoinGameService(self.storage),
            get_game_service=GetGameService(self.storage),
            identity_provider=FixedPlayerProvider(player_id),
        )
        app.testing = True
        return app.test_client(use_cookies=False)

    def test_creation_needs_no_session_cookie(self):
        response = self.creator_client.post("/api/games")

        self.assertEqual(response.status_code, 201)
        self.assertNotIn("Set-Cookie", response.headers)

    def test_friend_can_join_without_a_cookie(self):
        game = self.creator_client.post("/api/games").json

        response = self.friend_client.post("/api/games/join", json={"invite_code": game["invite_code"]})

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Set-Cookie", response.headers)
        self.assertEqual(response.json["seat"], 2)

    def test_friend_can_read_their_seat_without_a_cookie(self):
        created = self.creator_client.post("/api/games")
        self.friend_client.post("/api/games/join", json={"invite_code": created.json["invite_code"]})

        response = self.friend_client.get(created.headers["Location"])

        self.assertEqual(response.json, {"game_id": created.json["game_id"], "status": "ready", "seat": 2})
