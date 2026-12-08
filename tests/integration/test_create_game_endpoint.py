from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from startup import create_app


class CreateGameEndpointTests(unittest.TestCase):
    def setUp(self):
        database_directory = TemporaryDirectory()
        self.addCleanup(database_directory.cleanup)
        self.database_path = Path(database_directory.name) / "games.sqlite3"
        self.environment = {
            "WORDGAME_DATABASE": str(self.database_path),
            "WORDGAME_COOKIE_SECURE": "false",
        }
        self.app = create_app(self.environment)
        self.app.config["TESTING"] = True
        self.creator_client = self.app.test_client()

    def test_first_request_persists_game_seat_and_hashed_session_and_invite(self):
        creation_response = self.creator_client.post("/api/games")

        created_game = creation_response.get_json()
        session_token = self.creator_client.get_cookie("wordgame_session").value
        expected_hash = hashlib.sha256(session_token.encode()).hexdigest()
        invite_code = created_game["invite_code"]
        expected_invite_hash = hashlib.sha256(invite_code.encode()).hexdigest()
        with closing(sqlite3.connect(self.database_path)) as database:
            sessions = database.execute("SELECT token_hash FROM sessions").fetchall()
            games = database.execute("SELECT id, status FROM games").fetchall()
            seats = database.execute("SELECT game_id, seat, session_hash FROM game_seats").fetchall()
            invites = database.execute("SELECT invite_hash, game_id FROM game_invites").fetchall()
        self.assertEqual(creation_response.status_code, 201)
        self.assertEqual(created_game["status"], "waiting")
        self.assertEqual(created_game["seat"], 1)
        self.assertEqual(sessions, [(expected_hash,)])
        self.assertEqual(games, [(created_game["game_id"], "waiting")])
        self.assertEqual(seats, [(created_game["game_id"], 1, expected_hash)])
        self.assertEqual(invites, [(expected_invite_hash, created_game["game_id"])])
        self.assertNotEqual(invite_code, session_token)
        self.assertNotIn(session_token.encode(), self.database_path.read_bytes())
        self.assertNotIn(invite_code.encode(), self.database_path.read_bytes())

    def test_second_creation_reuses_session_and_keeps_both_seats(self):
        first_creation_response = self.creator_client.post("/api/games")
        self.assertEqual(first_creation_response.status_code, 201)
        first_game_id = first_creation_response.get_json()["game_id"]
        first_invite_code = first_creation_response.get_json()["invite_code"]
        original_token = self.creator_client.get_cookie("wordgame_session").value

        second_creation_response = self.creator_client.post("/api/games")

        second_game_id = second_creation_response.get_json()["game_id"]
        second_invite_code = second_creation_response.get_json()["invite_code"]
        current_token = self.creator_client.get_cookie("wordgame_session").value
        expected_hash = hashlib.sha256(original_token.encode()).hexdigest()
        with closing(sqlite3.connect(self.database_path)) as database:
            session_count = database.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
            first_seat = database.execute(
                "SELECT seat, session_hash FROM game_seats WHERE game_id = ?", (first_game_id,)
            ).fetchone()
            second_seat = database.execute(
                "SELECT seat, session_hash FROM game_seats WHERE game_id = ?", (second_game_id,)
            ).fetchone()
        self.assertEqual(second_creation_response.status_code, 201)
        self.assertNotEqual(first_game_id, second_game_id)
        self.assertEqual(current_token, original_token)
        self.assertNotEqual(first_invite_code, second_invite_code)
        self.assertNotIn("Set-Cookie", second_creation_response.headers)
        self.assertEqual(session_count, 1)
        self.assertEqual(first_seat, (1, expected_hash))
        self.assertEqual(second_seat, (1, expected_hash))
        with closing(sqlite3.connect(self.database_path)) as database:
            invites = dict(database.execute("SELECT game_id, invite_hash FROM game_invites"))
        self.assertEqual(invites, {
            first_game_id: hashlib.sha256(first_invite_code.encode()).hexdigest(),
            second_game_id: hashlib.sha256(second_invite_code.encode()).hexdigest(),
        })

    def test_restarted_application_recognizes_existing_session(self):
        first_creation_response = self.creator_client.post("/api/games")
        self.assertEqual(first_creation_response.status_code, 201)
        original_token = self.creator_client.get_cookie("wordgame_session").value
        restarted_app = create_app(self.environment)
        returning_client = restarted_app.test_client()
        returning_client.set_cookie("wordgame_session", original_token)

        second_creation_response = returning_client.post("/api/games")

        with closing(sqlite3.connect(self.database_path)) as database:
            session_count = database.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
            seat_count = database.execute("SELECT COUNT(*) FROM game_seats").fetchone()[0]
        self.assertEqual(second_creation_response.status_code, 201)
        self.assertNotIn("Set-Cookie", second_creation_response.headers)
        self.assertEqual(session_count, 1)
        self.assertEqual(seat_count, 2)

    def test_expired_session_is_replaced_without_reassigning_old_seat(self):
        first_creation_response = self.creator_client.post("/api/games")
        self.assertEqual(first_creation_response.status_code, 201)
        first_game_id = first_creation_response.get_json()["game_id"]
        original_token = self.creator_client.get_cookie("wordgame_session").value
        original_hash = hashlib.sha256(original_token.encode()).hexdigest()
        with closing(sqlite3.connect(self.database_path)) as database, database:
            database.execute("UPDATE sessions SET expires_at = 0")

        second_creation_response = self.creator_client.post("/api/games")

        replacement_token = self.creator_client.get_cookie("wordgame_session").value
        replacement_hash = hashlib.sha256(replacement_token.encode()).hexdigest()
        second_game_id = second_creation_response.get_json()["game_id"]
        with closing(sqlite3.connect(self.database_path)) as database:
            first_seat_hash = database.execute(
                "SELECT session_hash FROM game_seats WHERE game_id = ?", (first_game_id,)
            ).fetchone()[0]
            second_seat_hash = database.execute(
                "SELECT session_hash FROM game_seats WHERE game_id = ?", (second_game_id,)
            ).fetchone()[0]
        self.assertEqual(second_creation_response.status_code, 201)
        self.assertNotEqual(replacement_token, original_token)
        self.assertEqual(first_seat_hash, original_hash)
        self.assertEqual(second_seat_hash, replacement_hash)

    def post_game_with_session(self, session_token):
        returning_client = self.app.test_client()
        returning_client.set_cookie("wordgame_session", session_token)
        return returning_client.post("/api/games")

    def test_simultaneous_creations_preserve_one_session_and_every_seat(self):
        initial_creation_response = self.creator_client.post("/api/games")
        self.assertEqual(initial_creation_response.status_code, 201)
        session_token = self.creator_client.get_cookie("wordgame_session").value

        with ThreadPoolExecutor(max_workers=2) as creation_executor:
            first_creation_future = creation_executor.submit(self.post_game_with_session, session_token)
            second_creation_future = creation_executor.submit(self.post_game_with_session, session_token)
            first_creation_response = first_creation_future.result(timeout=10)
            second_creation_response = second_creation_future.result(timeout=10)

        with closing(sqlite3.connect(self.database_path)) as database:
            session_count = database.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
            game_count = database.execute("SELECT COUNT(*) FROM games").fetchone()[0]
            seat_count = database.execute("SELECT COUNT(*) FROM game_seats").fetchone()[0]
        self.assertEqual(first_creation_response.status_code, 201)
        self.assertEqual(second_creation_response.status_code, 201)
        self.assertNotEqual(first_creation_response.get_json()["game_id"], second_creation_response.get_json()["game_id"])
        self.assertEqual(session_count, 1)
        self.assertEqual(game_count, 3)
        self.assertEqual(seat_count, 3)


