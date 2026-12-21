from http.cookies import SimpleCookie
import json
import unittest
from unittest.mock import Mock

from app import create_app
from application.create_game import CreateGameService
from application.game_models import JoinGameResult
from application.game_storage import AlreadyInGame, InviteUnavailable, StorageError, StorageUnavailable
from application.get_game import GameUnavailable, GetGameService
from application.join_game import JoinGameService


class JoinGameApiTests(unittest.TestCase):
    def setUp(self):
        self.create_game_service_mock = Mock(spec_set=CreateGameService)
        self.join_game_service_mock = Mock(spec_set=JoinGameService)
        self.join_game_service_mock.execute.return_value = JoinGameResult(
            "invited-game", "ready", 2, "joining-session-token", 3600
        )
        self.get_game_service_mock = Mock(spec_set=GetGameService)
        self.app = create_app(
            self.create_game_service_mock, self.join_game_service_mock, self.get_game_service_mock,
        )
        self.app.config["TESTING"] = True
        self.joining_client = self.app.test_client()

    def assert_json_error(self, response, status, error_code):
        self.assertEqual(response.status_code, status)
        self.assertEqual(response.mimetype, "application/json")
        self.assertEqual(response.get_json()["errorCode"], error_code)
        self.assertIsInstance(response.get_json()["message"], str)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertNotIn("Set-Cookie", response.headers)

    def test_success_returns_only_game_state_and_sets_secure_session_cookie(self):
        response = self.joining_client.post(
            "/api/games/join", json={"invite_code": "AbC_123-x"}, base_url="https://localhost"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"game_id": "invited-game", "status": "ready", "seat": 2})
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.join_game_service_mock.execute.assert_called_once_with("AbC_123-x", None)
        self.create_game_service_mock.execute.assert_not_called()
        self.get_game_service_mock.execute.assert_not_called()
        response_cookies = SimpleCookie()
        response_cookies.load(response.headers["Set-Cookie"])
        session_cookie = response_cookies["wordgame_session"]
        self.assertEqual(session_cookie.value, "joining-session-token")
        self.assertTrue(session_cookie["secure"])
        self.assertTrue(session_cookie["httponly"])
        self.assertEqual(session_cookie["samesite"], "Lax")
        self.assertEqual(session_cookie["path"], "/")
        self.assertEqual(session_cookie["domain"], "")
        self.assertEqual(session_cookie["max-age"], "3600")

    def test_existing_session_cookie_is_forwarded_without_replacement(self):
        self.joining_client.set_cookie("wordgame_session", "existing-token")
        self.join_game_service_mock.execute.return_value = JoinGameResult("invited-game", "ready", 2, None, 3600)

        response = self.joining_client.post("/api/games/join", json={"invite_code": "invite"})

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Set-Cookie", response.headers)
        self.join_game_service_mock.execute.assert_called_once_with("invite", "existing-token")

    def test_local_http_can_disable_secure_cookie(self):
        local_app = create_app(
            self.create_game_service_mock, self.join_game_service_mock, self.get_game_service_mock,
            secure_cookies=False,
        )

        response = local_app.test_client().post("/api/games/join", json={"invite_code": "invite"})

        response_cookies = SimpleCookie()
        response_cookies.load(response.headers["Set-Cookie"])
        self.assertFalse(response_cookies["wordgame_session"]["secure"])

    def test_json_media_type_parameters_and_code_length_boundaries_are_accepted(self):
        for invite_code in ("a", "A_" + "x" * 125 + "-"):
            with self.subTest(invite_code=invite_code):
                self.join_game_service_mock.execute.reset_mock()
                response = self.joining_client.post(
                    "/api/games/join", json={"invite_code": invite_code},
                    content_type="application/json; charset=utf-8",
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.join_game_service_mock.execute.call_args.args[0], invite_code)

    def test_unsupported_media_types_are_rejected_without_calling_service(self):
        for content_type in (None, "text/plain", "application/x-www-form-urlencoded", "application/problem+json"):
            with self.subTest(content_type=content_type):
                response = self.joining_client.post(
                    "/api/games/join", data='{"invite_code":"invite"}', content_type=content_type
                )

                self.assert_json_error(response, 415, "RQ-002")
        self.join_game_service_mock.execute.assert_not_called()

    def test_join_request_body_limit_accepts_8192_bytes_and_rejects_more(self):
        json_body = b'{"invite_code":"invite"}'
        body_at_limit = json_body.ljust(8192)

        oversized_response = self.joining_client.post(
            "/api/games/join", data=body_at_limit + b" ", content_type="application/json"
        )

        self.assert_json_error(oversized_response, 413, "RQ-003")
        self.join_game_service_mock.execute.assert_not_called()

        accepted_response = self.joining_client.post(
            "/api/games/join", data=body_at_limit, content_type="application/json"
        )

        self.assertEqual(accepted_response.status_code, 200)
        self.join_game_service_mock.execute.assert_called_once_with("invite", None)

    def test_join_request_body_limit_also_applies_without_content_length(self):
        response = self.joining_client.post(
            "/api/games/join",
            json={"invite_code": "invite", "extra": "a" * 8192},
            environ_overrides={"CONTENT_LENGTH": "", "wsgi.input_terminated": True},
        )

        self.assert_json_error(response, 413, "RQ-003")
        self.join_game_service_mock.execute.assert_not_called()

    def test_malformed_json_returns_json_error_without_calling_service(self):
        for body in ("", "{", '{"invite_code":'):
            with self.subTest(body=body):
                response = self.joining_client.post("/api/games/join", data=body, content_type="application/json")

                self.assert_json_error(response, 400, "RQ-001")
        self.join_game_service_mock.execute.assert_not_called()

    def test_invalid_bodies_and_codes_are_rejected_without_normalization(self):
        bodies = [None, [], "invite", 123, True, {}, {"invite_code": None}, {"invite_code": 7}]
        bodies.extend({"invite_code": code} for code in ("", "x" * 129, " invite", "invite ", "invite\n", "é", "abc/def"))
        for body in bodies:
            with self.subTest(body=body):
                # Explicit null is still a JSON request, rather than no body.
                response = self.joining_client.post(
                    "/api/games/join", data=json.dumps(body), content_type="application/json"
                )

                self.assert_json_error(response, 400, "RQ-001")
        self.join_game_service_mock.execute.assert_not_called()

    def test_expected_rejections_return_public_codes_without_setting_cookie(self):
        for failure, status, code in ((InviteUnavailable(), 404, "GI-001"), (AlreadyInGame(), 409, "GI-002")):
            with self.subTest(code=code):
                self.join_game_service_mock.execute.side_effect = failure

                response = self.joining_client.post("/api/games/join", json={"invite_code": "invite"})

                self.assert_json_error(response, status, code)

    def test_busy_storage_returns_retry_after_without_setting_cookie(self):
        self.join_game_service_mock.execute.side_effect = StorageUnavailable("private details")

        response = self.joining_client.post("/api/games/join", json={"invite_code": "invite"})

        self.assert_json_error(response, 503, "ST-001")
        self.assertEqual(response.headers["Retry-After"], "1")
        self.assertNotIn("private details", response.get_data(as_text=True))

    def test_storage_failure_is_logged_and_returns_safe_message(self):
        self.join_game_service_mock.execute.side_effect = StorageError("private details")

        with self.assertLogs(self.app.logger, level="ERROR") as captured_logs:
            response = self.joining_client.post("/api/games/join", json={"invite_code": "invite"})

        self.assert_json_error(response, 500, "ST-002")
        self.assertEqual(response.get_json()["message"], "Unable to complete the operation.")
        self.assertNotIn("private details", response.get_data(as_text=True))
        self.assertIn("Game joining failed", captured_logs.output[0])

    def test_origin_check_prevents_joining_before_service_call(self):
        response = self.joining_client.post(
            "/api/games/join", json={"invite_code": "invite"}, headers={"Origin": "https://other.example"}
        )

        self.assert_json_error(response, 403, "SC-001")
        self.assertEqual(response.get_json()["message"], "Request origin is not allowed.")
        self.join_game_service_mock.execute.assert_not_called()

    def test_get_cannot_redeem_an_invite(self):
        self.get_game_service_mock.execute.side_effect = GameUnavailable("missing_session")

        with self.assertLogs(self.app.logger, level="WARNING"):
            response = self.joining_client.get("/api/games/join")

        self.assert_json_error(response, 404, "GA-001")
        self.join_game_service_mock.execute.assert_not_called()
