import hashlib
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from startup import create_app


class GetGameEndpointTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database_path = Path(directory.name) / "games.sqlite3"
        self.environment = {
            "WORDGAME_DATABASE": str(self.database_path),
            "WORDGAME_COOKIE_SECURE": "false",
        }
        self.app = create_app(self.environment)
        self.app.testing = True
        self.creator_client = self.app.test_client()
        created = self.creator_client.post("/api/games")
        self.game_id = created.json["game_id"]
        self.invite = {"invite_code": created.json["invite_code"]}
        self.game_url = created.headers["Location"]

    def join_as_friend(self):
        joining_client = self.app.test_client()
        joining_client.post("/api/games/join", json=self.invite)
        return joining_client

    def return_after_restart(self, client):
        token = client.get_cookie("wordgame_session").value
        returning_client = create_app(self.environment).test_client()
        returning_client.set_cookie("wordgame_session", token)
        return returning_client

    def second_browser_for_creator(self):
        # Alpha has no sign-in UI. Give the same player a second session directly.
        database = sqlite3.connect(self.database_path, autocommit=True)
        self.addCleanup(database.close)
        token_hash = hashlib.sha256(b"second-token").hexdigest()
        database.execute(
            "INSERT INTO sessions (token_hash, player_id, expires_at) "
            "SELECT ?, player_id, expires_at FROM sessions", (token_hash,)
        )
        second_client = self.app.test_client()
        second_client.set_cookie("wordgame_session", "second-token")
        return second_client

    def assert_unavailable(self, response):
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json, {"errorCode": "GA-001", "message": "This game is unavailable."})
        self.assertNotIn("Set-Cookie", response.headers)

    def test_creator_sees_a_waiting_game(self):
        response = self.creator_client.get(self.game_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"game_id": self.game_id, "status": "waiting", "seat": 1})

    def test_creator_sees_ready_game_after_friend_joins(self):
        self.join_as_friend()

        response = self.creator_client.get(self.game_url)

        self.assertEqual(response.json, {"game_id": self.game_id, "status": "ready", "seat": 1})

    def test_friend_keeps_seat_after_restart(self):
        friend_client = self.join_as_friend()
        returning_client = self.return_after_restart(friend_client)

        response = returning_client.get(self.game_url)

        self.assertEqual(response.json, {"game_id": self.game_id, "status": "ready", "seat": 2})

    def test_creator_can_reopen_both_games_after_restart(self):
        self.join_as_friend()
        other_game = self.creator_client.post("/api/games")
        returning_client = self.return_after_restart(self.creator_client)

        for url, status in ((self.game_url, "ready"), (other_game.headers["Location"], "waiting")):
            with self.subTest(url=url):
                response = returning_client.get(url)

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json["status"], status)
                self.assertEqual(response.json["seat"], 1)

    def test_read_does_not_renew_the_session(self):
        before = self.database_path.read_bytes()

        response = self.creator_client.get(self.game_url)

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Set-Cookie", response.headers)
        self.assertEqual(self.database_path.read_bytes(), before)

    def test_unrecognized_browser_gets_no_game_or_session(self):
        for token in (None, "", "x" * 129, "unknown-session-token"):
            with self.subTest(token=token):
                browser = self.app.test_client()
                if token is not None:
                    browser.set_cookie("wordgame_session", token)
                before = self.database_path.read_bytes()

                with self.assertLogs(self.app.logger, level="WARNING"):
                    response = browser.get(self.game_url)

                self.assert_unavailable(response)
                self.assertEqual(self.database_path.read_bytes(), before)

    def test_nonmember_cannot_read_this_game(self):
        stranger_client = self.app.test_client()
        stranger_client.post("/api/games")
        before = self.database_path.read_bytes()

        with self.assertLogs(self.app.logger, level="WARNING"):
            response = stranger_client.get(self.game_url)

        self.assert_unavailable(response)
        self.assertEqual(self.database_path.read_bytes(), before)

    def test_missing_game_is_indistinguishable_from_denied_access(self):
        with self.assertLogs(self.app.logger, level="WARNING"):
            response = self.creator_client.get("/api/games/missing")

        self.assert_unavailable(response)

    def test_expired_cookie_cannot_be_used_to_recover_access(self):
        database = sqlite3.connect(self.database_path, autocommit=True)
        self.addCleanup(database.close)
        database.execute("UPDATE sessions SET expires_at = 0")
        before = self.database_path.read_bytes()

        with self.assertLogs(self.app.logger, level="WARNING"):
            response = self.creator_client.get(self.game_url)

        self.assert_unavailable(response)
        self.assertEqual(self.database_path.read_bytes(), before)

    def test_second_browser_sees_the_same_seat(self):
        second_client = self.second_browser_for_creator()

        response = second_client.get(self.game_url)

        self.assertEqual(response.json["seat"], 1)

    def test_second_browser_cannot_claim_both_seats(self):
        second_client = self.second_browser_for_creator()

        response = second_client.post("/api/games/join", json=self.invite)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json["errorCode"], "GI-002")
