from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from startup import create_app


class GetGameEndpointTests(unittest.TestCase):
    def setUp(self):
        database_directory = TemporaryDirectory()
        self.addCleanup(database_directory.cleanup)
        self.database_path = Path(database_directory.name) / "games.sqlite3"
        self.environment = {
            "WORDGAME_DATABASE": str(self.database_path), "WORDGAME_COOKIE_SECURE": "false",
        }
        self.app = create_app(self.environment)
        self.app.config["TESTING"] = True
        self.creator_client = self.app.test_client()
        creation_response = self.creator_client.post("/api/games")
        self.created_game = creation_response.get_json()
        self.game_location = creation_response.headers["Location"]

    def assert_read_leaves_data_and_cookie_unchanged(self, player_client, location, status, expected_json):
        before_data = self.database_path.read_bytes()
        before_cookie = player_client.get_cookie("wordgame_session")

        response = player_client.get(location)

        self.assertEqual(response.status_code, status)
        self.assertEqual(response.get_json(), expected_json)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertNotIn("Set-Cookie", response.headers)
        self.assertEqual(player_client.get_cookie("wordgame_session"), before_cookie)
        self.assertEqual(self.database_path.read_bytes(), before_data)

    def test_creator_reads_waiting_game_then_both_players_read_ready_game(self):
        game_id = self.created_game["game_id"]
        self.assert_read_leaves_data_and_cookie_unchanged(
            self.creator_client, self.game_location, 200,
            {"game_id": game_id, "status": "waiting", "seat": 1},
        )
        joining_client = self.app.test_client()
        join_response = joining_client.post(
            "/api/games/join", json={"invite_code": self.created_game["invite_code"]},
        )
        self.assertEqual(join_response.status_code, 200)

        for player_client, seat in ((self.creator_client, 1), (joining_client, 2)):
            with self.subTest(seat=seat):
                self.assert_read_leaves_data_and_cookie_unchanged(
                    player_client, self.game_location, 200,
                    {"game_id": game_id, "status": "ready", "seat": seat},
                )

    def test_players_can_return_after_recreating_app_and_creator_keeps_multiple_games(self):
        joining_client = self.app.test_client()
        self.assertEqual(joining_client.post(
            "/api/games/join", json={"invite_code": self.created_game["invite_code"]},
        ).status_code, 200)
        second_creation = self.creator_client.post("/api/games")
        self.assertEqual(second_creation.status_code, 201)
        creator_token = self.creator_client.get_cookie("wordgame_session").value
        joining_token = joining_client.get_cookie("wordgame_session").value
        restarted_app = create_app(self.environment)
        returning_creator_client = restarted_app.test_client()
        returning_creator_client.set_cookie("wordgame_session", creator_token)
        returning_joining_client = restarted_app.test_client()
        returning_joining_client.set_cookie("wordgame_session", joining_token)

        for player_client, location, expected_game in (
            (returning_creator_client, self.game_location,
             {"game_id": self.created_game["game_id"], "status": "ready", "seat": 1}),
            (returning_joining_client, self.game_location,
             {"game_id": self.created_game["game_id"], "status": "ready", "seat": 2}),
            (returning_creator_client, second_creation.headers["Location"],
             {"game_id": second_creation.get_json()["game_id"], "status": "waiting", "seat": 1}),
        ):
            with self.subTest(expected_game=expected_game):
                self.assert_read_leaves_data_and_cookie_unchanged(player_client, location, 200, expected_game)

    def test_missing_invalid_unknown_and_nonmember_sessions_receive_same_error_without_changes(self):
        stranger_client = self.app.test_client()
        self.assertEqual(stranger_client.post("/api/games").status_code, 201)
        missing_cookie_client = self.app.test_client()
        empty_cookie_client = self.app.test_client()
        empty_cookie_client.set_cookie("wordgame_session", "")
        oversized_cookie_client = self.app.test_client()
        oversized_cookie_client.set_cookie("wordgame_session", "x" * 129)
        unknown_cookie_client = self.app.test_client()
        unknown_cookie_client.set_cookie("wordgame_session", "unknown-session-token")

        for player_client in (
            missing_cookie_client, empty_cookie_client, oversized_cookie_client,
            unknown_cookie_client, stranger_client,
        ):
            with self.subTest(cookie=player_client.get_cookie("wordgame_session")):
                with self.assertLogs(self.app.logger, level="WARNING"):
                    self.assert_read_leaves_data_and_cookie_unchanged(
                        player_client, self.game_location, 404,
                        {"errorCode": "GA-001", "message": "This game is unavailable."},
                    )

    def test_nonexistent_game_uses_same_unavailable_response(self):
        with self.assertLogs(self.app.logger, level="WARNING"):
            self.assert_read_leaves_data_and_cookie_unchanged(
                self.creator_client, "/api/games/00000000000000000000000000000000", 404,
                {"errorCode": "GA-001", "message": "This game is unavailable."},
            )

    def test_expired_cookie_is_kept_and_session_is_not_renewed_or_replaced(self):
        session_token = self.creator_client.get_cookie("wordgame_session").value
        session_hash = hashlib.sha256(session_token.encode()).hexdigest()
        with closing(sqlite3.connect(self.database_path)) as database, database:
            database.execute("UPDATE sessions SET expires_at = 0 WHERE token_hash = ?", (session_hash,))

        with self.assertLogs(self.app.logger, level="WARNING"):
            self.assert_read_leaves_data_and_cookie_unchanged(
                self.creator_client, self.game_location, 404,
                {"errorCode": "GA-001", "message": "This game is unavailable."},
            )
