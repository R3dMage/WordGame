import unittest

from application.identity_models import NewSessionCookie, Player, PlayerIdentity


class IdentityModelTests(unittest.TestCase):
    def test_player_can_start_without_a_display_name(self):
        self.assertIsNone(Player("player-1").display_name)

    def test_recognized_player_needs_no_new_cookie(self):
        self.assertIsNone(PlayerIdentity("player-1").new_cookie)

    def test_identity_representation_omits_private_cookie_token(self):
        cookie = NewSessionCookie("private-token", max_age_seconds=60)
        identity = PlayerIdentity("player-1", new_cookie=cookie)

        self.assertNotIn(cookie.token, repr(identity))
