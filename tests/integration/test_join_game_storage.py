from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from application.game_models import GameCreation, GameJoin
from application.game_storage import AlreadyInGame, InviteUnavailable, StorageError, StorageUnavailable
from infrastructure.sqlite_game_storage import SqliteGameStorage


class JoinGameStorageTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database_path = Path(directory.name) / "games.sqlite3"
        self.storage = SqliteGameStorage(self.database_path, timeout_seconds=0)
        self.storage.initialize()
        self.database = sqlite3.connect(self.database_path, autocommit=True)
        self.addCleanup(self.database.close)
        self.database.execute("PRAGMA foreign_keys = ON")
        self.database.execute("INSERT INTO players (id) VALUES ('creator'), ('joiner'), ('friend')")
        self.storage.save_creation(GameCreation("game", "waiting", 1, "creator", "invite-hash"))
        self.join = GameJoin("invite-hash", "joiner")

    def test_join_makes_the_game_ready(self):
        game_id = self.storage.redeem_invite(self.join)

        self.assertEqual(game_id, "game")
        self.assertEqual(self.database.execute("SELECT status FROM games").fetchone(), ("ready",))
        self.assertEqual(self.database.execute("SELECT * FROM game_invites").fetchall(), [])

    def test_creator_cannot_take_both_seats(self):
        self_join = GameJoin("invite-hash", "creator")

        with self.assertRaises(AlreadyInGame):
            self.storage.redeem_invite(self_join)

    def test_ready_game_rejects_an_outstanding_invite(self):
        self.database.execute("UPDATE games SET status = 'ready'")
        before = self.database_path.read_bytes()

        with self.assertRaises(InviteUnavailable):
            self.storage.redeem_invite(self.join)

        self.assertEqual(self.database_path.read_bytes(), before)

    def test_occupied_seat_cannot_be_reassigned(self):
        self.database.execute("INSERT INTO game_seats VALUES ('game', 2, 'friend')")
        before = self.database_path.read_bytes()

        with self.assertRaises(InviteUnavailable):
            self.storage.redeem_invite(self.join)

        self.assertEqual(self.database_path.read_bytes(), before)

    def test_missing_player_leaves_the_invite_intact(self):
        invalid_join = GameJoin("invite-hash", "missing-player")
        before = self.database_path.read_bytes()

        with self.assertRaises(StorageError):
            self.storage.redeem_invite(invalid_join)

        self.assertEqual(self.database_path.read_bytes(), before)

    def test_busy_database_leaves_the_invite_available(self):
        with closing(sqlite3.connect(self.database_path)) as database:
            database.execute("BEGIN IMMEDIATE")

            with self.assertRaises(StorageUnavailable):
                self.storage.redeem_invite(self.join)

        invites = self.database.execute("SELECT invite_hash FROM game_invites").fetchall()
        self.assertEqual(invites, [("invite-hash",)])

    def test_failed_invite_deletion_rolls_back_the_entire_join(self):
        # Deleting the invite is the last step, after assigning the seat and changing the status.
        self.database.execute("""
            CREATE TRIGGER reject_redemption BEFORE DELETE ON game_invites
            BEGIN SELECT RAISE(ABORT, 'controlled redemption failure'); END
        """)
        before = self.database_path.read_bytes()

        with self.assertRaises(StorageError):
            self.storage.redeem_invite(self.join)

        self.assertEqual(self.database_path.read_bytes(), before)

    def test_join_can_be_retried_after_storage_recovers(self):
        with closing(sqlite3.connect(self.database_path)) as database:
            database.execute("BEGIN IMMEDIATE")
            with self.assertRaises(StorageUnavailable):
                self.storage.redeem_invite(self.join)

        game_id = self.storage.redeem_invite(self.join)

        self.assertEqual(game_id, "game")
