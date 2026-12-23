import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))

import embed  # noqa: E402


def store(*extras):
    return {"profiles": [{"family": "F%d" % i, "top_extra_mm": e} for i, e in enumerate(extras)]}


class EmbedTest(unittest.TestCase):
    def test_migrate_sets_zero_profiles_to_40(self):
        d = store(0.0, None, 0)
        d["profiles"].append({"family": "no field"})
        self.assertTrue(embed.migrate(d))
        self.assertEqual([p["top_extra_mm"] for p in d["profiles"]], [40.0] * 4)
        self.assertTrue(d[embed.FLAG])

    def test_migrate_keeps_non_zero(self):
        d = store(25.0)
        embed.migrate(d)
        self.assertEqual(d["profiles"][0]["top_extra_mm"], 25.0)

    def test_migrate_runs_once(self):
        d = store(0.0)
        embed.migrate(d)
        d["profiles"][0]["top_extra_mm"] = 0.0
        self.assertFalse(embed.migrate(d))
        self.assertEqual(d["profiles"][0]["top_extra_mm"], 0.0)

    def test_gap_only_without_embed(self):
        self.assertEqual(embed.gap(0.0, 1.0), 1.0)
        self.assertEqual(embed.gap(0.13, 1.0), 0.0)

    def test_too_close(self):
        self.assertEqual(embed.too_close(131.2, 130.2, 0.5), 0.0)       # 1 mm gap to the wall
        self.assertEqual(embed.too_close(68.5, 68.6, 0.5), 0.0)
        self.assertAlmostEqual(embed.too_close(59.8, 68.5, 0.5), 8.7)

    def test_cut_level(self):
        self.assertAlmostEqual(embed.cut_level(10.0, 0.4, 0.01), 9.59)


if __name__ == "__main__":
    unittest.main()
