import unittest
from unittest.mock import Mock

from application.game_models import GameLookupResult, GetGameResult
from application.game_storage import GameStorage, StorageError, StorageUnavailable
from application.get_game import GameUnavailable, GetGameService


class GetGameServiceTests(unittest.TestCase):
    def setUp(self):
        self.storage = Mock(spec_set=GameStorage)
        self.service = GetGameService(self.storage)

    def test_member_receives_their_own_seat(self):
        self.storage.find_game_for_player.return_value = GameLookupResult("game", "ready", 2)

        result = self.service.execute("game", "player")

        self.assertEqual(result, GetGameResult("game", "ready", 2))
        self.storage.find_game_for_player.assert_called_once_with("game", "player")

    def test_missing_game_has_a_distinct_internal_reason(self):
        self.storage.find_game_for_player.return_value = None

        with self.assertRaises(GameUnavailable) as error:
            self.service.execute("game", "player")

        self.assertEqual(error.exception.reason, "missing_game")

    def test_player_without_a_seat_cannot_read_the_game(self):
        self.storage.find_game_for_player.return_value = GameLookupResult("game", "ready", None)

        with self.assertRaises(GameUnavailable) as error:
            self.service.execute("game", "stranger")

        self.assertEqual(error.exception.reason, "not_in_game")

    def test_storage_failure_reaches_the_caller(self):
        for failure in (StorageError, StorageUnavailable):
            with self.subTest(failure=failure):
                self.storage.find_game_for_player.side_effect = failure

                with self.assertRaises(failure):
                    self.service.execute("game", "player")
