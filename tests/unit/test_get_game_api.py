import unittest
from unittest.mock import Mock

from app import create_app
from application.create_game import CreateGameService
from application.game_models import GetGameResult
from application.game_storage import StorageError, StorageUnavailable
from application.get_game import GameUnavailable, GetGameService
from application.join_game import JoinGameService


class GetGameApiTests(unittest.TestCase):
    def setUp(self):
        self.create_game_service_mock = Mock(spec_set=CreateGameService)
        self.join_game_service_mock = Mock(spec_set=JoinGameService)
        self.get_game_service_mock = Mock(spec_set=GetGameService)
        self.get_game_service_mock.execute.return_value = GetGameResult("game-one", "waiting", 1)
        self.app = create_app(
            self.create_game_service_mock, self.join_game_service_mock, self.get_game_service_mock,
        )
        self.app.config["TESTING"] = True
        self.player_client = self.app.test_client()

    def assert_private_response(self, response):
        self.assertEqual(response.mimetype, "application/json")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertNotIn("Set-Cookie", response.headers)

    def test_success_returns_only_game_id_status_and_callers_seat(self):
        self.player_client.set_cookie("wordgame_session", "private-session-token")
        for status, seat in (("waiting", 1), ("ready", 1), ("ready", 2)):
            with self.subTest(status=status, seat=seat):
                self.get_game_service_mock.execute.return_value = GetGameResult("game-one", status, seat)

                response = self.player_client.get("/api/games/game-one")

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.get_json(), {"game_id": "game-one", "status": status, "seat": seat})
                self.assert_private_response(response)
        self.get_game_service_mock.execute.assert_called_with("game-one", "private-session-token")
        self.create_game_service_mock.execute.assert_not_called()
        self.join_game_service_mock.execute.assert_not_called()

    def test_missing_cookie_is_forwarded_to_service(self):
        self.player_client.get("/api/games/game-one")

        self.get_game_service_mock.execute.assert_called_once_with("game-one", None)

    def test_access_rejections_share_one_response_and_log_only_the_internal_reason(self):
        self.player_client.set_cookie("wordgame_session", "private-session-token")
        for reason in (
            "missing_session", "invalid_session", "unknown_session", "expired_session",
            "missing_game", "not_in_game",
        ):
            with self.subTest(reason=reason):
                self.get_game_service_mock.execute.side_effect = GameUnavailable(reason)

                with self.assertLogs(self.app.logger, level="WARNING") as captured_logs:
                    response = self.player_client.get("/api/games/game-one")

                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.get_json(), {
                    "errorCode": "GA-001", "message": "This game is unavailable.",
                })
                self.assert_private_response(response)
                self.assertEqual(len(captured_logs.records), 1)
                self.assertEqual(captured_logs.records[0].getMessage(), f"Game retrieval rejected: {reason}")
                self.assertIsNone(captured_logs.records[0].exc_info)
                self.assertNotIn("private-session-token", captured_logs.output[0])
                self.assertNotIn(reason, response.get_data(as_text=True))

    def test_busy_storage_returns_retryable_response(self):
        self.get_game_service_mock.execute.side_effect = StorageUnavailable("private database details")

        response = self.player_client.get("/api/games/game-one")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json(), {
            "errorCode": "ST-001", "message": "Storage is temporarily busy. Please retry shortly.",
        })
        self.assertEqual(response.headers["Retry-After"], "1")
        self.assert_private_response(response)

    def test_storage_failure_is_logged_and_returns_generic_error(self):
        self.get_game_service_mock.execute.side_effect = StorageError("private database details")

        with self.assertLogs(self.app.logger, level="ERROR") as captured_logs:
            response = self.player_client.get("/api/games/game-one")

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.get_json(), {
            "errorCode": "ST-002", "message": "Unable to complete the operation.",
        })
        self.assert_private_response(response)
        self.assertNotIn("private database details", response.get_data(as_text=True))
        self.assertIn("Game retrieval failed", captured_logs.output[0])

    def test_cross_origin_request_is_rejected_before_service_call(self):
        response = self.player_client.get(
            "/api/games/game-one", headers={"Origin": "https://other.example"},
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.get_json(), {
            "errorCode": "SC-001", "message": "Request origin is not allowed.",
        })
        self.assert_private_response(response)
        self.get_game_service_mock.execute.assert_not_called()

    def test_configured_public_origin_is_accepted(self):
        public_app = create_app(
            self.create_game_service_mock, self.join_game_service_mock, self.get_game_service_mock,
            public_origin="https://wordgame.example",
        )

        response = public_app.test_client().get(
            "/api/games/game-one", headers={"Origin": "https://wordgame.example"},
        )

        self.assertEqual(response.status_code, 200)
        self.get_game_service_mock.execute.assert_called_once_with("game-one", None)

    def test_post_to_game_resource_does_not_invoke_game_services(self):
        response = self.player_client.post("/api/games/game-one")

        self.assertEqual(response.status_code, 405)
        self.get_game_service_mock.execute.assert_not_called()
        self.create_game_service_mock.execute.assert_not_called()
        self.join_game_service_mock.execute.assert_not_called()

    def test_head_checks_access_and_returns_no_body_or_cookie(self):
        self.player_client.set_cookie("wordgame_session", "private-session-token")

        response = self.player_client.head("/api/games/game-one")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, b"")
        self.assert_private_response(response)
        self.get_game_service_mock.execute.assert_called_once_with("game-one", "private-session-token")

        self.get_game_service_mock.execute.side_effect = GameUnavailable("not_in_game")
        with self.assertLogs(self.app.logger, level="WARNING"):
            rejected_response = self.player_client.head("/api/games/game-one")

        self.assertEqual(rejected_response.status_code, 404)
        self.assertEqual(rejected_response.data, b"")
        self.assert_private_response(rejected_response)

    def test_options_lists_methods_without_invoking_service(self):
        response = self.player_client.options("/api/games/game-one")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.allow), {"GET", "HEAD", "OPTIONS"})
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertNotIn("Set-Cookie", response.headers)
        self.get_game_service_mock.execute.assert_not_called()
