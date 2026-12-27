"""Windows CI: the measuring line was drawn 1 px off (column 499 instead of 500).

Root cause: lines are drawn unsnapped (sub-pixel on). The perspective (iso-distance) line came from a
badly conditioned homography solve, so its x was 499.999999999999 on one CPU/math library and
500.0 on another, and an aliased 1 px line at a pixel boundary jumps a whole pixel on such noise.
"""
import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from vto.core.geometry import apply_homography, homography  # noqa: E402
from vto.core.reference import Reference  # noqa: E402
from vto.ui.video_view import VideoView  # noqa: E402

VERTICAL = {1: (300, 50), 2: (300, 550), 3: (400, 50), 4: (400, 550)}
PERSPECTIVE = {1: (100, 300), 2: (540, 260), 3: (100, 200), 4: (540, 230)}


def _view(points, style=None, opts=None):
    v = VideoView()
    v.set_line_styles({}, opts or {"antialias": False})
    v.resize(800, 600)
    v.set_frame(np.full((600, 800, 3), 40, np.uint8))
    ref = v.reference()
    for i, p in points.items():
        ref.set_point(i, p)
    v.set_reference(ref)
    v.set_measure_line_style({"color": "#ffff00", "opacity": 1.0, **(style or {})})
    return v


def _yellow(img, x, y):
    c = img.pixelColor(x, y)
    return c.red() > 200 and c.green() > 200 and c.blue() < 80


class TestFloatNoiseDoesNotMoveTheLine(unittest.TestCase):
    def test_noisy_homography_same_pixel_column(self):
        v = _view(VERTICAL)
        v.set_measure_point((500, 300))
        H = v.reference().plane_map().copy()
        rng = np.random.default_rng(7)
        for _ in range(20):                                   # noise like another CPU's LAPACK result
            noisy = H * (1 + rng.uniform(-1e-12, 1e-12, H.shape)) + rng.uniform(-1e-15, 1e-15, H.shape)
            with mock.patch.object(Reference, "plane_map", lambda self, n=noisy: n):
                img = v.snapshot_full()
            cols = [x for x in range(495, 506) if _yellow(img, x, 150)]
            self.assertEqual(cols, [500], noisy.tolist())

    def test_line_exactly_through_measured_point(self):
        for pts in (VERTICAL, PERSPECTIVE):
            v = _view(pts)
            p = (437.0, 251.0)
            v.set_measure_point(p)
            a, b, c = v.measure_line()
            self.assertEqual(a * p[0] + b * p[1] + c, 0.0)

    def test_axis_aligned_normal_is_exact(self):
        r = Reference()
        for i, p in VERTICAL.items():
            r.set_point(i, p)
        self.assertEqual(r.iso_line(r.signed_cm((500, 300)))[1], 0.0)


class TestHomographyConditioning(unittest.TestCase):
    def test_matches_opencv_and_maps_points_exactly(self):
        for src in ([(1210, 2050), (3300, 1930), (1290, 1500), (3150, 1440)],      # 4K frame
                    [(100, 300), (540, 260), (100, 200), (540, 230)]):
            dst = [(0, 0), (120, 0), (0, 20), (120, 20)]
            H = homography(src, dst)
            for (x, y), (u, v) in zip(src, dst):
                pu, pv = apply_homography(H, x, y)
                self.assertAlmostEqual(pu, u, places=9)
                self.assertAlmostEqual(pv, v, places=9)
            cvH = cv2.getPerspectiveTransform(np.float32(src), np.float32(dst)).astype(float)
            for x, y in ((800, 900), (2500, 1800), (300, 250)):
                self.assertAlmostEqual(apply_homography(H, x, y)[1], apply_homography(cvH, x, y)[1], places=3)

    def test_measurement_unchanged_by_normalisation(self):
        r = Reference()
        for i, p in VERTICAL.items():
            r.set_point(i, p)
        self.assertAlmostEqual(r.signed_cm((500, 300)), 40.0, places=9)
        self.assertAlmostEqual(r.signed_cm((300, 300)), 0.0, places=9)


class TestPerspectiveLineKeepsStyle(unittest.TestCase):
    def _hits_on_line(self, img, v, xs=range(120, 295, 5)):         # left of the cm label
        a, b, c = v.measure_line()
        hits = 0
        for x in xs:
            y = -(a * x + c) / b
            hits += any(_yellow(img, x, int(y) + d) for d in (-1, 0, 1))
        return hits, len(list(xs))

    def test_colour_width_dash_opacity_on_perspective_line(self):
        v = _view(PERSPECTIVE)
        v.set_measure_point((300.0, 250.0))
        hits, n = self._hits_on_line(v.snapshot_full(), v)
        self.assertEqual(hits, n)                                         # colour, solid, follows the iso line
        thick = _view(PERSPECTIVE, {"width": 5.0})
        thick.set_measure_point((300.0, 250.0))
        img = thick.snapshot_full()
        a, b, c = thick.measure_line()
        y = -(a * 300 + c) / b
        self.assertGreaterEqual(sum(_yellow(img, 300, int(y) + d) for d in range(-4, 5)), 4)
        dashed = _view(PERSPECTIVE, {"style": "dash"})
        dashed.set_measure_point((300.0, 250.0))
        dh, _n = self._hits_on_line(dashed.snapshot_full(), dashed, range(120, 295, 1))
        self.assertTrue(0 < dh < 165, dh)                                  # gaps in the line
        off = _view(PERSPECTIVE, {"opacity": 0.0})
        off.set_measure_point((300.0, 250.0))
        self.assertEqual(self._hits_on_line(off.snapshot_full(), off)[0], 0)

    def test_antialias_keeps_configured_colour(self):
        v = _view(PERSPECTIVE, opts={"antialias": True})
        v.set_measure_point((300.0, 250.0))
        img = v.snapshot_full()
        a, b, c = v.measure_line()
        best = max((img.pixelColor(300, int(-(a * 300 + c) / b) + d) for d in (-1, 0, 1)), key=lambda q: q.red())
        self.assertGreater(best.red(), 140)
        self.assertGreater(best.green(), 140)
        self.assertLess(best.blue(), 60)

    def test_style_never_changes_the_measurement(self):
        cms = set()
        for st in ({}, {"width": 5.0}, {"style": "dot"}, {"opacity": 0.0}, {"color": "#00ff00"}):
            v = _view(PERSPECTIVE, st)
            got = []
            v.measured.connect(lambda cm, _f: got.append(cm))
            v.set_measure_point((300.0, 250.0))
            cms.add(round(got[0], 9))
        self.assertEqual(len(cms), 1)


if __name__ == "__main__":
    unittest.main()
