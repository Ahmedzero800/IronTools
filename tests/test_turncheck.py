import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))

import turncheck as tc  # noqa: E402


def ring(cx, cy, cz, r, band, ux, uy, n=24):
    """Edge polylines (x, y, z) of a round clamp of radius r and band width `band` around a pipe
    at (cx, cy, cz) whose plan direction is (ux, uy): the ring stands across the pipe."""
    vx, vy = -uy, ux                    # across, in plan
    out = []
    for side in (-band / 2.0, band / 2.0):
        pts = []
        for i in range(n + 1):
            a = 2 * math.pi * i / n
            c, z = r * math.cos(a), r * math.sin(a)
            pts.append((cx + ux * side + vx * c, cy + uy * side + vy * c, cz + z))
        out.append(pts)
    return out


def band_points(polylines, z_lo, z_hi):
    out = []
    for pl in polylines:
        out.extend(tc.clip_to_band(pl, z_lo, z_hi))
    return out


class ClipTest(unittest.TestCase):
    def test_straight_vertical_edge_is_cut_to_the_band(self):
        # a straight side plate edge: only its two ends, both outside the band
        pts = tc.clip_to_band([(5.0, 0.0, -100.0), (5.0, 0.0, 100.0)], 10.0, 40.0)
        self.assertEqual(sorted(pts), [(5.0, 0.0), (5.0, 0.0)])

    def test_edge_outside_band_gives_nothing(self):
        self.assertEqual(tc.clip_to_band([(0, 0, 50.0), (9, 9, 90.0)], 10.0, 40.0), [])


class VerdictTest(unittest.TestCase):
    def check(self, ux, uy, turned):
        r, band, cz = 60.0, 40.0, 1000.0
        # turned: the ring stands along the pipe (the reported bug)
        rx, ry = (-uy, ux) if turned else (ux, uy)
        pls = ring(500.0, 300.0, cz, r, band, rx, ry)
        pts = band_points(pls, cz + r * 0.15, cz + r * 0.75)
        along, across = tc.spans(pts, 500.0, 300.0, ux, uy)
        return tc.verdict(along, across)

    def test_ring_across_pipe_is_ok(self):
        self.assertEqual(self.check(1.0, 0.0, False), "ok")
        s = math.sqrt(0.5)
        self.assertEqual(self.check(s, s, False), "ok")

    def test_ring_along_pipe_is_turned(self):
        self.assertEqual(self.check(1.0, 0.0, True), "turned")
        s = math.sqrt(0.5)
        self.assertEqual(self.check(s, -s, True), "turned")

    def test_band_as_wide_as_pipe_cannot_tell(self):
        self.assertIsNone(tc.verdict(30.0, 33.0))

    def test_no_points(self):
        self.assertEqual(tc.spans([], 0, 0, 1, 0), (None, None))
        self.assertIsNone(tc.verdict(None, None))


class FlipTest(unittest.TestCase):
    def test_flip(self):
        self.assertEqual(tc.flipped(0), 90)
        self.assertEqual(tc.flipped(90), 0)
        self.assertEqual(tc.flipped(None), 90)
        self.assertEqual(tc.flipped(270), 0)


if __name__ == "__main__":
    unittest.main()
