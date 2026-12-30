import unittest
from random import Random

from application import tile_bag
from application.english_tiles import ENGLISH_TILES_BY_ID


class TileBagTests(unittest.TestCase):
    def test_new_bag_contains_each_shared_tile_once(self):
        bag = tile_bag.create_shuffled_bag()

        tiles = bag.draw(bag.remaining_count)

        self.assertCountEqual([tile.tile_id for tile in tiles], range(1, 101))
        for tile in tiles:
            self.assertIs(tile, ENGLISH_TILES_BY_ID[tile.tile_id])

    def test_shuffling_and_drawing_leave_other_bags_and_the_tile_set_unchanged(self):
        original_tiles = dict(ENGLISH_TILES_BY_ID)
        expected_draws = tile_bag.create_shuffled_bag(Random(1)).draw(100)
        first_bag = tile_bag.create_shuffled_bag(Random(1))

        second_bag = tile_bag.create_shuffled_bag(Random(2))
        second_bag.draw(7)

        self.assertEqual(first_bag.draw(100), expected_draws)
        self.assertEqual(ENGLISH_TILES_BY_ID, original_tiles)

    def test_drawing_seven_tiles_leaves_ninety_three(self):
        bag = tile_bag.create_shuffled_bag()

        rack = bag.draw(7)

        self.assertEqual(len(rack), 7)
        self.assertEqual(bag.remaining_count, 93)

    def test_the_random_seed_controls_the_deal(self):
        original_bag = tile_bag.create_shuffled_bag(Random(1))
        same_seed_bag = tile_bag.create_shuffled_bag(Random(1))
        different_seed_bag = tile_bag.create_shuffled_bag(Random(2))

        original_rack = original_bag.draw(7)
        repeated_rack = same_seed_bag.draw(7)
        different_rack = different_seed_bag.draw(7)

        self.assertEqual(repeated_rack, original_rack)
        self.assertNotEqual(different_rack, original_rack)

    def test_remaining_tiles_is_a_read_only_snapshot_in_draw_order(self):
        saved_tiles = tuple(ENGLISH_TILES_BY_ID[tile_id] for tile_id in (42, 7, 100, 1))
        bag = tile_bag.TileBag(saved_tiles)

        snapshot = bag.remaining_tiles

        self.assertEqual(bag.remaining_count, 4)
        self.assertEqual([tile.tile_id for tile in bag.draw(3)], [42, 7, 100])
        self.assertEqual(snapshot, saved_tiles)
        self.assertEqual(bag.remaining_tiles, (ENGLISH_TILES_BY_ID[1],))

    def test_restoring_a_partially_used_bag_preserves_every_remaining_draw(self):
        original_bag = tile_bag.create_shuffled_bag(Random(1))
        original_bag.draw(7)

        restored_bag = tile_bag.TileBag(original_bag.remaining_tiles)

        self.assertEqual(restored_bag.remaining_count, 93)
        for _ in range(original_bag.remaining_count):
            original_tile = original_bag.draw(1)[0]
            restored_tile = restored_bag.draw(1)[0]
            self.assertIs(restored_tile, original_tile)
        self.assertEqual(original_bag.remaining_count, 0)
        self.assertEqual(restored_bag.remaining_count, 0)

    def test_restoring_an_empty_bag_keeps_it_empty(self):
        original_bag = tile_bag.create_shuffled_bag()
        original_bag.draw(100)

        restored_bag = tile_bag.TileBag(original_bag.remaining_tiles)

        self.assertEqual(restored_bag.remaining_count, 0)
        self.assertEqual(restored_bag.remaining_tiles, ())
        self.assertEqual(restored_bag.draw(1), [])

    def test_draw_more_than_available(self):
        bag = tile_bag.create_shuffled_bag()

        tiles = bag.draw(101)

        self.assertEqual(len(tiles), 100)
        self.assertEqual(bag.remaining_count, 0)

    def test_drawing_from_an_empty_bag_returns_no_tiles(self):
        bag = tile_bag.create_shuffled_bag()
        bag.draw(100)

        tiles = bag.draw(7)

        self.assertEqual(tiles, [])

    def test_drawing_zero_leaves_the_bag_full(self):
        bag = tile_bag.create_shuffled_bag()

        tiles = bag.draw(0)

        self.assertEqual(tiles, [])
        self.assertEqual(bag.remaining_count, 100)

    def test_negative_draw_count_is_rejected(self):
        bag = tile_bag.create_shuffled_bag()

        with self.assertRaises(ValueError):
            bag.draw(-1)
