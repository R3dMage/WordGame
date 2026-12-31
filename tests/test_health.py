import unittest
from unittest.mock import Mock

from app import create_app
from application.create_game import CreateGameService
from application.get_game import GetGameService
from application.join_game import JoinGameService
from application.player_identity_provider import PlayerIdentityProvider


class HealthEndpointTests(unittest.TestCase):
    def test_health_returns_ok_without_identifying_a_player(self):
        identity_provider = Mock(spec_set=PlayerIdentityProvider)
        app = create_app(
            create_game_service=Mock(spec_set=CreateGameService),
            join_game_service=Mock(spec_set=JoinGameService),
            get_game_service=Mock(spec_set=GetGameService),
            identity_provider=identity_provider,
        )

        response = app.test_client().get("/api/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"status": "ok"})
        identity_provider.resolve.assert_not_called()
        identity_provider.resolve_or_create.assert_not_called()
