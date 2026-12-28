import unittest
from unittest.mock import Mock

from app import create_app
from application.create_game import CreateGameService
from application.game_models import GetGameResult
from application.game_storage import StorageError, StorageUnavailable
from application.get_game import GameUnavailable, GetGameService
from application.identity_models import IdentityRejection, PlayerIdentity
from application.join_game import JoinGameService
from application.player_identity_provider import PlayerIdentityProvider


class GetGameApiTests(unittest.TestCase):
    def setUp(self):
        self.identity_provider = Mock(spec_set=PlayerIdentityProvider)
        self.identity_provider.resolve.return_value = PlayerIdentity("player")
        self.create_service = Mock(spec_set=CreateGameService)
        self.join_service = Mock(spec_set=JoinGameService)
        self.get_service = Mock(spec_set=GetGameService)
        self.get_service.execute.return_value = GetGameResult("game", "waiting", 1)
        self.app = create_app(self.create_service, self.join_service, self.get_service, self.identity_provider)
        self.app.testing = True
        self.player_client = self.app.test_client()

    def assert_private_response(self, response):
        self.assertEqual(response.mimetype, "application/json")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertNotIn("Set-Cookie", response.headers)

    def assert_game_unavailable(self, response):
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json, {"errorCode": "GA-001", "message": "This game is unavailable."})
        self.assert_private_response(response)

    def test_member_receives_only_game_status_and_own_seat(self):
        for status, seat in (("waiting", 1), ("ready", 1), ("ready", 2)):
            with self.subTest(status=status, seat=seat):
                self.get_service.execute.return_value = GetGameResult("game", status, seat)

                response = self.player_client.get("/api/games/game")

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json, {"game_id": "game", "status": status, "seat": seat})
                self.assert_private_response(response)

    def test_cookie_goes_to_the_provider_and_player_id_goes_to_the_service(self):
        self.player_client.set_cookie("wordgame_session", "private-token")

        self.player_client.get("/api/games/game")

        self.identity_provider.resolve.assert_called_once_with("private-token")
        self.get_service.execute.assert_called_once_with("game", "player")
        self.create_service.execute.assert_not_called()
        self.join_service.execute.assert_not_called()

    def test_missing_cookie_never_creates_an_identity(self):
        self.identity_provider.resolve.return_value = IdentityRejection("missing_session")

        with self.assertLogs(self.app.logger, level="WARNING"):
            self.player_client.get("/api/games/game")

        self.identity_provider.resolve.assert_called_once_with(None)
        self.identity_provider.resolve_or_create.assert_not_called()

    def test_rejected_identity_stops_game_lookup(self):
        for reason in ("missing_session", "invalid_session", "unknown_session", "expired_session"):
            with self.subTest(reason=reason):
                self.identity_provider.resolve.return_value = IdentityRejection(reason)

                with self.assertLogs(self.app.logger, level="WARNING"):
                    response = self.player_client.get("/api/games/game")

                self.assert_game_unavailable(response)
                self.get_service.execute.assert_not_called()

    def test_lookup_failure_stops_game_retrieval(self):
        self.identity_provider.resolve.side_effect = StorageUnavailable

        response = self.player_client.get("/api/games/game")

        self.assertEqual(response.status_code, 503)
        self.assertNotIn("Set-Cookie", response.headers)
        self.get_service.execute.assert_not_called()

    def test_rejection_log_contains_the_reason_without_the_token(self):
        self.player_client.set_cookie("wordgame_session", "private-token")
        self.identity_provider.resolve.return_value = IdentityRejection("expired_session")

        with self.assertLogs(self.app.logger, level="WARNING") as logs:
            self.player_client.get("/api/games/game")

        self.assertEqual(len(logs.records), 1)
        self.assertEqual(logs.records[0].getMessage(), "Game retrieval rejected: expired_session")
        self.assertIsNone(logs.records[0].exc_info)

    def test_nonmember_cannot_tell_whether_the_game_exists(self):
        for reason in ("missing_game", "not_in_game"):
            with self.subTest(reason=reason):
                self.get_service.execute.side_effect = GameUnavailable(reason)

                with self.assertLogs(self.app.logger, level="WARNING") as logs:
                    response = self.player_client.get("/api/games/game")

                self.assert_game_unavailable(response)
                self.assertEqual(logs.records[0].getMessage(), f"Game retrieval rejected: {reason}")

    def test_busy_storage_asks_the_client_to_retry(self):
        self.get_service.execute.side_effect = StorageUnavailable("private database details")

        response = self.player_client.get("/api/games/game")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json, {
            "errorCode": "ST-001", "message": "Storage is temporarily busy. Please retry shortly.",
        })
        self.assertEqual(response.headers["Retry-After"], "1")
        self.assert_private_response(response)

    def test_storage_details_stay_out_of_the_error_response(self):
        self.get_service.execute.side_effect = StorageError("private database details")

        with self.assertLogs(self.app.logger, level="ERROR") as logs:
            response = self.player_client.get("/api/games/game")

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json, {"errorCode": "ST-002", "message": "Unable to complete the operation."})
        self.assert_private_response(response)
        self.assertIn("Game retrieval failed", logs.output[0])

    def test_origin_check_precedes_identity_lookup(self):
        response = self.player_client.get("/api/games/game", headers={"Origin": "https://other.example"})

        self.assertEqual(response.status_code, 403)
        self.assert_private_response(response)
        self.identity_provider.resolve.assert_not_called()
        self.get_service.execute.assert_not_called()

    def test_configured_public_origin_is_accepted(self):
        public_app = create_app(
            self.create_service, self.join_service, self.get_service, self.identity_provider,
            public_origin="https://wordgame.example",
        )

        response = public_app.test_client().get("/api/games/game", headers={"Origin": "https://wordgame.example"})

        self.assertEqual(response.status_code, 200)
        self.get_service.execute.assert_called_once_with("game", "player")

    def test_post_to_game_resource_does_not_invoke_game_services(self):
        response = self.player_client.post("/api/games/game")

        self.assertEqual(response.status_code, 405)
        self.get_service.execute.assert_not_called()
        self.create_service.execute.assert_not_called()
        self.join_service.execute.assert_not_called()

    def test_head_checks_membership_without_returning_the_game(self):
        self.player_client.set_cookie("wordgame_session", "private-token")

        response = self.player_client.head("/api/games/game")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, b"")
        self.assert_private_response(response)
        self.get_service.execute.assert_called_once_with("game", "player")

    def test_head_hides_the_game_from_nonmembers(self):
        self.get_service.execute.side_effect = GameUnavailable("not_in_game")

        with self.assertLogs(self.app.logger, level="WARNING"):
            response = self.player_client.head("/api/games/game")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data, b"")
        self.assert_private_response(response)

    def test_options_lists_methods_without_invoking_service(self):
        response = self.player_client.options("/api/games/game")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.allow), {"GET", "HEAD", "OPTIONS"})
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertNotIn("Set-Cookie", response.headers)
        self.get_service.execute.assert_not_called()
