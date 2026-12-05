"""Measuring in perspective: every point on the reference line (3-4) is 20 cm, the other side of
the null line is negative. Reproduces the user's case (11.1 cm far, 28.2 cm near)."""
import unittest

import numpy as np

from vto.core import geometry
from vto.core.reference import Reference

# World (cm) -> image (px) built from the user's screenshot (1280x720 camera at an angle):
# null line far (930,215) / near (950,600), board line far (1050,212) / near (1262,598).
G = geometry.homography([(0, 0), (120, 0), (0, 20), (120, 20)],
                        [(930, 215), (950, 600), (1050, 212), (1262, 598)])


def img(u, v):
    x, y = geometry.apply_homography(G, u, v)
    return float(x), float(y)


def ref_from_world(swap=False):
    r = Reference()
    r.set_point(1, img(0, 0))          # far end of the null line
    r.set_point(2, img(120, 0))        # near end
    p3, p4 = img(0, 20), img(120, 20)  # board line, opposite 1 and 2
    r.set_point(3, p4 if swap else p3)
    r.set_point(4, p3 if swap else p4)
    return r


class TestPerspectiveMeasure(unittest.TestCase):
    def test_old_single_scale_was_wrong(self):
        r = ref_from_world()
        line, s = r.null_line(), r.scale_cm_per_px()
        far = geometry.distance_cm_to_line(line, img(0, 20), s)
        near = geometry.distance_cm_to_line(line, img(120, 20), s)
        self.assertGreater(abs(near - far), 5)        # the bug the user saw (11.1 vs 28.2 cm)

    def test_every_point_on_reference_line_is_20cm(self):
        r = ref_from_world()
        for u in np.linspace(-20, 140, 17):
            self.assertAlmostEqual(r.signed_cm(img(u, 20)), 20.0, places=3)

    def test_perpendicular_distance_anywhere(self):
        r = ref_from_world()
        for u, v in ((10, 5.5), (60, 12.3), (110, 33.0), (30, 0.0), (90, -7.25), (5, -15.0)):
            self.assertAlmostEqual(r.signed_cm(img(u, v)), v, places=3)

    def test_other_side_negative_and_foul(self):
        r = ref_from_world()
        self.assertLess(r.signed_cm(img(70, -3)), 0)
        self.assertTrue(r.is_foul(img(70, -3)))
        self.assertFalse(r.is_foul(img(70, 3)))
        self.assertFalse(r.is_foul(img(70, -0.04)))    # shows 0.0 cm = on the line = valid

    def test_points_3_and_4_in_swapped_order(self):
        r = ref_from_world(swap=True)
        for u in (0, 60, 120):
            self.assertAlmostEqual(r.signed_cm(img(u, 20)), 20.0, places=3)
        self.assertAlmostEqual(r.signed_cm(img(40, -6)), -6.0, places=3)

    def test_head_on_camera_unchanged(self):
        """No perspective: same result as the old cm-per-pixel scale."""
        r = Reference()
        for i, p in {1: (100, 100), 2: (100, 500), 3: (180, 100), 4: (180, 500)}.items():
            r.set_point(i, p)
        self.assertAlmostEqual(r.signed_cm((140, 300)), 10.0, places=6)
        self.assertAlmostEqual(r.signed_cm((60, 50)), -10.0, places=6)

    def test_degenerate_points_fall_back(self):
        r = Reference()
        for i, p in {1: (100, 100), 2: (100, 500), 3: (180, 300), 4: (180, 300.0001)}.items():
            r.set_point(i, p)
        self.assertIsNone(r.signed_cm((140, 300)))           # no nonsense value ...
        self.assertIn("Referentie ongeldig", r.problem())    # ... but a clear message

    def test_cache_follows_point_changes(self):
        r = ref_from_world()
        a = r.signed_cm(img(60, 10))
        r.set_point(3, img(0, 40))
        r.set_point(4, img(120, 40))
        r.ref_cm = 20.0
        self.assertAlmostEqual(r.signed_cm(img(60, 10)), a / 2, places=3)   # line now 40 'real' cm away


class TestAutodetectUsesPerspective(unittest.TestCase):
    def test_forward_field_matches_manual(self):
        from vto.core import autodetect

        r = ref_from_world()
        fwd, _roi = autodetect._fields((900, 1600), r, 60, 40)
        for u, v in ((60, -10), (20, 5)):
            x, y = img(u, v)
            self.assertAlmostEqual(float(fwd[int(round(y)), int(round(x))]), -v, delta=0.6)


if __name__ == "__main__":
    unittest.main()
