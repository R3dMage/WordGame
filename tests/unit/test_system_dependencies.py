import time
import unittest
from uuid import UUID

from infrastructure.system_dependencies import SystemClock, SystemIdentifierGenerator


class SystemDependencyTests(unittest.TestCase):
    def test_clock_returns_current_time_in_whole_seconds(self):
        clock = SystemClock()
        before = int(time.time())

        current_time = clock.now()

        after = int(time.time())
        self.assertIsInstance(current_time, int)
        self.assertGreaterEqual(current_time, before)
        self.assertLessEqual(current_time, after)

    def test_player_identifiers_are_distinct_version_four_uuids(self):
        identifier_generator = SystemIdentifierGenerator()

        first_id = identifier_generator.new_player_id()
        second_id = identifier_generator.new_player_id()

        self.assertEqual(UUID(first_id).version, 4)
        self.assertEqual(UUID(second_id).version, 4)
        self.assertNotEqual(first_id, second_id)

    def test_game_identifier_is_a_version_four_uuid(self):
        identifier_generator = SystemIdentifierGenerator()

        game_id = identifier_generator.new_game_id()

        parsed_game_id = UUID(game_id)
        self.assertEqual(parsed_game_id.version, 4)

    def test_session_tokens_are_distinct_url_safe_credentials(self):
        identifier_generator = SystemIdentifierGenerator()

        first_token = identifier_generator.new_session_token()
        second_token = identifier_generator.new_session_token()

        self.assertRegex(first_token, r"^[A-Za-z0-9_-]{43}$")
        self.assertRegex(second_token, r"^[A-Za-z0-9_-]{43}$")
        self.assertNotEqual(first_token, second_token)

    def test_invite_codes_are_distinct_url_safe_credentials(self):
        identifier_generator = SystemIdentifierGenerator()

        first_invite_code = identifier_generator.new_invite_code()
        second_invite_code = identifier_generator.new_invite_code()
        session_token = identifier_generator.new_session_token()

        self.assertRegex(first_invite_code, r"^[A-Za-z0-9_-]{43}$")
        self.assertRegex(second_invite_code, r"^[A-Za-z0-9_-]{43}$")
        self.assertNotEqual(first_invite_code, second_invite_code)
        self.assertNotEqual(first_invite_code, session_token)
