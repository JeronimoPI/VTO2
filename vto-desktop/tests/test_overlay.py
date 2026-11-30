import unittest

import numpy as np

from vto.core import overlay as ov
from vto.core.geometry import line_through


class TestOverlay(unittest.TestCase):
    def test_half_plane_mask_sides(self):
        line = line_through((0, 50), (100, 50))  # y = 50 in a 100x100 frame
        pos = ov.half_plane_mask((100, 100), line, True)
        neg = ov.half_plane_mask((100, 100), line, False)
        self.assertEqual(pos.shape, (100, 100))
        # The two masks must be complementary.
        self.assertTrue(np.all(pos != neg))
        # Roughly half of the pixels on each side.
        self.assertTrue(40 <= pos.mean() * 100 <= 60)

    def test_apply_overlay_none_is_unchanged(self):
        frame = np.full((10, 10, 3), 100, dtype=np.uint8)
        out = ov.apply_overlay(frame, None, None, (0, 0, 255), 0.5)
        self.assertTrue(np.array_equal(frame, out))
        # Original frame must not be mutated.
        self.assertEqual(frame[0, 0, 0], 100)

    def test_apply_overlay_only_one_side(self):
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        line = line_through((0, 50), (100, 50))
        out = ov.apply_overlay(frame, line, "front", (0, 0, 255), 1.0, front_positive=True)
        # front_positive True -> side where a*x+b*y+c >= 0. For y=50 line built from
        # these points, that is the lower half (y > 50). Verify exactly one side changed.
        top_changed = np.any(out[0:49] != 0)
        bottom_changed = np.any(out[51:100] != 0)
        self.assertTrue(top_changed != bottom_changed)

    def test_alpha_blend_value(self):
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        line = line_through((0, 50), (100, 50))
        out = ov.apply_overlay(frame, line, "behind", (0, 0, 200), 0.5, front_positive=True)
        tinted = out[out[:, :, 2] > 0]
        if tinted.size:
            # 0*(1-0.5) + 200*0.5 == 100 on the red channel.
            self.assertTrue(np.all(tinted[:, 2] == 100))

    def test_alpha_zero_unchanged(self):
        frame = np.full((20, 20, 3), 70, dtype=np.uint8)
        line = line_through((0, 10), (20, 10))
        out = ov.apply_overlay(frame, line, "front", (255, 255, 255), 0.0)
        self.assertTrue(np.array_equal(frame, out))


if __name__ == "__main__":
    unittest.main()