class StartupConfigurationTests(unittest.TestCase):
    def setUp(self):
        database_directory = TemporaryDirectory()
        self.addCleanup(database_directory.cleanup)
        self.database_path = Path(database_directory.name) / "games.sqlite3"

    def test_secure_cookies_are_enabled_when_setting_is_absent(self):
        production_app = create_app({"WORDGAME_DATABASE": str(self.database_path)})
        production_client = production_app.test_client()

        creation_response = production_client.post("/api/games", base_url="https://localhost")

        self.assertEqual(creation_response.status_code, 201)
        self.assertIn("Secure", creation_response.headers["Set-Cookie"])

    def test_explicit_true_setting_enables_secure_cookies(self):
        production_app = create_app({
            "WORDGAME_DATABASE": str(self.database_path), "WORDGAME_COOKIE_SECURE": "TRUE",
        })
        production_client = production_app.test_client()

        creation_response = production_client.post("/api/games", base_url="https://localhost")

        self.assertEqual(creation_response.status_code, 201)
        self.assertIn("Secure", creation_response.headers["Set-Cookie"])

    def test_invalid_cookie_setting_fails_before_creating_database(self):
        with self.assertRaisesRegex(ValueError, "WORDGAME_COOKIE_SECURE must be 'true' or 'false'"):
            create_app({"WORDGAME_DATABASE": str(self.database_path), "WORDGAME_COOKIE_SECURE": "maybe"})

        self.assertFalse(self.database_path.exists())

    def test_public_origin_is_used_behind_https_proxy(self):
        production_app = create_app({
            "WORDGAME_DATABASE": str(self.database_path),
            "WORDGAME_PUBLIC_ORIGIN": "https://wordgame.example",
        })
        production_client = production_app.test_client()

        creation_response = production_client.post(
            "/api/games", headers={"Origin": "https://wordgame.example"}
        )

        self.assertEqual(creation_response.status_code, 201)
