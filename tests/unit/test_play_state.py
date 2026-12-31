import unittest

from application import play_state
from application.english_tiles import ENGLISH_TILES_BY_ID
from application.play_state import SavedPlacement, SavedPlayer


# The saved BET position from issue #22, including the exact order of future draws.
BET_PLACEMENTS = (
    SavedPlacement(row=7, column=7, tile_id=10),
    SavedPlacement(row=7, column=8, tile_id=18),
    SavedPlacement(row=7, column=9, tile_id=81),
)
SEAT_ONE = SavedPlayer(seat=1, score=8, rack_tile_ids=(19, 3, 14, 35, 51, 73, 83))
SEAT_TWO = SavedPlayer(seat=2, score=5, rack_tile_ids=(21, 12, 54, 99, 5, 62, 78))
BAG_TILE_IDS = (
    42, 7, 100, 1, 2, 4, 6, 8, 9, 11, 13, 15, 16, 17,
    20, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34,
    36, 37, 38, 39, 40, 41, 43, 44, 45, 46, 47, 48, 49, 50,
    52, 53, 55, 56, 57, 58, 59, 60, 61, 63, 64, 65, 66, 67,
    68, 69, 70, 71, 72, 74, 75, 76, 77, 79, 80, 82, 84, 85,
    86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98,
)


def restore_example(
    *,
    placements=BET_PLACEMENTS,
    players=(SEAT_ONE, SEAT_TWO),
    bag_tile_ids=BAG_TILE_IDS,
    current_seat=1,
):
    return play_state.restore_play_state(
        placements=placements,
        players=players,
        bag_tile_ids=bag_tile_ids,
        current_seat=current_seat,
        last_activity_at=1_800_000_000,
        version=4,
    )


