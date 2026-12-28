from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from startup import create_app


class CreateGameEndpointTests(unittest.TestCase):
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
        self.database = sqlite3.connect(self.database_path, autocommit=True)
        self.addCleanup(self.database.close)

    def creator_token(self):
        return self.creator_client.get_cookie("wordgame_session").value

    def player_for_token(self, token):
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        row = self.database.execute(
            "SELECT player_id FROM sessions WHERE token_hash = ?", (token_hash,)
        ).fetchone()
        return row[0]

    def test_first_game_belongs_to_the_new_player(self):
        response = self.creator_client.post("/api/games")

        game_id = response.json["game_id"]
        player_id = self.player_for_token(self.creator_token())
        seats = self.database.execute("SELECT game_id, seat, player_id FROM game_seats").fetchall()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(seats, [(game_id, 1, player_id)])
        self.assertNotEqual(player_id, self.creator_token())

    def test_session_stores_the_token_hash(self):
        self.creator_client.post("/api/games")

        expected_hash = hashlib.sha256(self.creator_token().encode()).hexdigest()
        stored_hashes = self.database.execute("SELECT token_hash FROM sessions").fetchall()
        self.assertEqual(stored_hashes, [(expected_hash,)])

    def test_raw_credentials_stay_out_of_the_database(self):
        response = self.creator_client.post("/api/games")

        token = self.creator_token().encode()
        invite = response.json["invite_code"].encode()
        contents = self.database_path.read_bytes()
        self.assertNotEqual(invite, token)
        self.assertNotIn(token, contents)
        self.assertNotIn(invite, contents)

    def test_creating_another_game_keeps_the_same_player(self):
        first = self.creator_client.post("/api/games").json
        original_player = self.player_for_token(self.creator_token())

        second = self.creator_client.post("/api/games").json

        seats = self.database.execute("SELECT game_id, seat, player_id FROM game_seats")
        self.assertNotEqual(first["game_id"], second["game_id"])
        self.assertCountEqual(seats, [
            (first["game_id"], 1, original_player),
            (second["game_id"], 1, original_player),
        ])
        self.assertEqual(self.database.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 1)

    def test_each_game_gets_its_own_invite(self):
        first = self.creator_client.post("/api/games").json

        second = self.creator_client.post("/api/games").json

        invites = dict(self.database.execute("SELECT game_id, invite_hash FROM game_invites"))
        self.assertNotEqual(first["invite_code"], second["invite_code"])
        self.assertEqual(invites[first["game_id"]], hashlib.sha256(first["invite_code"].encode()).hexdigest())
        self.assertEqual(invites[second["game_id"]], hashlib.sha256(second["invite_code"].encode()).hexdigest())

    def test_restarted_application_recognizes_existing_session(self):
        self.creator_client.post("/api/games")
        returning_client = create_app(self.environment).test_client()
        returning_client.set_cookie("wordgame_session", self.creator_token())

        response = returning_client.post("/api/games")

        self.assertEqual(response.status_code, 201)
        self.assertNotIn("Set-Cookie", response.headers)
        self.assertEqual(self.database.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 1)
        self.assertEqual(self.database.execute("SELECT COUNT(*) FROM game_seats").fetchone()[0], 2)

    def test_expired_session_does_not_transfer_the_original_seat(self):
        first = self.creator_client.post("/api/games").json
        original_player = self.player_for_token(self.creator_token())
        self.database.execute("UPDATE sessions SET expires_at = 0")

        second = self.creator_client.post("/api/games").json

        new_player = self.player_for_token(self.creator_token())
        owners = dict(self.database.execute("SELECT game_id, player_id FROM game_seats"))
        self.assertNotEqual(new_player, original_player)
        self.assertEqual(owners, {first["game_id"]: original_player, second["game_id"]: new_player})

    def create_with_existing_session(self, token):
        returning_client = self.app.test_client()
        returning_client.set_cookie("wordgame_session", token)
        return returning_client.post("/api/games")

    def test_simultaneous_creations_keep_all_three_games(self):
        original = self.creator_client.post("/api/games").json
        token = self.creator_token()

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(self.create_with_existing_session, token)
            second = executor.submit(self.create_with_existing_session, token)
            responses = [first.result(timeout=10), second.result(timeout=10)]

        game_ids = [original["game_id"], responses[0].json["game_id"], responses[1].json["game_id"]]
        player_id = self.player_for_token(token)
        seats = self.database.execute("SELECT game_id, player_id FROM game_seats")
        self.assertEqual([response.status_code for response in responses], [201, 201])
        self.assertEqual(len(set(game_ids)), 3)
        self.assertCountEqual(seats, [(game_id, player_id) for game_id in game_ids])
        self.assertEqual(self.database.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 1)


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
