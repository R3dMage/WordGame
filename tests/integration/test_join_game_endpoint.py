from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from startup import create_app


class JoinGameEndpointTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database_path = Path(directory.name) / "games.sqlite3"
        self.app = create_app({
            "WORDGAME_DATABASE": str(self.database_path),
            "WORDGAME_COOKIE_SECURE": "false",
        })
        self.app.testing = True
        self.database = sqlite3.connect(self.database_path, autocommit=True)
        self.addCleanup(self.database.close)

        self.creator_client = self.app.test_client()
        self.joining_client = self.app.test_client()
        game = self.creator_client.post("/api/games").json
        self.game_id = game["game_id"]
        self.invite_code = game["invite_code"]

    def join(self, client, invite_code):
        return client.post("/api/games/join", json={"invite_code": invite_code})

    def player_id_for(self, client):
        token = client.get_cookie("wordgame_session").value
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        row = self.database.execute(
            "SELECT player_id FROM sessions WHERE token_hash = ?", (token_hash,)
        ).fetchone()
        return row[0]

    def expire_session(self, client):
        player_id = self.player_id_for(client)
        self.database.execute("UPDATE sessions SET expires_at = 0 WHERE player_id = ?", (player_id,))

    def test_joiner_gets_seat_two(self):
        response = self.join(self.joining_client, self.invite_code)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"game_id": self.game_id, "status": "ready", "seat": 2})

    def test_join_preserves_the_creator_seat(self):
        creator_id = self.player_id_for(self.creator_client)

        self.join(self.joining_client, self.invite_code)

        seats = self.database.execute("SELECT seat, player_id FROM game_seats ORDER BY seat").fetchall()
        self.assertEqual(seats, [(1, creator_id), (2, self.player_id_for(self.joining_client))])

    def test_join_keeps_the_players_other_game(self):
        other_game = self.joining_client.post("/api/games").json
        player_id = self.player_id_for(self.joining_client)

        self.join(self.joining_client, self.invite_code)

        seats = self.database.execute("SELECT game_id, seat FROM game_seats WHERE player_id = ?", (player_id,))
        self.assertCountEqual(seats, [(other_game["game_id"], 1), (self.game_id, 2)])
        self.assertEqual(self.player_id_for(self.joining_client), player_id)

    def test_join_consumes_only_the_invite_used(self):
        other_game = self.joining_client.post("/api/games").json

        self.join(self.joining_client, self.invite_code)

        invites = self.database.execute("SELECT game_id FROM game_invites").fetchall()
        self.assertEqual(invites, [(other_game["game_id"],)])

    def test_creator_cannot_join_their_own_game(self):
        before = self.database_path.read_bytes()

        response = self.join(self.creator_client, self.invite_code)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json["errorCode"], "GI-002")
        self.assertEqual(self.database_path.read_bytes(), before)

    def test_friend_can_join_after_creator_tried_the_invite(self):
        self.join(self.creator_client, self.invite_code)

        response = self.join(self.joining_client, self.invite_code)

        self.assertEqual(response.status_code, 200)

    def test_malformed_code_creates_no_player(self):
        before = self.database_path.read_bytes()

        response = self.join(self.joining_client, "not valid")

        self.assertEqual(response.status_code, 400)
        self.assertNotIn("Set-Cookie", response.headers)
        self.assertEqual(self.database_path.read_bytes(), before)

    def test_unknown_invite_still_gives_a_new_player_a_session(self):
        response = self.join(self.joining_client, "unknown")

        self.assertEqual(response.status_code, 404)
        self.assertIn("Set-Cookie", response.headers)
        self.assertNotEqual(self.player_id_for(self.joining_client), self.player_id_for(self.creator_client))

    def test_unknown_invite_replaces_an_expired_cookie(self):
        self.joining_client.post("/api/games")
        expired_token = self.joining_client.get_cookie("wordgame_session").value
        self.expire_session(self.joining_client)

        response = self.join(self.joining_client, "unknown")

        self.assertEqual(response.status_code, 404)
        self.assertNotEqual(self.joining_client.get_cookie("wordgame_session").value, expired_token)

    def test_retry_uses_the_replacement_cookie(self):
        self.joining_client.post("/api/games")
        self.expire_session(self.joining_client)
        self.join(self.joining_client, "unknown")
        replacement_token = self.joining_client.get_cookie("wordgame_session").value

        response = self.join(self.joining_client, self.invite_code)

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Set-Cookie", response.headers)
        self.assertEqual(self.joining_client.get_cookie("wordgame_session").value, replacement_token)

    def test_retry_does_not_create_another_player(self):
        self.join(self.joining_client, "unknown")
        player_id = self.player_id_for(self.joining_client)

        self.join(self.joining_client, self.invite_code)

        seat_two = self.database.execute("SELECT player_id FROM game_seats WHERE seat = 2").fetchone()
        self.assertEqual(seat_two, (player_id,))
        self.assertEqual(self.database.execute("SELECT COUNT(*) FROM players").fetchone()[0], 2)
        self.assertEqual(self.database.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 2)

    def test_joiner_cannot_reuse_a_redeemed_invite(self):
        self.join(self.joining_client, self.invite_code)
        before = self.database_path.read_bytes()

        response = self.join(self.joining_client, self.invite_code)

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json["errorCode"], "GI-001")
        self.assertNotIn("Set-Cookie", response.headers)
        self.assertEqual(self.database_path.read_bytes(), before)

    def test_third_browser_cannot_reuse_a_redeemed_invite(self):
        self.join(self.joining_client, self.invite_code)
        third_client = self.app.test_client()

        response = self.join(third_client, self.invite_code)

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json["errorCode"], "GI-001")
        self.assertIn("Set-Cookie", response.headers)
        self.assertEqual(self.database.execute("SELECT COUNT(*) FROM game_seats").fetchone()[0], 2)

    def block_invite_deletion(self):
        # Fail the final game write, after the player has already been saved.
        self.database.execute("""
            CREATE TRIGGER reject_redemption BEFORE DELETE ON game_invites
            BEGIN SELECT RAISE(ABORT, 'controlled redemption failure'); END
        """)

    def test_database_failure_during_join_keeps_the_new_player(self):
        self.block_invite_deletion()

        with self.assertLogs(self.app.logger, level="ERROR"):
            response = self.join(self.joining_client, self.invite_code)

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json["errorCode"], "ST-002")
        self.assertIn("Set-Cookie", response.headers)
        self.assertIsNotNone(self.player_id_for(self.joining_client))

    def test_player_can_retry_after_the_database_recovers(self):
        self.block_invite_deletion()
        with self.assertLogs(self.app.logger, level="ERROR"):
            self.join(self.joining_client, self.invite_code)
        original_player = self.player_id_for(self.joining_client)
        self.database.execute("DROP TRIGGER reject_redemption")

        response = self.join(self.joining_client, self.invite_code)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.player_id_for(self.joining_client), original_player)

    def join_at_same_time(self, start):
        client = self.app.test_client()
        start.wait(timeout=5)
        return self.join(client, self.invite_code)

    def test_only_one_browser_can_claim_the_last_seat(self):
        start = Barrier(2)

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(self.join_at_same_time, start)
            second = executor.submit(self.join_at_same_time, start)
            responses = [first.result(timeout=10), second.result(timeout=10)]

        self.assertCountEqual([response.status_code for response in responses], [200, 404])
        for response in responses:
            self.assertIn("Set-Cookie", response.headers)
        self.assertEqual(self.database.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 3)
        self.assertEqual(self.database.execute("SELECT COUNT(*) FROM game_seats").fetchone()[0], 2)
