"""QA iteration 11 (0.3.7): defects found in perspective measurement, max-fps, export caption, theme.
These tests FAIL until the reported defects are fixed."""
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

from vto.core.reference import Reference  # noqa: E402


def _ref(pts):
    r = Reference()
    for k, p in pts.items():
        r.set_point(k, p)
    return r


# ---- measurement robustness (sloppy reference input) ---------------------------------------
class TestSloppyReference(unittest.TestCase):
    def test_coincident_points_1_2_do_not_raise(self):
        r = _ref({1: (100, 100), 2: (100, 100), 3: (200, 100), 4: (200, 300)})
        try:
            r.signed_cm((300, 300))
            r.is_foul((300, 300))
        except ValueError as exc:
            self.fail(f"signed_cm/is_foul raise on double-click of point 1/2: {exc}")

    def test_board_on_null_line_does_not_raise(self):
        r = _ref({1: (100, 100), 2: (100, 300), 3: (100, 150), 4: (100, 250)})
        try:
            r.signed_cm((300, 300))
        except ValueError as exc:
            self.fail(f"signed_cm raises when 3/4 lie on the null line: {exc}")

    def test_point_beyond_horizon_is_not_a_plausible_value(self):
        # extreme perspective: image row 150 lies above the vanishing line of the ground plane
        r = _ref({1: (600, 700), 2: (700, 300), 3: (900, 700), 4: (710, 300)})
        v = r.signed_cm((700, 150))
        self.assertTrue(v is None or not np.isfinite(v),
                        f"point beyond the horizon reads {v!r} cm as a normal (valid) distance")


# ---- max fps: thinned device must not trigger the missing-frames warning --------------------
class TestThinnedDeviceNoFalseWarning(unittest.TestCase):
    def test_device_120_thinned_to_60_no_missing_frames_warning(self):
        from vto.video import capture
        from vto.video.capture import NS
        from vto.video.recorder import missing_frames_warning

        clock = {"t": 0}
        step = int(NS / 120)

        class Src:
            fps = 120.0

            def open(self):
                pass

            def read(self):
                clock["t"] += step
                if clock["t"] >= NS and not th._recording and not th.last_clip:
                    th.start_recording("/tmp/none.mp4")
                if clock["t"] > 3 * NS:
                    th.stop()
                return True, np.zeros((4, 4, 3), np.uint8)

            def release(self):
                pass

        th = capture.CaptureThread({"type": "device", "fps": 120}, pre_seconds=0.5, post_seconds=1.0,
                                   clock=lambda: clock["t"], max_fps=60)
        with mock.patch.object(capture, "write_clip_pair", return_value="/tmp/none.mp4"), \
                mock.patch.object(capture, "create_source", return_value=Src()):
            th.run()
        self.assertEqual(missing_frames_warning(th.last_clip), "", th.last_clip)


# ---- export caption -------------------------------------------------------------------------
class TestCaption(unittest.TestCase):
    def setUp(self):
        from vto.core.results import ResultsStore

        self.tmp = tempfile.TemporaryDirectory()
        self.st = ResultsStore(os.path.join(self.tmp.name, "r.db"))

    def tearDown(self):
        self.st.close()
        self.tmp.cleanup()

    def test_attempt_number_counts_only_this_competition(self):
        from vto.core.results import attempt_number

        a = {"name": "TEST_Jan", "bib": "1"}
        for i, comp in enumerate(["TEST_A", "TEST_A", "TEST_B"]):
            jid = self.st.add_jump(f"/tmp/q{i}.mp4", a, {"competition": comp})
        self.assertEqual(attempt_number(self.st.jumps(), jid), 1)

    def test_accented_names_keep_letters(self):
        from vto.video.interp import Timeline
        from vto.video.slowmo import label_frame

        import vto.video.slowmo as sm
        seen = []
        with mock.patch.object(sm, "_caption", side_effect=lambda out, text, s: seen.append(text)):
            label_frame(np.zeros((720, 1280, 3), np.uint8), Timeline(5, 120.0, 2), 1, "Daniëlle Müller", tag=False)
        self.assertNotIn("?", seen[0], seen[0])


# ---- theme: open results dialog follows a theme switch ----------------------------------------
class TestResultsDialogTheme(unittest.TestCase):
    def test_foul_row_colour_follows_theme(self):
        from vto.config import Config
        from vto.ui import style
        from vto.ui.main_window import MainWindow

        tmp = tempfile.TemporaryDirectory()
        cfg = Config(os.path.join(tmp.name, "s.json"))
        cfg.set("updates", {"check_on_start": False})
        w = MainWindow(cfg)
        try:
            j = w.results.add_jump(os.path.join(tmp.name, "c.mp4"), {"name": "TEST_B", "bib": "2"}, {})
            w.results.set_measurement(j, 3.1, True)
            w._on_theme_changed("dark")
            w.results_dialog.show()
            w.results_dialog.refresh_table()
            w._on_theme_changed("light")
            fg = w.results_dialog.table.item(0, 1).foreground().color().name()
            self.assertEqual(fg, style.THEMES["light"]["bad"])
        finally:
            w.results_dialog.hide()
            w.close()
            w.deleteLater()
            style.apply_theme("dark")
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
