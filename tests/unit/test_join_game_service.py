import hashlib
import unittest
from unittest.mock import Mock

from application.game_models import GameJoin, JoinGameResult
from application.game_storage import (
    AlreadyInGame, GameStorage, InviteUnavailable, StorageError, StorageUnavailable,
)
from application.join_game import JoinGameService


class JoinGameServiceTests(unittest.TestCase):
    def setUp(self):
        self.storage = Mock(spec_set=GameStorage)
        self.service = JoinGameService(self.storage)

    def test_redeems_only_invite_hash_and_player_id(self):
        self.storage.redeem_invite.return_value = "game"

        result = self.service.execute("private", "joining-player")

        self.assertEqual(result, JoinGameResult("game", "ready", 2))
        self.storage.redeem_invite.assert_called_once_with(
            GameJoin(hashlib.sha256(b"private").hexdigest(), "joining-player")
        )

    def test_redemption_rejections_and_failures_reach_the_caller(self):
        for failure in (AlreadyInGame, InviteUnavailable, StorageError, StorageUnavailable):
            with self.subTest(failure=failure):
                self.storage.redeem_invite.side_effect = failure

                with self.assertRaises(failure):
                    self.service.execute("invite", "player")
