import unittest

from application.player_rack import PlayerRack
from application.tile_models import Tile


class PlayerRackTests(unittest.TestCase):
    def test_each_rack_starts_empty(self):
        first_rack = PlayerRack()
        first_rack.add(Tile(tile_id=18, letter="E", points=1))

        second_rack = PlayerRack()

        self.assertEqual(second_rack.tiles, ())

    def test_tiles_returns_a_read_only_snapshot(self):
        rack = PlayerRack()
        blank = Tile(tile_id=99, letter=None, points=0)
        rack.add(blank)

        snapshot = rack.tiles
        rack.remove(blank.tile_id)

        self.assertEqual(snapshot, (blank,))
        self.assertEqual(rack.tiles, ())

    def test_remove_distinguishes_tiles_with_the_same_letter_by_id(self):
        rack = PlayerRack()
        first_e = Tile(tile_id=18, letter="E", points=1)
        second_e = Tile(tile_id=19, letter="E", points=1)
        rack.add(first_e)
        rack.add(second_e)

        removed_tile = rack.remove(19)

        self.assertIs(removed_tile, second_e)
        self.assertEqual(rack.tiles, (first_e,))

    def test_rejecting_an_eighth_tile_leaves_the_rack_unchanged(self):
        rack = PlayerRack()
        for tile_id in range(1, 8):
            rack.add(Tile(tile_id=tile_id, letter="A", points=1))
        original_tiles = rack.tiles
        self.assertEqual(len(original_tiles), 7)

        with self.assertRaises(RuntimeError):
            rack.add(Tile(tile_id=8, letter="A", points=1))

        self.assertEqual(rack.tiles, original_tiles)

    def test_removing_a_tile_from_a_full_rack_makes_room_for_another(self):
        rack = PlayerRack()
        for tile_id in range(1, 8):
            rack.add(Tile(tile_id=tile_id, letter="A", points=1))
        replacement = Tile(tile_id=8, letter="A", points=1)

        rack.remove(1)
        rack.add(replacement)

        tile_ids = [tile.tile_id for tile in rack.tiles]
        self.assertEqual(tile_ids, [2, 3, 4, 5, 6, 7, 8])

    def test_rejecting_a_duplicate_id_leaves_the_original_tile_on_the_rack(self):
        rack = PlayerRack()
        original = Tile(tile_id=18, letter="E", points=1)
        rack.add(original)

        with self.assertRaises(RuntimeError):
            rack.add(Tile(tile_id=18, letter="A", points=1))

        self.assertEqual(rack.tiles, (original,))

    def test_removing_a_missing_id_leaves_the_rack_unchanged(self):
        rack = PlayerRack()
        tile = Tile(tile_id=18, letter="E", points=1)
        rack.add(tile)

        with self.assertRaises(RuntimeError):
            rack.remove(19)

        self.assertEqual(rack.tiles, (tile,))
