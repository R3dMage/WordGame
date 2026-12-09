from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from application.game_models import GameCreation, GameJoin, Session
from application.game_storage import InviteUnavailable, StorageError, StorageUnavailable
from infrastructure.sqlite_game_storage import SqliteGameStorage


class JoinGameStorageTests(unittest.TestCase):
    def setUp(self):
        database_directory = TemporaryDirectory()
        self.addCleanup(database_directory.cleanup)
        self.database_path = Path(database_directory.name) / "games.sqlite3"
        self.game_storage = SqliteGameStorage(self.database_path, timeout_seconds=0)
        self.game_storage.initialize()
        self.game_storage.save_creation(GameCreation(
            "invited-game", "waiting", 1, "creator-hash", Session("creator-hash", 1_700_003_600), "invite-hash"
        ))
        self.game_join = GameJoin("invite-hash", "joining-hash", Session("joining-hash", 1_700_003_600))

    def test_busy_database_reports_retryable_failure_without_saving_session(self):
        with closing(sqlite3.connect(self.database_path)) as locked_database:
            locked_database.execute("BEGIN IMMEDIATE")

            with self.assertRaises(StorageUnavailable):
                self.game_storage.redeem_invite(self.game_join)

        self.assertIsNone(self.game_storage.find_session("joining-hash"))
        self.assertEqual(self.game_storage.redeem_invite(self.game_join), "invited-game")

    def test_ready_game_or_occupied_second_seat_cannot_be_joined_even_with_an_invite(self):
        for unavailable_reason in ("ready", "occupied"):
            with self.subTest(unavailable_reason=unavailable_reason):
                with closing(sqlite3.connect(self.database_path)) as database, database:
                    if unavailable_reason == "ready":
                        database.execute("UPDATE games SET status = 'ready'")
                    else:
                        database.execute("UPDATE games SET status = 'waiting'")
                        database.execute("INSERT INTO sessions VALUES ('creator-hash-2', 1700003600)")
                        database.execute("INSERT INTO game_seats VALUES ('invited-game', 2, 'creator-hash-2')")
                    before = database.execute("SELECT * FROM game_invites").fetchall()

                with self.assertRaises(InviteUnavailable):
                    self.game_storage.redeem_invite(self.game_join)

                self.assertIsNone(self.game_storage.find_session("joining-hash"))
                with closing(sqlite3.connect(self.database_path)) as database:
                    self.assertEqual(database.execute("SELECT * FROM game_invites").fetchall(), before)

    def test_missing_joiner_session_rolls_back_and_keeps_invite(self):
        invalid_join = GameJoin("invite-hash", "missing-session", None)

        with self.assertRaises(StorageError):
            self.game_storage.redeem_invite(invalid_join)

        with closing(sqlite3.connect(self.database_path)) as database:
            self.assertEqual(database.execute("SELECT status FROM games").fetchone()[0], "waiting")
            self.assertEqual(database.execute("SELECT seat FROM game_seats").fetchall(), [(1,)])
            self.assertEqual(database.execute("SELECT invite_hash FROM game_invites").fetchall(), [("invite-hash",)])
