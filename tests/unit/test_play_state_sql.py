import unittest

from infrastructure.sqlite_game_storage import UPDATE_PLAY_STATE


class PlayStateSqlTests(unittest.TestCase):
    def test_update_checks_the_game_and_version_in_the_write_itself(self):
        # A separate version check in Python could go stale before the write.
        self.assertIn("WHERE game_id = ? AND version = ?", UPDATE_PLAY_STATE)
