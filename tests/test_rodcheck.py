import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))

import rodcheck as rc  # noqa: E402

FT = 304.8


def b(x0, y0, z0, x1, y1, z1):
    """Box in mm -> feet."""
    return tuple(v / FT for v in (x0, y0, z0, x1, y1, z1))


THIN, TOL = 30 / FT, 2 / FT
# clevis-like: rod 10x10 from 200 to 700 (top), clamp 120 wide from 0 to 150
CLEVIS = [b(-5, -5, 200, 5, 5, 700), b(-60, -20, 0, 60, 20, 150)]


class LimitTest(unittest.TestCase):
    def test_fire_limit_50(self):
        self.assertEqual(rc.limit_for(["FireProtectWet"], rc.LIMITS), 50.0)

    def test_no_class_limit_30(self):
        self.assertEqual(rc.limit_for([], rc.LIMITS), 30.0)
        self.assertEqual(rc.limit_for([None, u""], rc.LIMITS), 30.0)
        self.assertEqual(rc.limit_for(["DomesticColdWater", "Sanitary"], rc.LIMITS), 30.0)

    def test_trapeze_any_fire_50(self):
        self.assertEqual(rc.limit_for(["Sanitary", "FireProtectOther"], rc.LIMITS), 50.0)


class SplitTest(unittest.TestCase):
    def test_single_rod_split(self):
        rods, tops, body_top = rc.split_rod(CLEVIS, THIN, TOL)
        self.assertEqual(rods, [0])
        self.assertEqual(tops, [0])
        self.assertAlmostEqual(body_top * FT, 150)

    def test_two_rods_tops(self):
        boxes = [b(-100, -4, 100, -92, 4, 900), b(92, -4, 100, 100, 4, 899),
                 b(-120, -20, 50, 120, 20, 100)]
        rods, tops, body_top = rc.split_rod(boxes, THIN, TOL)
        self.assertEqual(sorted(tops), [0, 1])
        self.assertAlmostEqual(body_top * FT, 100)

    def test_wide_part_not_rod(self):
        boxes = [b(-30, -20, 0, 29.8, 20.6, 615), b(-60, -50, 0, 60, 50, 5)]
        rods, tops, body_top = rc.split_rod(boxes, THIN, TOL)
        self.assertEqual(rods, [])
        self.assertIsNone(body_top)

    def test_thin_nut_touching_rod_joins(self):
        boxes = CLEVIS + [b(-8, -8, 400, 8, 8, 410)]
        rods, tops, body_top = rc.split_rod(boxes, THIN, TOL)
        self.assertEqual(sorted(rods), [0, 2])
        self.assertAlmostEqual(body_top * FT, 150)

    def test_small_clamp_around_pipe_is_body(self):
        # DN15 clevis: clamp 26 mm wide touches the rod; pipe centre at 60
        boxes = [b(-5, -5, 120, 5, 5, 400), b(-13, -13, 40, 13, 13, 125)]
        rods, tops, body_top = rc.split_rod(boxes, THIN, TOL, center_z=60 / FT)
        self.assertEqual(rods, [0])
        self.assertAlmostEqual(body_top * FT, 125)

    def test_top_plate_is_not_body(self):
        # rod through a ceiling plate at the slab face (660), embedded to 700
        boxes = [b(-5, -5, 150, 5, 5, 700), b(-50, -50, 650, 50, 50, 660), CLEVIS[1]]
        rods, tops, body_top = rc.split_rod(boxes, THIN, TOL, anchor_z=660 / FT)
        self.assertAlmostEqual(body_top * FT, 150)

    def test_trapeze_channel_stays_body_with_anchor(self):
        boxes = [b(-100, -4, 50, -92, 4, 900), b(92, -4, 50, 100, 4, 900),
                 b(-120, -20, 100, 120, 20, 140)]
        rods, tops, body_top = rc.split_rod(boxes, THIN, TOL, center_z=200 / FT,
                                            anchor_z=860 / FT)
        self.assertAlmostEqual(body_top * FT, 140)

    def test_all_rod_no_body(self):
        rods, tops, body_top = rc.split_rod([CLEVIS[0]], THIN, TOL)
        self.assertIsNone(body_top)

    def test_clear_mm(self):
        self.assertAlmostEqual(rc.clear_mm(700 / FT, 150 / FT), 550.0)

    def test_needs_face(self):
        self.assertTrue(rc.needs_face(70.0, 30.0))
        self.assertFalse(rc.needs_face(80.0, 30.0))


class RowStatusTest(unittest.TestCase):
    def test_short_row(self):
        self.assertEqual(rc.make_row("k", 22.0, 50.0, {})["code"], "short")

    def test_fixed_row_is_ok(self):
        self.assertEqual(rc.make_row("k", 50.0, 50.0, {})["code"], "ok")

    def test_no_rod_row(self):
        self.assertEqual(rc.make_row("k", None, 30.0, {})["code"], "norod")

    def test_approved_reopens_after_6mm(self):
        rec = {"status": rc.APPROVED, "clear": 22.0}
        self.assertEqual(rc.status_of(rec, rc.make_row("k", 16.0, 30.0, {})), (rc.OPEN, True))

    def test_approved_stays_after_3mm(self):
        rec = {"status": rc.APPROVED, "clear": 22.0}
        self.assertEqual(rc.status_of(rec, rc.make_row("k", 19.0, 30.0, {})), (rc.APPROVED, False))

    def test_no_record_is_open(self):
        self.assertEqual(rc.status_of(None, rc.make_row("k", 19.0, 30.0, {})), (rc.OPEN, False))


if __name__ == "__main__":
    unittest.main()