class PlayStateTests(unittest.TestCase):
    def test_restores_bet_at_the_original_squares_and_preserves_turn_metadata(self):
        game = restore_example()

        self.assertIs(game.board.tile_at(7, 7), ENGLISH_TILES_BY_ID[10])
        self.assertIs(game.board.tile_at(7, 8), ENGLISH_TILES_BY_ID[18])
        self.assertIs(game.board.tile_at(7, 9), ENGLISH_TILES_BY_ID[81])
        self.assertEqual(game.current_seat, 1)
        self.assertEqual(game.last_activity_at, 1_800_000_000)
        self.assertEqual(game.version, 4)

    def test_each_seat_keeps_its_score_and_rack_regardless_of_player_order(self):
        game = restore_example(players=(SEAT_TWO, SEAT_ONE))

        for saved_player in (SEAT_ONE, SEAT_TWO):
            player = game.players_by_seat[saved_player.seat]
            self.assertEqual(player.score, saved_player.score)
            rack_ids = tuple(tile.tile_id for tile in player.rack.tiles)
            self.assertEqual(rack_ids, saved_player.rack_tile_ids)

    def test_restores_all_83_draws_in_order(self):
        game = restore_example()

        self.assertEqual(game.bag.remaining_count, 83)
        self.assertEqual([tile.tile_id for tile in game.bag.draw(3)], [42, 7, 100])
        remaining_draws = game.bag.draw(80)
        self.assertEqual(tuple(tile.tile_id for tile in remaining_draws), BAG_TILE_IDS[3:])

    def test_every_shared_tile_occurs_exactly_once_across_board_racks_and_bag(self):
        game = restore_example()

        tiles = list(game.bag.remaining_tiles)
        for player in game.players_by_seat.values():
            tiles.extend(player.rack.tiles)
        for row in range(game.board.SIZE):
            for column in range(game.board.SIZE):
                tile = game.board.tile_at(row, column)
                if tile is not None:
                    tiles.append(tile)

        self.assertCountEqual([tile.tile_id for tile in tiles], range(1, 101))
        for tile in tiles:
            self.assertIs(tile, ENGLISH_TILES_BY_ID[tile.tile_id])

    def test_creator_can_have_played_be_before_seat_two_is_occupied(self):
        # The T and the second player's tiles are still in the bag.
        game = play_state.restore_play_state(
            placements=BET_PLACEMENTS[:2],
            players=(SEAT_ONE,),
            bag_tile_ids=BAG_TILE_IDS + (81,) + SEAT_TWO.rack_tile_ids,
            current_seat=2,
            last_activity_at=1_799_999_900,
            version=2,
        )

        self.assertEqual(game.current_seat, 2)
        self.assertEqual(game.last_activity_at, 1_799_999_900)
        self.assertEqual(game.version, 2)
        self.assertEqual(set(game.players_by_seat), {1})
        creator_state = game.players_by_seat[1]
        self.assertEqual(creator_state.score, 8)
        rack_ids = tuple(tile.tile_id for tile in creator_state.rack.tiles)
        self.assertEqual(rack_ids, SEAT_ONE.rack_tile_ids)
        self.assertIsNone(game.board.tile_at(7, 9))
        self.assertEqual(game.bag.remaining_count, 91)

    def test_rejects_missing_tiles_and_identifies_them(self):
        with self.assertRaisesRegex(ValueError, "Missing tile IDs.*7.*42"):
            restore_example(bag_tile_ids=BAG_TILE_IDS[2:])

    def test_rejects_an_unknown_tile_id(self):
        with self.assertRaisesRegex(ValueError, "Unknown tile ID 101"):
            restore_example(bag_tile_ids=(101,) + BAG_TILE_IDS[1:])

    def test_rejects_a_boolean_in_place_of_tile_one(self):
        bag_tile_ids = tuple(True if tile_id == 1 else tile_id for tile_id in BAG_TILE_IDS)

        with self.assertRaisesRegex(ValueError, "Unknown tile ID True"):
            restore_example(bag_tile_ids=bag_tile_ids)

    def test_rejects_duplicate_tiles_in_the_bag_and_across_locations(self):
        # Each of these IDs is already on the board, on a rack or in the bag.
        for tile_id in (10, 19, 21, 42):
            with self.subTest(tile_id=tile_id):
                with self.assertRaisesRegex(ValueError, f"Duplicate tile ID {tile_id}"):
                    restore_example(bag_tile_ids=BAG_TILE_IDS + (tile_id,))

    def test_rejects_the_same_tile_on_both_racks_even_with_100_tiles(self):
        second_player = SavedPlayer(seat=2, score=5, rack_tile_ids=(19, 12, 54, 99, 5, 62, 78))

        with self.assertRaisesRegex(ValueError, "Duplicate tile ID 19"):
            restore_example(players=(SEAT_ONE, second_player))

    def test_rejects_duplicate_seats_before_overwriting_a_player(self):
        other_player = SavedPlayer(seat=1, score=5, rack_tile_ids=SEAT_TWO.rack_tile_ids)

        with self.assertRaisesRegex(ValueError, "Duplicate seat 1"):
            restore_example(players=(SEAT_ONE, other_player))

    def test_rejects_a_game_without_the_creator(self):
        with self.assertRaisesRegex(ValueError, "seat 1"):
            restore_example(players=(SEAT_TWO,), bag_tile_ids=BAG_TILE_IDS + SEAT_ONE.rack_tile_ids)

    def test_rejects_an_invalid_player_seat(self):
        other_player = SavedPlayer(seat=3, score=5, rack_tile_ids=SEAT_TWO.rack_tile_ids)

        with self.assertRaisesRegex(ValueError, "Invalid seat 3"):
            restore_example(players=(SEAT_ONE, other_player))

    def test_rejects_an_invalid_current_seat(self):
        with self.assertRaisesRegex(ValueError, "Invalid seat 0"):
            restore_example(current_seat=0)

    def test_rejects_two_tiles_on_the_same_square(self):
        overlap = SavedPlacement(row=7, column=8, tile_id=81)

        with self.assertRaisesRegex(ValueError, "already occupied"):
            restore_example(placements=BET_PLACEMENTS[:2] + (overlap,))

    def test_rejects_invalid_coordinates(self):
        for row in (-1, 7.0):
            with self.subTest(row=row):
                placement = SavedPlacement(row=row, column=9, tile_id=81)
                with self.assertRaises(ValueError):
                    restore_example(placements=BET_PLACEMENTS[:2] + (placement,))

    def test_rejects_an_eighth_tile_on_a_rack(self):
        player_with_eight_tiles = SavedPlayer(
            seat=1, score=8, rack_tile_ids=SEAT_ONE.rack_tile_ids + (42,)
        )

        with self.assertRaisesRegex(ValueError, "full rack"):
            restore_example(
                players=(player_with_eight_tiles, SEAT_TWO),
                bag_tile_ids=BAG_TILE_IDS[1:],
            )
