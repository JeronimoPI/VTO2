import os
import unittest

from vto.core.reference import Reference

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def _ref():
    # null line y=100, 20 cm line y=0 (board side up) -> 0.2 cm per px, sand side = y > 100
    r = Reference()
    for i, p in {1: (0.0, 100.0), 2: (600.0, 100.0), 3: (0.0, 0.0), 4: (600.0, 0.0)}.items():
        r.set_point(i, p)
    return r


class TestFoulOnlyWhenShownValueBelowZero(unittest.TestCase):
    def test_reads_zero_is_valid(self):
        r = _ref()
        self.assertFalse(r.is_foul((300, 100.0)))     # on the line
        self.assertFalse(r.is_foul((300, 100.1)))     # 0.02 cm past -> shows 0.0 -> valid
        self.assertFalse(r.is_foul((300, 100.24)))    # 0.048 cm -> shows 0.0 -> valid
        self.assertTrue(r.is_foul((300, 100.3)))      # 0.06 cm -> shows -0.1 -> foul
        self.assertTrue(r.is_foul((300, 105)))        # -1.0 cm
        self.assertFalse(r.is_foul((300, 90)))        # board side, 2 cm -> valid

    def test_window_readout_shows_minus_for_foul(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import tempfile

        from PySide6.QtWidgets import QApplication

        from vto.config import Config
        from vto.ui.main_window import MainWindow

        QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as d:
            win = MainWindow(Config(os.path.join(d, "s.json")))
            win._ndi_started = True
            win.video.set_reference(_ref())
            win.video._do_measure((300, 100.1))
            self.assertEqual(win.readout.text(), "0.0 cm")
            win.video._do_measure((300, 105))
            self.assertEqual(win.readout.text(), "OVERTREDING  \u22121.0 cm")
            win.results.close()


class TestAppIcon(unittest.TestCase):
    def test_icon_files(self):
        from PIL import Image

        with Image.open(os.path.join(ROOT, "assets", "vto.ico")) as ico:
            self.assertIn((256, 256), ico.ico.sizes())
            self.assertIn((16, 16), ico.ico.sizes())
        with Image.open(os.path.join(ROOT, "assets", "vto.icns")) as icns:
            self.assertEqual(icns.format, "ICNS")
        with Image.open(os.path.join(ROOT, "assets", "vto_icon.png")) as png:
            self.assertEqual(png.size, (1024, 1024))
            self.assertEqual(png.getpixel((2, 2))[3], 0)        # transparent corner, no white
            self.assertEqual(png.getpixel((512, 512))[3], 255)

    def test_packaging_uses_icons(self):
        with open(os.path.join(ROOT, "vto.spec"), encoding="utf-8") as fh:
            spec = fh.read()
        self.assertIn('icon=ICON_MAC', spec)
        self.assertIn('icon=ICON_WIN if sys.platform.startswith("win")', spec)
        self.assertIn('"vto_icon.png"), "assets")', spec)
        with open(os.path.join(ROOT, "installer", "vto.iss"), encoding="utf-8") as fh:
            iss = fh.read()
        self.assertIn("SetupIconFile=..\\assets\\vto.ico", iss)

    def test_runtime_icon_path(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("vto_main", os.path.join(ROOT, "main.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertTrue(os.path.isfile(mod.icon_path()))


def tearDownModule():
    try:
        from tests.qtclean import dispose_all
    except ImportError:
        from qtclean import dispose_all
    dispose_all()


if __name__ == "__main__":
    unittest.main()
