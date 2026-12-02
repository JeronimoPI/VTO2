import math
import unittest

from vto.core import geometry as g


class TestGeometry(unittest.TestCase):
    def test_horizontal_line_and_signed_distance(self):
        line = g.line_through((0, 100), (200, 100))  # y = 100
        # A point 40 px below the line is 40 px away in magnitude.
        self.assertAlmostEqual(abs(g.signed_distance(line, (50, 140))), 40.0, places=6)
        # Points on opposite sides have opposite signs.
        above = g.signed_distance(line, (50, 60))
        below = g.signed_distance(line, (50, 140))
        self.assertTrue(above * below < 0)

    def test_vertical_line(self):
        line = g.line_through((100, 0), (100, 50))  # x = 100
        self.assertAlmostEqual(abs(g.signed_distance(line, (130, 10))), 30.0, places=6)

    def test_coincident_points_raise(self):
        with self.assertRaises(ValueError):
            g.line_through((5, 5), (5, 5))

    def test_cm_per_pixel(self):
        # 20 cm spread over 100 px -> 0.2 cm/px.
        self.assertAlmostEqual(g.cm_per_pixel((0, 0), (100, 0), 20.0), 0.2, places=6)

    def test_distance_cm_to_line(self):
        line = g.line_through((0, 0), (0, 100))  # x = 0
        cmpp = g.cm_per_pixel((0, 0), (50, 0), 20.0)  # 0.4 cm/px
        # Point 50 px from the line -> 50 * 0.4 = 20 cm.
        self.assertAlmostEqual(g.distance_cm_to_line(line, (50, 10), cmpp), 20.0, places=6)

    def test_perpendicular_gap_calibration(self):
        null = g.line_through((0, 100), (200, 100))  # y = 100
        # Board ends 100 px above the null line -> gap 100 px == 20 cm.
        cmpp = g.cm_per_pixel_from_gap(null, (10, 0), (190, 0), 20.0)
        self.assertAlmostEqual(cmpp, 0.2, places=6)
        # Clicking on the board line reads 20 cm; on the null line reads 0 cm.
        self.assertAlmostEqual(g.distance_cm_to_line(null, (100, 0), cmpp), 20.0, places=6)
        self.assertAlmostEqual(g.distance_cm_to_line(null, (100, 100), cmpp), 0.0, places=6)

    def test_perpendicular_gap_averages_slanted_board(self):
        null = g.line_through((0, 100), (200, 100))
        # Ends 100 px and 60 px away -> average gap 80 px == 20 cm -> 0.25 cm/px.
        cmpp = g.cm_per_pixel_from_gap(null, (10, 0), (190, 40), 20.0)
        self.assertAlmostEqual(cmpp, 0.25, places=6)

    def test_gap_coincident_raises(self):
        null = g.line_through((0, 100), (200, 100))
        with self.assertRaises(ValueError):
            g.cm_per_pixel_from_gap(null, (10, 100), (190, 100), 20.0)

    def test_clip_segment_to_rect(self):
        line = g.line_through((0, 50), (100, 50))
        seg = g.clip_segment_to_rect(line, 100, 100)
        self.assertIsNotNone(seg)
        ys = sorted({round(p[1]) for p in seg})
        self.assertEqual(ys, [50])

    def test_point_distance(self):
        self.assertAlmostEqual(g.point_distance((0, 0), (3, 4)), 5.0, places=6)
        self.assertAlmostEqual(g.point_distance((1, 1), (1, 1)), 0.0, places=6)
        self.assertTrue(math.isfinite(g.point_distance((0, 0), (1e6, 1e6))))


if __name__ == "__main__":
    unittest.main()
