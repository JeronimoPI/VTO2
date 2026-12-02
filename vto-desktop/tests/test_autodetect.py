import unittest
from unittest import mock

import numpy as np

from vto.analysis import gemini
from vto.core.autodetect import find_shoe_tip, forward_sign, roi_bbox
from vto.core.reference import Reference
from vto.system import network


def _ref():
    r = Reference()
    r.set_point(1, (100, 200))
    r.set_point(2, (540, 200))   # null line y=200
    r.set_point(3, (100, 140))
    r.set_point(4, (540, 140))   # board 60 px = 20 cm before it; sand is y > 200
    return r


def _scene():
    rng = np.random.default_rng(1)
    bg = rng.integers(90, 110, size=(360, 640, 3), dtype=np.uint8)
    frame = bg.copy()
    frame[120:230, 300:360] = (20, 20, 20)   # foot/leg, toe reaches y=229 (sand side)
    frame[340:356, 50:80] = (250, 250, 250)  # sand splash far outside the plank area
    return bg, frame


class TestAutoDetect(unittest.TestCase):
    def test_forward_sign_points_to_sand(self):
        from vto.core.geometry import signed_distance

        r = _ref()
        sand = forward_sign(r) * signed_distance(r.null_line(), (300, 260))
        board = forward_sign(r) * signed_distance(r.null_line(), (300, 150))
        self.assertGreater(sand, 0)
        self.assertLess(board, 0)

    def test_finds_front_tip(self):
        bg, frame = _scene()
        pt = find_shoe_tip(frame, bg, _ref())
        self.assertIsNotNone(pt)
        x, y = pt
        self.assertTrue(300 <= x <= 360)
        self.assertLessEqual(abs(y - 229), 2)

    def test_tip_reported_as_foul_and_distance(self):
        bg, frame = _scene()
        r = _ref()
        pt = find_shoe_tip(frame, bg, r)
        self.assertTrue(r.is_foul(pt))

    def test_no_change_returns_none(self):
        bg, _ = _scene()
        self.assertIsNone(find_shoe_tip(bg.copy(), bg, _ref()))

    def test_requires_complete_reference(self):
        bg, frame = _scene()
        r = Reference()
        r.set_point(1, (0, 200))
        r.set_point(2, (640, 200))
        with self.assertRaises(ValueError):
            find_shoe_tip(frame, bg, r)

    def test_size_mismatch(self):
        bg, frame = _scene()
        with self.assertRaises(ValueError):
            find_shoe_tip(frame[:100], bg, _ref())

    def test_roi_bbox_covers_plank(self):
        x0, y0, x1, y1 = roi_bbox((360, 640, 3), _ref())
        self.assertLess(x0, 100)
        self.assertGreater(x1, 540)
        self.assertLess(y0, 140)
        self.assertGreater(y1, 200)


class TestGemini(unittest.TestCase):
    def _resp(self, text):
        return {"candidates": [{"content": {"parts": [{"text": text}]}}]}

    def test_build_request(self):
        body = gemini.build_request(b"\xff\xd8jpeg")
        parts = body["contents"][0]["parts"]
        self.assertEqual(parts[0]["inline_data"]["mime_type"], "image/jpeg")
        self.assertEqual(body["generationConfig"]["responseMimeType"], "application/json")

    def test_parse_found(self):
        self.assertEqual(gemini.parse_response(self._resp('{"found": true, "point": [500, 250]}')),
                         (500.0, 250.0))

    def test_parse_not_found(self):
        self.assertIsNone(gemini.parse_response(self._resp('{"found": false}')))

    def test_parse_garbage(self):
        with self.assertRaises(RuntimeError):
            gemini.parse_response({"oops": 1})

    def test_locate_maps_crop_back_to_frame(self):
        _bg, frame = _scene()
        r = _ref()
        x0, y0, x1, y1 = roi_bbox(frame.shape, r)
        fake = mock.Mock(status_code=200)
        fake.json.return_value = self._resp('{"found": true, "point": [500, 500]}')
        with mock.patch("requests.post", return_value=fake) as post:
            pt = gemini.locate_shoe_tip(frame, r, "KEY")
        self.assertEqual(post.call_args.kwargs["headers"]["x-goog-api-key"], "KEY")
        self.assertAlmostEqual(pt[0], x0 + 0.5 * (x1 - x0), places=3)
        self.assertAlmostEqual(pt[1], y0 + 0.5 * (y1 - y0), places=3)

    def test_missing_key(self):
        _bg, frame = _scene()
        with self.assertRaises(RuntimeError):
            gemini.locate_shoe_tip(frame, _ref(), "")

    def test_http_error_message(self):
        _bg, frame = _scene()
        fake = mock.Mock(status_code=400, text="bad")
        fake.json.return_value = {"error": {"message": "API key not valid"}}
        with mock.patch("requests.post", return_value=fake):
            with self.assertRaisesRegex(RuntimeError, "API key not valid"):
                gemini.locate_shoe_tip(frame, _ref(), "KEY")


class TestWindowsNetwork(unittest.TestCase):
    def test_loopback_names(self):
        self.assertTrue(network._is_loopback("lo"))
        self.assertTrue(network._is_loopback("lo0"))
        self.assertTrue(network._is_loopback("Loopback Pseudo-Interface 1"))
        self.assertFalse(network._is_loopback("Ethernet"))
        self.assertFalse(network._is_loopback("Wi-Fi"))

    def test_broadcast_derived_from_netmask(self):
        self.assertEqual(network._broadcast("192.168.1.23", "255.255.255.0", ""), "192.168.1.255")
        self.assertEqual(network._broadcast("10.0.0.5", "255.255.0.0", "10.0.255.255"), "10.0.255.255")


if __name__ == "__main__":
    unittest.main()
