# Two ways to test a tile draw

**Pass the important value to a helper.** The first test deliberately puts
tile IDs out of numerical order so sorting them would change the result.
The helper only turns IDs into a bag.

**Group cases that ask the same question.** The second test asks how many
tiles come back when the bag cannot fill a rack. An empty bag and a partially
filled bag share that expectation. Draw order is a separate question.

```python
import unittest

from application.english_tiles import ENGLISH_TILES_BY_ID
from application.player_rack import PlayerRack
from application.tile_bag import TileBag


def create_bag(*, tile_ids):
    return TileBag(tuple(ENGLISH_TILES_BY_ID[tile_id] for tile_id in tile_ids))


class TileDrawTests(unittest.TestCase):
    def test_draw_preserves_tile_order(self):
        # Arrange
        expected_ids = [42, 7, 100]
        bag = create_bag(tile_ids=expected_ids)

        # Act
        drawn_tiles = bag.draw(len(expected_ids))

        # Assert
        self.assertEqual([tile.tile_id for tile in drawn_tiles], expected_ids)

    def test_draw_stops_when_the_bag_is_empty(self):
        for remaining_ids in ([], [42, 7]):
            with self.subTest(remaining_ids=remaining_ids):
                # Arrange
                bag = create_bag(tile_ids=remaining_ids)
                expected_count = len(remaining_ids)

                # Act
                drawn_tiles = bag.draw(PlayerRack.CAPACITY)

                # Assert
                self.assertEqual(len(drawn_tiles), expected_count)
```
