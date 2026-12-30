import unittest
from random import Random

from application.english_tiles import ENGLISH_TILES_BY_ID
from application.tile_bag import TileBag


class TileBagTests(unittest.TestCase):
    def test_new_bag_contains_each_shared_tile_once(self):
        bag = TileBag()

        tiles = bag.draw(bag.remaining_count)

        self.assertCountEqual([tile.tile_id for tile in tiles], range(1, 101))
        for tile in tiles:
            self.assertIs(tile, ENGLISH_TILES_BY_ID[tile.tile_id])

    def test_shuffling_and_drawing_leave_other_bags_and_the_tile_set_unchanged(self):
        original_tiles = dict(ENGLISH_TILES_BY_ID)
        expected_draws = TileBag(Random(1)).draw(100)
        first_bag = TileBag(Random(1))

        second_bag = TileBag(Random(2))
        second_bag.draw(7)

        self.assertEqual(first_bag.draw(100), expected_draws)
        self.assertEqual(ENGLISH_TILES_BY_ID, original_tiles)

    def test_drawing_seven_tiles_leaves_ninety_three(self):
        bag = TileBag()

        rack = bag.draw(7)

        self.assertEqual(len(rack), 7)
        self.assertEqual(bag.remaining_count, 93)

    def test_the_random_seed_controls_the_deal(self):
        original_bag = TileBag(Random(1))
        same_seed_bag = TileBag(Random(1))
        different_seed_bag = TileBag(Random(2))

        original_rack = original_bag.draw(7)
        repeated_rack = same_seed_bag.draw(7)
        different_rack = different_seed_bag.draw(7)

        self.assertEqual(repeated_rack, original_rack)
        self.assertNotEqual(different_rack, original_rack)

    def test_draw_more_than_available(self):
        bag = TileBag()

        tiles = bag.draw(101)

        self.assertEqual(len(tiles), 100)
        self.assertEqual(bag.remaining_count, 0)

    def test_drawing_from_an_empty_bag_returns_no_tiles(self):
        bag = TileBag()
        bag.draw(100)

        tiles = bag.draw(7)

        self.assertEqual(tiles, [])

    def test_drawing_zero_leaves_the_bag_full(self):
        bag = TileBag()

        tiles = bag.draw(0)

        self.assertEqual(tiles, [])
        self.assertEqual(bag.remaining_count, 100)

    def test_negative_draw_count_is_rejected(self):
        bag = TileBag()

        with self.assertRaises(ValueError):
            bag.draw(-1)
