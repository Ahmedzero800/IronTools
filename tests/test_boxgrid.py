import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))

import boxgrid  # noqa: E402


class BoxGridTest(unittest.TestCase):
    def test_near_finds_overlapping_only(self):
        g = boxgrid.BoxGrid(1.0)
        g.add((0, 0, 0, 0.5, 0.5, 0.5), "a")
        g.add((3, 3, 0, 3.5, 3.5, 0.5), "b")
        g.add((0, 0, 5, 0.5, 0.5, 6), "high")     # same cell, other height
        self.assertEqual(g.near((0.2, 0.2, 0.2, 0.4, 0.4, 0.4)), ["a"])

    def test_big_box_found_everywhere(self):
        g = boxgrid.BoxGrid(1.0)
        g.add((0, 0, 0, 10, 10, 1), "slab")       # 121 cells: kept in the big list
        self.assertEqual(g.near((7.2, 8.1, 0.5, 7.3, 8.2, 0.6)), ["slab"])
        self.assertEqual(g.near((20, 20, 0, 21, 21, 1)), [])

    def test_item_returned_once(self):
        g = boxgrid.BoxGrid(1.0)
        g.add((0.5, 0.5, 0, 1.5, 1.5, 1), "x")    # 4 cells
        self.assertEqual(g.near((0, 0, 0, 2, 2, 1)), ["x"])

    def test_touching_edge_counts(self):
        g = boxgrid.BoxGrid(1.0)
        g.add((0, 0, 0, 1, 1, 1), "a")
        self.assertEqual(g.near((1, 0, 0, 2, 1, 1)), ["a"])
        self.assertTrue(boxgrid.overlaps((0, 0, 0, 1, 1, 1), (1, 1, 1, 2, 2, 2)))
        self.assertFalse(boxgrid.overlaps((0, 0, 0, 1, 1, 1), (1.01, 0, 0, 2, 1, 1)))

    def test_negative_coordinates(self):
        g = boxgrid.BoxGrid(1.0)
        g.add((-2.5, -2.5, 0, -2.1, -2.1, 1), "neg")
        self.assertEqual(g.near((-2.4, -2.4, 0.5, -2.3, -2.3, 0.6)), ["neg"])


if __name__ == "__main__":
    unittest.main()
