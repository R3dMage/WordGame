import unittest
from dataclasses import FrozenInstanceError

from application.english_tiles import ENGLISH_TILES_BY_ID
from application.tile_models import Tile


class EnglishTileTests(unittest.TestCase):
    def test_each_id_keeps_its_original_letter_and_points(self):
        # The original bag assigned IDs in this order, including both blanks.
        expected_faces = (
            [("A", 1)] * 9
            + [("B", 3)] * 2
            + [("C", 3)] * 2
            + [("D", 2)] * 4
            + [("E", 1)] * 12
            + [("F", 4)] * 2
            + [("G", 2)] * 3
            + [("H", 4)] * 2
            + [("I", 1)] * 9
            + [("J", 8)]
            + [("K", 5)]
            + [("L", 1)] * 4
            + [("M", 3)] * 2
            + [("N", 1)] * 6
            + [("O", 1)] * 8
            + [("P", 3)] * 2
            + [("Q", 10)]
            + [("R", 1)] * 6
            + [("S", 1)] * 4
            + [("T", 1)] * 6
            + [("U", 1)] * 4
            + [("V", 4)] * 2
            + [("W", 4)] * 2
            + [("X", 8)]
            + [("Y", 4)] * 2
            + [("Z", 10)]
            + [(None, 0)] * 2
        )

        self.assertEqual(len(expected_faces), 100)
        self.assertCountEqual(ENGLISH_TILES_BY_ID, range(1, 101))
        for tile_id, (letter, points) in enumerate(expected_faces, start=1):
            with self.subTest(tile_id=tile_id):
                expected_tile = Tile(tile_id=tile_id, letter=letter, points=points)
                self.assertEqual(ENGLISH_TILES_BY_ID[tile_id], expected_tile)

    def test_shared_tiles_cannot_be_replaced(self):
        with self.assertRaises(TypeError):
            ENGLISH_TILES_BY_ID[18] = ENGLISH_TILES_BY_ID[19]

    def test_shared_tiles_cannot_be_modified(self):
        with self.assertRaises(FrozenInstanceError):
            ENGLISH_TILES_BY_ID[18].points = 2
