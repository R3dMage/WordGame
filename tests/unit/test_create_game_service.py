import hashlib
import unittest
from unittest.mock import Mock

from application.create_game import CreateGameService
from application.creation_dependencies import IdentifierGenerator
from application.game_models import CreateGameResult, GameCreation
from application.game_storage import GameStorage, StorageError


class CreateGameServiceTests(unittest.TestCase):
    def setUp(self):
        self.storage = Mock(spec_set=GameStorage)
        identifiers = Mock(spec_set=IdentifierGenerator)
        identifiers.new_game_id.return_value = "game"
        identifiers.new_invite_code.return_value = "private"
        self.service = CreateGameService(self.storage, identifiers)

    def test_game_stores_the_creator_and_hashed_invite(self):
        self.service.execute("creator")

        self.storage.save_creation.assert_called_once_with(
            GameCreation("game", "waiting", 1, "creator", hashlib.sha256(b"private").hexdigest())
        )

    def test_creator_receives_the_original_invite(self):
        result = self.service.execute("creator")

        self.assertEqual(result, CreateGameResult("game", "waiting", 1, "private"))

    def test_save_failure_is_reported_to_the_caller(self):
        self.storage.save_creation.side_effect = StorageError

        with self.assertRaises(StorageError):
            self.service.execute("creator")
