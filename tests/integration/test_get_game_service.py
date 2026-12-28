from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from application.create_game import CreateGameService
from application.game_models import GetGameResult
from application.get_game import GameUnavailable, GetGameService
from application.join_game import JoinGameService
from infrastructure.sqlite_game_storage import SqliteGameStorage
from infrastructure.system_dependencies import SystemIdentifierGenerator


class GetGameServiceIntegrationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database_path = Path(directory.name) / "games.sqlite3"
        self.storage = SqliteGameStorage(self.database_path)
        self.storage.initialize()
        with closing(sqlite3.connect(self.database_path, autocommit=True)) as database:
            database.execute("INSERT INTO players (id) VALUES ('creator'), ('joiner')")

        self.create_service = CreateGameService(self.storage, SystemIdentifierGenerator())
        self.get_service = GetGameService(self.storage)
        self.game = self.create_service.execute("creator")

    def test_reading_a_waiting_game_leaves_it_unchanged(self):
        before = self.database_path.read_bytes()

        result = self.get_service.execute(self.game.game_id, "creator")

        self.assertEqual(result, GetGameResult(self.game.game_id, "waiting", 1))
        self.assertEqual(self.database_path.read_bytes(), before)

    def test_each_player_reads_their_own_seat(self):
        join_service = JoinGameService(self.storage)
        join_service.execute(self.game.invite_code, "joiner")
        before = self.database_path.read_bytes()

        for player_id, seat in (("creator", 1), ("joiner", 2)):
            with self.subTest(player_id=player_id):
                result = self.get_service.execute(self.game.game_id, player_id)

                self.assertEqual(result, GetGameResult(self.game.game_id, "ready", seat))
                self.assertEqual(self.database_path.read_bytes(), before)

    def test_both_games_remain_accessible_after_reopening_storage(self):
        second_game = self.create_service.execute("creator")
        reopened_storage = SqliteGameStorage(self.database_path)
        reopened_storage.initialize()
        returning_service = GetGameService(reopened_storage)

        for game_id in (self.game.game_id, second_game.game_id):
            with self.subTest(game_id=game_id):
                result = returning_service.execute(game_id, "creator")

                self.assertEqual(result, GetGameResult(game_id, "waiting", 1))

    def test_rejected_reads_leave_storage_unchanged(self):
        before = self.database_path.read_bytes()

        for game_id, player_id in (("missing-game", "creator"), (self.game.game_id, "joiner")):
            with self.subTest(game_id=game_id):
                with self.assertRaises(GameUnavailable):
                    self.get_service.execute(game_id, player_id)

                self.assertEqual(self.database_path.read_bytes(), before)
