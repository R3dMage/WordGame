from http.cookies import SimpleCookie
import unittest
from unittest.mock import Mock

from app import create_app
from application.create_game import CreateGameService
from application.game_models import CreateGameResult
from application.game_storage import StorageError, StorageUnavailable
from application.get_game import GetGameService
from application.identity_models import IdentityRejection, NewSessionCookie, PlayerIdentity
from application.join_game import JoinGameService
from application.player_identity_provider import PlayerIdentityProvider


class CreateGameApiTests(unittest.TestCase):
    def setUp(self):
        self.identity_provider = Mock(spec_set=PlayerIdentityProvider)
        self.identity_provider.resolve_or_create.return_value = PlayerIdentity("creator")
        self.create_service = Mock(spec_set=CreateGameService)
        self.create_service.execute.return_value = CreateGameResult("game", "waiting", 1, "invite")
        self.join_service = Mock(spec_set=JoinGameService)
        self.get_service = Mock(spec_set=GetGameService)
        self.app = create_app(self.create_service, self.join_service, self.get_service, self.identity_provider)
        self.app.testing = True
        self.creator_client = self.app.test_client()

    def test_creation_returns_a_waiting_game_and_private_invite(self):
        response = self.creator_client.post("/api/games")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json, {
            "game_id": "game", "status": "waiting", "seat": 1, "invite_code": "invite",
        })
        self.assertEqual(response.headers["Location"], "/api/games/game")
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_creator_is_chosen_by_the_identity_provider(self):
        self.creator_client.set_cookie("wordgame_session", "existing-token")

        self.creator_client.post("/api/games", json={"player_id": "someone-else"})

        self.identity_provider.resolve_or_create.assert_called_once_with("existing-token")
        self.create_service.execute.assert_called_once_with("creator")
        self.get_service.execute.assert_not_called()
        self.join_service.execute.assert_not_called()

    def test_existing_session_keeps_its_cookie(self):
        self.creator_client.set_cookie("wordgame_session", "existing-token")

        response = self.creator_client.post("/api/games")

        self.assertNotIn("Set-Cookie", response.headers)

    def test_new_cookie_uses_provider_token_and_lifetime(self):
        cookie = NewSessionCookie("new-token", 3600)
        self.identity_provider.resolve_or_create.return_value = PlayerIdentity("creator", cookie)

        response = self.creator_client.post("/api/games")

        cookies = SimpleCookie(response.headers["Set-Cookie"])
        self.assertEqual(cookies["wordgame_session"].value, "new-token")
        self.assertEqual(cookies["wordgame_session"]["max-age"], "3600")

    def test_session_cookie_is_secure_and_host_only_by_default(self):
        cookie = NewSessionCookie("new-token", 3600)
        self.identity_provider.resolve_or_create.return_value = PlayerIdentity("creator", cookie)

        self.creator_client.post("/api/games", base_url="https://localhost")

        saved_cookie = self.creator_client.get_cookie("wordgame_session")
        self.assertTrue(saved_cookie.secure)
        self.assertTrue(saved_cookie.http_only)
        self.assertEqual(saved_cookie.same_site, "Lax")
        self.assertTrue(saved_cookie.origin_only)

    def test_local_http_can_disable_secure_cookie(self):
        cookie = NewSessionCookie("new-token", 3600)
        self.identity_provider.resolve_or_create.return_value = PlayerIdentity("creator", cookie)
        local_app = create_app(
            self.create_service, self.join_service, self.get_service, self.identity_provider,
            secure_cookies=False,
        )
        local_client = local_app.test_client()

        local_client.post("/api/games")

        self.assertFalse(local_client.get_cookie("wordgame_session").secure)

    def test_identity_rejection_stops_creation(self):
        self.identity_provider.resolve_or_create.return_value = IdentityRejection("denied")

        response = self.creator_client.post("/api/games")

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json["errorCode"], "GA-002")
        self.assertNotIn("Set-Cookie", response.headers)
        self.create_service.execute.assert_not_called()

    def test_identity_storage_failure_stops_creation(self):
        self.identity_provider.resolve_or_create.side_effect = StorageUnavailable

        response = self.creator_client.post("/api/games")

        self.assertEqual(response.status_code, 503)
        self.assertNotIn("Set-Cookie", response.headers)
        self.create_service.execute.assert_not_called()

    def test_game_failure_keeps_the_saved_session(self):
        cookie = NewSessionCookie("new-token", 3600)
        self.identity_provider.resolve_or_create.return_value = PlayerIdentity("creator", cookie)
        self.create_service.execute.side_effect = StorageUnavailable

        response = self.creator_client.post("/api/games")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.creator_client.get_cookie("wordgame_session").value, "new-token")

    def test_busy_storage_asks_the_client_to_retry(self):
        self.create_service.execute.side_effect = StorageUnavailable

        response = self.creator_client.post("/api/games")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json, {
            "errorCode": "ST-001", "message": "Storage is temporarily busy. Please retry shortly.",
        })
        self.assertEqual(response.headers["Retry-After"], "1")
        self.assertNotIn("Set-Cookie", response.headers)

    def test_storage_details_stay_out_of_the_error_response(self):
        self.create_service.execute.side_effect = StorageError("private database details")

        with self.assertLogs(self.app.logger, level="ERROR") as logs:
            response = self.creator_client.post("/api/games")

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json, {"errorCode": "ST-002", "message": "Unable to complete the operation."})
        self.assertIn("Game creation failed", logs.output[0])
        self.assertNotIn("Set-Cookie", response.headers)

    def test_origin_check_precedes_identity_and_creation(self):
        for origin in ("https://other.example", "null", "http://["):
            with self.subTest(origin=origin):
                response = self.creator_client.post("/api/games", headers={"Origin": origin})

                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.json, {
                    "errorCode": "SC-001", "message": "Request origin is not allowed.",
                })
                self.identity_provider.resolve_or_create.assert_not_called()
                self.create_service.execute.assert_not_called()

    def test_rejected_requests_are_private(self):
        response = self.creator_client.post("/api/games", headers={"Origin": "https://other.example"})

        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertNotIn("Set-Cookie", response.headers)

    def test_same_origin_request_is_accepted_without_configuration(self):
        response = self.creator_client.post(
            "/api/games", headers={"Origin": "https://localhost"}, base_url="https://localhost"
        )

        self.assertEqual(response.status_code, 201)
        self.create_service.execute.assert_called_once_with("creator")

    def test_configured_public_origin_supports_https_termination_at_proxy(self):
        public_app = create_app(
            self.create_service, self.join_service, self.get_service, self.identity_provider,
            public_origin="https://wordgame.example",
        )

        response = public_app.test_client().post("/api/games", headers={"Origin": "https://wordgame.example"})

        self.assertEqual(response.status_code, 201)
        self.create_service.execute.assert_called_once_with("creator")

    def test_get_cannot_create_a_game(self):
        response = self.creator_client.get("/api/games")

        self.assertEqual(response.status_code, 405)
        self.create_service.execute.assert_not_called()
