from http.cookies import SimpleCookie
import json
import unittest
from unittest.mock import Mock

from app import create_app
from application.create_game import CreateGameService
from application.game_models import JoinGameResult
from application.game_storage import AlreadyInGame, InviteUnavailable, StorageError, StorageUnavailable
from application.get_game import GetGameService
from application.identity_models import IdentityRejection, NewSessionCookie, PlayerIdentity
from application.join_game import JoinGameService
from application.player_identity_provider import PlayerIdentityProvider


class JoinGameApiTests(unittest.TestCase):
    def setUp(self):
        self.identity_provider = Mock(spec_set=PlayerIdentityProvider)
        self.identity_provider.resolve_or_create.return_value = PlayerIdentity("joiner")
        self.create_service = Mock(spec_set=CreateGameService)
        self.join_service = Mock(spec_set=JoinGameService)
        self.join_service.execute.return_value = JoinGameResult("game", "ready", 2)
        self.get_service = Mock(spec_set=GetGameService)
        self.app = create_app(self.create_service, self.join_service, self.get_service, self.identity_provider)
        self.app.testing = True
        self.joining_client = self.app.test_client()

    def post_invite(self, invite_code="invite"):
        return self.joining_client.post("/api/games/join", json={"invite_code": invite_code})

    def assert_invalid_request(self, response, status, error_code):
        self.assertEqual(response.status_code, status)
        self.assertEqual(response.json["errorCode"], error_code)
        self.identity_provider.resolve_or_create.assert_not_called()
        self.join_service.execute.assert_not_called()

    def test_join_returns_only_the_game_state(self):
        response = self.post_invite()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"game_id": "game", "status": "ready", "seat": 2})
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_join_passes_the_invite_and_recognized_player_to_the_service(self):
        self.joining_client.set_cookie("wordgame_session", "existing-token")

        self.post_invite("AbC_123-x")

        self.identity_provider.resolve_or_create.assert_called_once_with("existing-token")
        self.join_service.execute.assert_called_once_with("AbC_123-x", "joiner")
        self.create_service.execute.assert_not_called()
        self.get_service.execute.assert_not_called()

    def test_existing_session_keeps_its_cookie(self):
        self.joining_client.set_cookie("wordgame_session", "existing-token")

        response = self.post_invite()

        self.assertNotIn("Set-Cookie", response.headers)

    def test_join_issues_the_new_session_cookie(self):
        cookie = NewSessionCookie("joining-token", 3600)
        self.identity_provider.resolve_or_create.return_value = PlayerIdentity("joiner", cookie)

        response = self.post_invite()

        saved_cookie = SimpleCookie(response.headers["Set-Cookie"])["wordgame_session"]
        self.assertEqual(saved_cookie.value, "joining-token")
        self.assertEqual(saved_cookie["max-age"], "3600")
        self.assertTrue(saved_cookie["secure"])

    def test_local_http_can_disable_secure_cookie(self):
        cookie = NewSessionCookie("joining-token", 3600)
        self.identity_provider.resolve_or_create.return_value = PlayerIdentity("joiner", cookie)
        local_app = create_app(
            self.create_service, self.join_service, self.get_service, self.identity_provider,
            secure_cookies=False,
        )
        local_client = local_app.test_client()

        local_client.post("/api/games/join", json={"invite_code": "invite"})

        self.assertFalse(local_client.get_cookie("wordgame_session").secure)

    def test_json_with_charset_accepts_shortest_and_longest_invites(self):
        for code in ("a", "A_" + "x" * 125 + "-"):
            with self.subTest(code=code):
                response = self.joining_client.post(
                    "/api/games/join", json={"invite_code": code}, content_type="application/json; charset=utf-8"
                )

                self.assertEqual(response.status_code, 200)
                self.join_service.execute.assert_called_with(code, "joiner")

    def test_unsupported_media_type_is_rejected(self):
        for media_type in (None, "text/plain", "application/x-www-form-urlencoded", "application/problem+json"):
            with self.subTest(media_type=media_type):
                response = self.joining_client.post(
                    "/api/games/join", data='{"invite_code":"invite"}', content_type=media_type
                )

                self.assert_invalid_request(response, 415, "RQ-002")

    def test_request_at_8192_byte_limit_is_accepted(self):
        body = b'{"invite_code":"invite"}'.ljust(8192)

        response = self.joining_client.post("/api/games/join", data=body, content_type="application/json")

        self.assertEqual(response.status_code, 200)
        self.join_service.execute.assert_called_once_with("invite", "joiner")

    def test_request_one_byte_over_limit_is_rejected(self):
        body = b'{"invite_code":"invite"}'.ljust(8193)

        response = self.joining_client.post("/api/games/join", data=body, content_type="application/json")

        self.assert_invalid_request(response, 413, "RQ-003")

    def test_size_limit_applies_even_without_content_length(self):
        response = self.joining_client.post(
            "/api/games/join",
            json={"invite_code": "invite", "extra": "a" * 8192},
            environ_overrides={"CONTENT_LENGTH": "", "wsgi.input_terminated": True},
        )

        self.assert_invalid_request(response, 413, "RQ-003")

    def test_malformed_json_is_rejected(self):
        for body in ("", "{", '{"invite_code":'):
            with self.subTest(body=body):
                response = self.joining_client.post("/api/games/join", data=body, content_type="application/json")

                self.assert_invalid_request(response, 400, "RQ-001")

    def test_join_requires_an_object_with_an_invite_code(self):
        for body in (None, [], "invite", 123, True, {}, {"invite_code": None}, {"invite_code": 7}):
            with self.subTest(body=body):
                response = self.joining_client.post(
                    "/api/games/join", data=json.dumps(body), content_type="application/json"
                )

                self.assert_invalid_request(response, 400, "RQ-001")

    def test_invalid_codes_are_rejected_without_trimming(self):
        for code in ("", "x" * 129, " invite", "invite ", "invite\n", "é", "abc/def"):
            with self.subTest(code=code):
                response = self.post_invite(code)

                self.assert_invalid_request(response, 400, "RQ-001")

    def test_blocked_origin_cannot_establish_identity(self):
        response = self.joining_client.post(
            "/api/games/join", json={"invite_code": "invite"}, headers={"Origin": "https://other.example"}
        )

        self.assert_invalid_request(response, 403, "SC-001")
        self.assertNotIn("Set-Cookie", response.headers)

    def test_get_cannot_redeem_an_invite(self):
        self.identity_provider.resolve.return_value = IdentityRejection("missing_session")

        with self.assertLogs(self.app.logger, level="WARNING"):
            response = self.joining_client.get("/api/games/join")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json["errorCode"], "GA-001")
        self.join_service.execute.assert_not_called()

    def test_denied_player_cannot_redeem_an_invite(self):
        self.identity_provider.resolve_or_create.return_value = IdentityRejection("denied")

        response = self.post_invite()

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json["errorCode"], "GA-002")
        self.join_service.execute.assert_not_called()

    def test_failed_identity_lookup_stops_redemption(self):
        self.identity_provider.resolve_or_create.side_effect = StorageError("unreadable session")

        with self.assertLogs(self.app.logger, level="ERROR"):
            response = self.post_invite()

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json["errorCode"], "ST-002")
        self.assertNotIn("Set-Cookie", response.headers)
        self.join_service.execute.assert_not_called()

    def test_rejected_invites_leave_the_existing_cookie_alone(self):
        self.joining_client.set_cookie("wordgame_session", "existing-token")
        for failure, status, code in ((InviteUnavailable, 404, "GI-001"), (AlreadyInGame, 409, "GI-002")):
            with self.subTest(code=code):
                self.join_service.execute.side_effect = failure

                response = self.post_invite()

                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json["errorCode"], code)
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertNotIn("Set-Cookie", response.headers)

    def test_busy_storage_asks_the_client_to_retry(self):
        self.join_service.execute.side_effect = StorageUnavailable("private details")

        response = self.post_invite()

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json["errorCode"], "ST-001")
        self.assertEqual(response.headers["Retry-After"], "1")
        self.assertNotIn("private details", response.get_data(as_text=True))

    def test_storage_details_stay_out_of_the_error_response(self):
        self.join_service.execute.side_effect = StorageError("private details")

        with self.assertLogs(self.app.logger, level="ERROR") as logs:
            response = self.post_invite()

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json, {"errorCode": "ST-002", "message": "Unable to complete the operation."})
        self.assertIn("Game joining failed", logs.output[0])
