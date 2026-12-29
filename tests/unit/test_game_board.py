import unittest

from application.game_board import GameBoard
from application.tile_models import Tile


class GameBoardTests(unittest.TestCase):
    def test_all_225_squares_start_empty(self):
        board = GameBoard()

        for row in range(15):
            for column in range(15):
                self.assertIsNone(board.tile_at(row, column))

    def test_placing_a_tile_only_occupies_the_requested_square(self):
        board = GameBoard()
        tile = Tile(tile_id=18, letter="E", points=1)

        board.place(tile, row=7, column=7)

        self.assertIs(board.tile_at(7, 7), tile)
        self.assertIsNone(board.tile_at(7, 8))
        self.assertIsNone(board.tile_at(8, 7))

    def test_distinct_tiles_with_the_same_letter_can_occupy_all_four_corners(self):
        board = GameBoard()
        corner_tiles = {
            (0, 0): Tile(tile_id=1, letter="A", points=1),
            (0, 14): Tile(tile_id=2, letter="A", points=1),
            (14, 0): Tile(tile_id=3, letter="A", points=1),
            (14, 14): Tile(tile_id=4, letter="A", points=1),
        }

        for (row, column), tile in corner_tiles.items():
            board.place(tile, row, column)

        for (row, column), tile in corner_tiles.items():
            self.assertIs(board.tile_at(row, column), tile)

    def test_placed_tile_cannot_be_overwritten(self):
        board = GameBoard()
        blank = Tile(tile_id=99, letter=None, points=0)
        other_tile = Tile(tile_id=18, letter="E", points=1)
        board.place(blank, 7, 7)

        with self.assertRaises(RuntimeError):
            board.place(other_tile, 7, 7)

        self.assertIs(board.tile_at(7, 7), blank)

    def test_rejecting_a_duplicate_tile_id_leaves_both_squares_unchanged(self):
        board = GameBoard()
        original = Tile(tile_id=18, letter="E", points=1)
        board.place(original, 7, 7)

        with self.assertRaises(RuntimeError):
            board.place(Tile(tile_id=18, letter="A", points=1), 7, 8)

        self.assertIs(board.tile_at(7, 7), original)
        self.assertIsNone(board.tile_at(7, 8))

    def test_cannot_read_or_place_outside_any_edge(self):
        board = GameBoard()
        tile = Tile(tile_id=18, letter="E", points=1)

        for row, column in [(-1, 7), (15, 7), (7, -1), (7, 15)]:
            with self.subTest(row=row, column=column):
                with self.assertRaises(RuntimeError):
                    board.tile_at(row, column)
                with self.assertRaises(RuntimeError):
                    board.place(tile, row, column)

    def test_separate_boards_can_use_the_same_square_and_tile_id(self):
        first_board = GameBoard()
        second_board = GameBoard()
        first_tile = Tile(tile_id=18, letter="E", points=1)
        second_tile = Tile(tile_id=18, letter="E", points=1)

        first_board.place(first_tile, 7, 7)
        second_board.place(second_tile, 7, 7)

        self.assertIs(first_board.tile_at(7, 7), first_tile)
        self.assertIs(second_board.tile_at(7, 7), second_tile)
