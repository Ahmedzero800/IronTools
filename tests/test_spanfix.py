import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))

import spanfix  # noqa: E402


class RespaceTest(unittest.TestCase):
    def st(self, s, locked=False, key=None):
        return {"s": s, "locked": locked, "key": key if key is not None else s}

    def test_nothing_to_do_when_all_spans_ok(self):
        r = spanfix.respace([self.st(0), self.st(3), self.st(6)], 3.0)
        self.assertEqual(r, {"moves": [], "adds": [], "fails": []})

    def test_hand_moved_support_respaces_long_side(self):
        # 0,3,6,9,12 ; support at 6 moved to 6.1 and locked; max 3
        sts = [self.st(0, key="a"), self.st(3, key="b"), self.st(6.1, True, "c"),
               self.st(9, key="d"), self.st(12, key="e")]
        r = spanfix.respace(sts, 3.0)
        # long side 0..6.1 with one free support -> n = 3 spans of 2.033
        self.assertEqual([k for k, _ in r["moves"]], ["b"])
        self.assertAlmostEqual(r["moves"][0][1], 6.1 / 3)
        self.assertEqual(len(r["adds"]), 1)
        self.assertAlmostEqual(r["adds"][0], 6.1 * 2 / 3)
        # short side 6.1..12 (2.9 + 3.0) untouched: "d" not moved

    def test_adds_support_when_gap_too_long_without_free_ones(self):
        r = spanfix.respace([self.st(0, True), self.st(7, True)], 3.0)
        self.assertEqual(len(r["adds"]), 2)
        self.assertAlmostEqual(r["adds"][0], 7 / 3.0)

    def test_locked_supports_never_move(self):
        r = spanfix.respace([self.st(0), self.st(2, True, "x"), self.st(6.5)], 3.0)
        self.assertNotIn("x", [k for k, _ in r["moves"]])

    def test_zone_snap_backward(self):
        # 0..6, max 3.1 -> one spot at 3.0, inside zone (2.9, 3.2) -> snaps to 2.9 (spans 2.9 / 3.1)
        r = spanfix.respace([self.st(0, True), self.st(6.0, True)], 3.1, zones=[(2.9, 3.2)])
        self.assertEqual(len(r["adds"]), 1)
        self.assertAlmostEqual(r["adds"][0], 2.9)

    def test_zone_with_no_valid_edge_adds_one_more(self):
        # 0..6, max 3: spot 3.0 inside (2.5, 3.5); 2.5 leaves 3.5 > 3, 3.5 leaves 3.5 -> n=3
        r = spanfix.respace([self.st(0, True), self.st(6, True)], 3.0, zones=[(2.5, 3.5)])
        pts = [0] + r["adds"] + [6]
        self.assertTrue(all(b - a <= 3.0 + 1e-6 for a, b in zip(pts, pts[1:])))
        self.assertTrue(all(not (2.5 < p < 3.5) for p in r["adds"]))


class SlideTest(unittest.TestCase):
    def test_slide_window_both_spans_ok(self):
        self.assertEqual(spanfix.slide_window(0.0, 5.0, 3.0), (2.0, 3.0))

    def test_slide_window_impossible(self):
        self.assertIsNone(spanfix.slide_window(0.0, 7.0, 3.0))

    def test_slide_window_open_end(self):
        self.assertEqual(spanfix.slide_window(1.0, None, 3.0), (1.0, 4.0))

    def test_candidates_nearest_first_and_skip_zone(self):
        self.assertEqual(spanfix.slide_candidates(2.5, 2.0, 3.0, 0.25, zones=[(2.6, 2.8)]),
                         [2.25, 3.0, 2.0])

    def test_hand_moved(self):
        self.assertTrue(spanfix.hand_moved(3.0, 3.1, 0.0656))
        self.assertFalse(spanfix.hand_moved(3.0, 3.01, 0.0656))
        self.assertFalse(spanfix.hand_moved(None, 3.1, 0.0656))


if __name__ == "__main__":
    unittest.main()
