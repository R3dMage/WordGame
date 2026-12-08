from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from startup import create_app


class JoinGameEndpointTests(unittest.TestCase):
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
        self.joining_client = self.app.test_client()
        self.created_game = self.creator_client.post("/api/games").get_json()

    def database_snapshot(self):
        with closing(sqlite3.connect(self.database_path)) as database:
            return {
                "sessions": database.execute("SELECT * FROM sessions ORDER BY token_hash").fetchall(),
                "games": database.execute("SELECT * FROM games ORDER BY id").fetchall(),
                "seats": database.execute("SELECT * FROM game_seats ORDER BY game_id, seat").fetchall(),
                "invites": database.execute("SELECT * FROM game_invites ORDER BY invite_hash").fetchall(),
            }

    def join_game(self, joining_client, invite_code=None):
        return joining_client.post(
            "/api/games/join",
            json={"invite_code": self.created_game["invite_code"] if invite_code is None else invite_code},
        )

    def test_new_visitor_joins_same_game_and_survives_restart_without_raw_credentials_in_storage(self):
        creator_token = self.creator_client.get_cookie("wordgame_session").value

        response = self.join_game(self.joining_client)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {
            "game_id": self.created_game["game_id"], "status": "ready", "seat": 2,
        })
        joining_token = self.joining_client.get_cookie("wordgame_session").value
        joining_hash = hashlib.sha256(joining_token.encode()).hexdigest()
        snapshot = self.database_snapshot()
        self.assertEqual(len(snapshot["sessions"]), 2)
        self.assertEqual(snapshot["games"], [(self.created_game["game_id"], "ready")])
        self.assertEqual(snapshot["seats"], [
            (self.created_game["game_id"], 1, hashlib.sha256(creator_token.encode()).hexdigest()),
            (self.created_game["game_id"], 2, joining_hash),
        ])
        self.assertEqual(snapshot["invites"], [])
        database_bytes = self.database_path.read_bytes()
        for credential in (creator_token, joining_token, self.created_game["invite_code"]):
            self.assertNotIn(credential.encode(), database_bytes)

        restarted_app = create_app(self.environment)
        returning_client = restarted_app.test_client()
        returning_client.set_cookie("wordgame_session", joining_token)
        creation_response = returning_client.post("/api/games")

        self.assertEqual(creation_response.status_code, 201)
        self.assertNotIn("Set-Cookie", creation_response.headers)
        self.assertEqual(len(self.database_snapshot()["sessions"]), 2)
        self.assertIn((self.created_game["game_id"], 2, joining_hash), self.database_snapshot()["seats"])

    def test_existing_session_keeps_its_other_game_and_cookie(self):
        other_game = self.joining_client.post("/api/games").get_json()
        original_token = self.joining_client.get_cookie("wordgame_session").value

        response = self.join_game(self.joining_client)

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Set-Cookie", response.headers)
        self.assertEqual(self.joining_client.get_cookie("wordgame_session").value, original_token)
        snapshot = self.database_snapshot()
        self.assertEqual(len(snapshot["sessions"]), 2)
        session_hash = hashlib.sha256(original_token.encode()).hexdigest()
        self.assertIn((other_game["game_id"], 1, session_hash), snapshot["seats"])
        self.assertIn((self.created_game["game_id"], 2, session_hash), snapshot["seats"])
        self.assertEqual(len(snapshot["invites"]), 1)

    def test_self_join_changes_nothing_and_leaves_invite_usable_by_friend(self):
        before_join = self.database_snapshot()

        response = self.join_game(self.creator_client)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["errorCode"], "GI-002")
        self.assertNotIn("Set-Cookie", response.headers)
        self.assertEqual(self.database_snapshot(), before_join)
        self.assertEqual(self.join_game(self.joining_client).status_code, 200)

    def test_unknown_and_invalid_invites_leave_no_session_or_cookie(self):
        for invite_code, status in (("unknown-invite", 404), ("not valid", 400)):
            with self.subTest(invite_code=invite_code):
                before_join = self.database_snapshot()

                response = self.join_game(self.joining_client, invite_code)

                self.assertEqual(response.status_code, status)
                self.assertNotIn("Set-Cookie", response.headers)
                self.assertIsNone(self.joining_client.get_cookie("wordgame_session"))
                self.assertEqual(self.database_snapshot(), before_join)

    def test_redeemed_invite_cannot_be_reused_by_winner_or_a_third_browser(self):
        self.assertEqual(self.join_game(self.joining_client).status_code, 200)
        third_client = self.app.test_client()
        before_retries = self.database_snapshot()

        winner_response = self.join_game(self.joining_client)
        third_response = self.join_game(third_client)

        self.assertEqual(winner_response.status_code, 404)
        self.assertEqual(third_response.status_code, 404)
        self.assertEqual(winner_response.get_json(), third_response.get_json())
        self.assertNotIn("Set-Cookie", winner_response.headers)
        self.assertNotIn("Set-Cookie", third_response.headers)
        self.assertEqual(self.database_snapshot(), before_retries)

    def test_failed_join_preserves_an_expired_cookie_and_success_replaces_it(self):
        other_game = self.joining_client.post("/api/games").get_json()
        expired_token = self.joining_client.get_cookie("wordgame_session").value
        expired_hash = hashlib.sha256(expired_token.encode()).hexdigest()
        with closing(sqlite3.connect(self.database_path)) as database, database:
            database.execute("UPDATE sessions SET expires_at = 0 WHERE token_hash = ?", (expired_hash,))
        before_failure = self.database_snapshot()

        failed_response = self.join_game(self.joining_client, "unknown-invite")

        self.assertEqual(failed_response.status_code, 404)
        self.assertNotIn("Set-Cookie", failed_response.headers)
        self.assertEqual(self.joining_client.get_cookie("wordgame_session").value, expired_token)
        self.assertEqual(self.database_snapshot(), before_failure)

        successful_response = self.join_game(self.joining_client)

        self.assertEqual(successful_response.status_code, 200)
        self.assertNotEqual(self.joining_client.get_cookie("wordgame_session").value, expired_token)
        self.assertIn((other_game["game_id"], 1, expired_hash), self.database_snapshot()["seats"])

    def test_late_failure_rolls_back_session_seat_status_and_invite_then_allows_retry(self):
        with closing(sqlite3.connect(self.database_path)) as database, database:
            database.execute("""
                CREATE TRIGGER reject_redemption BEFORE DELETE ON game_invites
                BEGIN SELECT RAISE(ABORT, 'controlled redemption failure'); END
            """)
        before_failure = self.database_snapshot()

        with self.assertLogs(self.app.logger, level="ERROR"):
            failed_response = self.join_game(self.joining_client)

        self.assertEqual(failed_response.status_code, 500)
        self.assertEqual(failed_response.get_json()["errorCode"], "ST-002")
        self.assertNotIn("Set-Cookie", failed_response.headers)
        self.assertEqual(self.database_snapshot(), before_failure)
        with closing(sqlite3.connect(self.database_path)) as database, database:
            database.execute("DROP TRIGGER reject_redemption")

        self.assertEqual(self.join_game(self.joining_client).status_code, 200)

    def test_simultaneous_joiners_get_exactly_one_seat_and_one_new_session(self):
        start_barrier = Barrier(2)

        def submit_join():
            joining_client = self.app.test_client()
            start_barrier.wait(timeout=5)
            response = self.join_game(joining_client)
            return response.status_code, response.headers.get("Set-Cookie")

        with ThreadPoolExecutor(max_workers=2) as join_executor:
            futures = [join_executor.submit(submit_join) for _ in range(2)]
            results = [future.result(timeout=10) for future in futures]

        self.assertEqual(sorted(status for status, cookie in results), [200, 404])
        self.assertIsNone(next(cookie for status, cookie in results if status == 404))
        snapshot = self.database_snapshot()
        self.assertEqual(len(snapshot["sessions"]), 2)
        self.assertEqual(len(snapshot["seats"]), 2)
        self.assertEqual(snapshot["games"], [(self.created_game["game_id"], "ready")])
        self.assertEqual(snapshot["invites"], [])
