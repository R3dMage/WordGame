import unittest
from random import Random

from application.tile_bag import TileBag


class TileBagTests(unittest.TestCase):
    def test_english_tile_counts_and_point_values(self):
        bag = TileBag()
        expected_letters_by_points = {
            0: [None, None],
            1: "A" * 9 + "E" * 12 + "I" * 9 + "O" * 8 + "NRT" * 6 + "LSU" * 4,
            2: "D" * 4 + "G" * 3,
            3: "BCMP" * 2,
            4: "FHVWY" * 2,
            5: "K",
            8: "JX",
            10: "QZ",
        }

        tiles = bag.draw(100)

        for points, expected_letters in expected_letters_by_points.items():
            letters = [tile.letter for tile in tiles if tile.points == points]
            self.assertCountEqual(letters, expected_letters, f"{points}-point tiles")

    def test_drawing_seven_tiles_leaves_ninety_three(self):
        bag = TileBag()

        rack = bag.draw(7)

        self.assertEqual(len(rack), 7)
        self.assertEqual(bag.remaining_count, 93)

    def test_each_tile_has_a_distinct_id(self):
        bag = TileBag()

        tiles = bag.draw(100)

        tile_ids = {tile.tile_id for tile in tiles}
        self.assertEqual(len(tile_ids), 100)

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
