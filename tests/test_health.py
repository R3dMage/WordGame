import unittest
from unittest.mock import Mock

from app import create_app
from application.create_game import CreateGameService
from application.get_game import GetGameService
from application.join_game import JoinGameService


class HealthEndpointTests(unittest.TestCase):
    def setUp(self):
        self.create_game_service_mock = Mock(spec_set=CreateGameService)
        self.join_game_service_mock = Mock(spec_set=JoinGameService)
        self.get_game_service_mock = Mock(spec_set=GetGameService)
        self.app = create_app(
            self.create_game_service_mock, self.join_game_service_mock, self.get_game_service_mock,
        )

    def test_health_returns_ok_json(self):
        health_client = self.app.test_client()

        response = health_client.get("/api/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/json")
        self.assertEqual(response.get_json(), {"status": "ok"})
