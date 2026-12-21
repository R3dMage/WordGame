from http.cookies import SimpleCookie
import unittest
from unittest.mock import Mock

from app import create_app
from application.create_game import CreateGameService
from application.game_models import CreateGameResult
from application.game_storage import StorageError, StorageUnavailable
from application.get_game import GetGameService
from application.join_game import JoinGameService


class CreateGameApiTests(unittest.TestCase):
    def setUp(self):
        self.create_game_service_mock = Mock(spec_set=CreateGameService)
        self.create_game_service_mock.execute.return_value = CreateGameResult(
            "created-game", "waiting", 1, "new-session-token", 3600,
            invite_code="private-invite-code",
        )
        self.join_game_service_mock = Mock(spec_set=JoinGameService)
        self.get_game_service_mock = Mock(spec_set=GetGameService)
        self.app = create_app(
            self.create_game_service_mock, self.join_game_service_mock, self.get_game_service_mock,
        )
        self.app.config["TESTING"] = True
        self.api_client = self.app.test_client()

    def test_post_returns_created_waiting_game_first_seat_and_invite(self):
        creation_response = self.api_client.post("/api/games")

        self.assertEqual(creation_response.status_code, 201)
        self.assertEqual(creation_response.get_json(), {
            "game_id": "created-game", "status": "waiting", "seat": 1,
            "invite_code": "private-invite-code",
        })
        self.assertEqual(creation_response.mimetype, "application/json")
        self.assertEqual(creation_response.headers["Location"], "/api/games/created-game")
        self.assertEqual(creation_response.headers["Cache-Control"], "no-store")
        self.create_game_service_mock.execute.assert_called_once_with(None)
        self.get_game_service_mock.execute.assert_not_called()

    def test_new_session_cookie_is_secure_by_default(self):
        creation_response = self.api_client.post("/api/games", base_url="https://localhost")

        response_cookies = SimpleCookie()
        response_cookies.load(creation_response.headers["Set-Cookie"])
        session_cookie = response_cookies["wordgame_session"]
        self.assertEqual(session_cookie.value, "new-session-token")
        self.assertTrue(session_cookie["secure"])
        self.assertTrue(session_cookie["httponly"])
        self.assertEqual(session_cookie["samesite"], "Lax")
        self.assertEqual(session_cookie["path"], "/")
        self.assertEqual(session_cookie["domain"], "")
        self.assertEqual(session_cookie["max-age"], "3600")

    def test_local_http_can_explicitly_disable_secure_cookie(self):
        local_app = create_app(
            self.create_game_service_mock, self.join_game_service_mock, self.get_game_service_mock,
            secure_cookies=False,
        )
        local_api_client = local_app.test_client()

        creation_response = local_api_client.post("/api/games")

        response_cookies = SimpleCookie()
        response_cookies.load(creation_response.headers["Set-Cookie"])
        self.assertFalse(response_cookies["wordgame_session"]["secure"])

    def test_existing_cookie_is_forwarded_to_the_service(self):
        self.api_client.set_cookie("wordgame_session", "existing-token")

        self.api_client.post("/api/games")

        self.create_game_service_mock.execute.assert_called_once_with("existing-token")

    def test_reused_session_does_not_replace_cookie(self):
        self.create_game_service_mock.execute.return_value = CreateGameResult(
            "created-game", "waiting", 1, None, 3600, invite_code="another-invite-code",
        )

        creation_response = self.api_client.post("/api/games")

        self.assertEqual(creation_response.status_code, 201)
        self.assertNotIn("Set-Cookie", creation_response.headers)
        self.assertEqual(creation_response.get_json()["invite_code"], "another-invite-code")

    def test_busy_storage_returns_retryable_response_without_cookie(self):
        self.create_game_service_mock.execute.side_effect = StorageUnavailable("busy")

        creation_response = self.api_client.post("/api/games")

        self.assertEqual(creation_response.status_code, 503)
        self.assertEqual(creation_response.get_json(), {
            "errorCode": "ST-001", "message": "Storage is temporarily busy. Please retry shortly.",
        })
        self.assertEqual(creation_response.headers["Retry-After"], "1")
        self.assertEqual(creation_response.headers["Cache-Control"], "no-store")
        self.assertNotIn("Set-Cookie", creation_response.headers)

    def test_storage_failure_is_logged_and_returns_generic_json(self):
        self.create_game_service_mock.execute.side_effect = StorageError("private database details")

        with self.assertLogs(self.app.logger, level="ERROR") as captured_logs:
            creation_response = self.api_client.post("/api/games")

        self.assertEqual(creation_response.status_code, 500)
        self.assertEqual(creation_response.get_json(), {
            "errorCode": "ST-002", "message": "Unable to complete the operation.",
        })
        self.assertEqual(creation_response.headers["Cache-Control"], "no-store")
        self.assertNotIn("Set-Cookie", creation_response.headers)
        self.assertIn("Game creation failed", captured_logs.output[0])
        self.assertNotIn("private database details", creation_response.get_data(as_text=True))

    def test_cross_origin_request_is_rejected_before_service_call(self):
        creation_response = self.api_client.post(
            "/api/games", headers={"Origin": "https://other.example"}
        )

        self.assertEqual(creation_response.status_code, 403)
        self.assertEqual(creation_response.get_json(), {
            "errorCode": "SC-001", "message": "Request origin is not allowed.",
        })
        self.assertEqual(creation_response.headers["Cache-Control"], "no-store")
        self.assertNotIn("Set-Cookie", creation_response.headers)
        self.create_game_service_mock.execute.assert_not_called()

    def test_null_origin_is_rejected(self):
        creation_response = self.api_client.post("/api/games", headers={"Origin": "null"})

        self.assertEqual(creation_response.status_code, 403)
        self.create_game_service_mock.execute.assert_not_called()

    def test_malformed_origin_is_rejected(self):
        creation_response = self.api_client.post("/api/games", headers={"Origin": "http://["})

        self.assertEqual(creation_response.status_code, 403)
        self.create_game_service_mock.execute.assert_not_called()

    def test_same_origin_request_is_accepted_without_configuration(self):
        creation_response = self.api_client.post(
            "/api/games", headers={"Origin": "https://localhost"}, base_url="https://localhost"
        )

        self.assertEqual(creation_response.status_code, 201)
        self.create_game_service_mock.execute.assert_called_once_with(None)

    def test_configured_public_origin_supports_https_termination_at_proxy(self):
        public_app = create_app(
            self.create_game_service_mock, self.join_game_service_mock, self.get_game_service_mock,
            public_origin="https://wordgame.example",
        )
        public_api_client = public_app.test_client()

        creation_response = public_api_client.post(
            "/api/games", headers={"Origin": "https://wordgame.example"}
        )

        self.assertEqual(creation_response.status_code, 201)
        self.create_game_service_mock.execute.assert_called_once_with(None)

    def test_get_cannot_create_a_game(self):
        creation_response = self.api_client.get("/api/games")

        self.assertEqual(creation_response.status_code, 405)
        self.create_game_service_mock.execute.assert_not_called()
