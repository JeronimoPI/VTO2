"""QA (iteration 16) for v26: scroll direction on the review slider, iso-distance measuring line,
take-off frame + shadow reduction, auto verdict off, jump reference in review, HSS cameras."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QWheelEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from vto.config import Config  # noqa: E402
from vto.core import roi as roi_core  # noqa: E402
from vto.core.autodetect import TipDetector, find_shoe_tip, pick_takeoff_frame, scan_clip, shadow_mask  # noqa: E402
from vto.core.reference import Reference  # noqa: E402
from vto.core.results import FOUL, VALID, ResultsStore  # noqa: E402
from vto.ui import main_window as mw_mod  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402
from vto.ui.review_controls import ReviewControls  # noqa: E402
from vto.ui.video_view import VideoView  # noqa: E402

PTS_A = {1: (100, 200), 2: (540, 200), 3: (100, 140), 4: (540, 140)}
PTS_B = {1: (120, 260), 2: (520, 250), 3: (130, 190), 4: (510, 185)}
PERSP = {1: (100, 300), 2: (540, 260), 3: (100, 200), 4: (540, 230)}
STRONG = {1: (60, 340), 2: (600, 300), 3: (200, 120), 4: (470, 110)}   # strong converging perspective


def _ref(points):
    r = Reference()
    for i, p in points.items():
        r.set_point(i, p)
    return r


def _wheel(widget, dy, mods=Qt.NoModifier):
    pos = QPointF(widget.width() / 2, widget.height() / 2)
    return QWheelEvent(pos, widget.mapToGlobal(pos), QPoint(0, 0), QPoint(0, dy), Qt.NoButton,
                       mods, Qt.NoScrollPhase, False)


# ---- (1) scroll direction ------------------------------------------------------------------
class TestScrollQA(unittest.TestCase):
    def test_slider_small_deltas_and_no_own_page_step(self):
        rc = ReviewControls()
        rc.set_total_frames(100)
        rc.position.setValue(50)
        got = []
        rc.step.connect(got.append)
        for d in (-120, -15, 120, 30):
            rc.position.wheelEvent(_wheel(rc.position, d))
        self.assertEqual(got, [1, 1, -1, -1])
        self.assertEqual(rc.position.value(), 50)
        rc.position.wheelEvent(_wheel(rc.position, 0))           # horizontal-only: nothing
        self.assertEqual(len(got), 4)

    def test_main_window_slider_wheel_steps_clip(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            cfg = Config(os.path.join(tmp.name, "s.json"))
            cfg.set("updates", {"check_on_start": False})
            w = MainWindow(cfg)
            w._ndi_started = True
            clip = os.path.join(tmp.name, "c.mp4")
            open(clip, "wb").close()
            frames = [np.full((120, 160, 3), i * 10, np.uint8) for i in range(10)]
            w._clip_frames, w._clip_path = frames, clip
            w.mode_btn.setEnabled(True)
            w.mode_btn.setChecked(True)
            w._setup_interp()
            w._show_virtual(3)
            start = w._virt
            w.review.position.wheelEvent(_wheel(w.review.position, -120))
            self.assertEqual(w._virt, start + 1)
            w.video.wheelEvent(_wheel(w.video, -120))
            self.assertEqual(w._virt, start + 2)
            w.review.position.wheelEvent(_wheel(w.review.position, 120))
            w.video.wheelEvent(_wheel(w.video, 120))
            self.assertEqual(w._virt, start)
            w.results.close()
            w.close()
        finally:
            tmp.cleanup()


# ---- (4) measuring line ---------------------------------------------------------------------
class TestIsoLineQA(unittest.TestCase):
    def _check(self, ref, p):
        cm = ref.signed_cm(p)
        self.assertIsNotNone(cm)
        a, b, c = ref.iso_line(cm)
        self.assertAlmostEqual(a * p[0] + b * p[1] + c, 0.0, places=5)
        for x in np.linspace(20, 620, 13):
            if abs(b) < 1e-9:
                continue
            y = -(a * x + c) / b
            v = ref.signed_cm((x, y))
            if v is not None:
                self.assertAlmostEqual(v, cm, places=3)

    def test_strong_perspective_many_points(self):
        for pts in (STRONG, PERSP, PTS_A, PTS_B):
            ref = _ref(pts)
            for p in [(300, 250), (150, 330), (500, 320), (320, 160), (330, 380), (320, 60)]:
                if ref.signed_cm(p) is not None:
                    self._check(ref, p)

    def test_14_2_cm_ends_same(self):
        ref = _ref(STRONG)
        a, b, c = ref.iso_line(14.2)
        for x in (70.0, 590.0):
            self.assertAlmostEqual(ref.signed_cm((x, -(a * x + c) / b)), 14.2, places=3)

    def test_fallback_parallel_when_plane_invalid(self):
        v = VideoView()
        v.resize(640, 400)
        v.set_frame(np.zeros((400, 640, 3), np.uint8))
        bad = {1: (100, 200), 2: (540, 200), 3: (100, 140), 4: (540, 260)}  # 3/4 opposite sides
        r = _ref(bad)
        self.assertIsNone(r.plane_map())
        v.set_reference(r)
        v._measure_point = (300.0, 180.0)
        v._measure_cm = 5.0
        a, b, c = v.measure_line()
        na, nb, _ = r.null_line()
        self.assertAlmostEqual(abs(a * nb - b * na), 0.0, places=6)
        self.assertAlmostEqual(a * 300 + b * 180 + c, 0.0, places=6)
        v.grab()

    def test_paint_robustness(self):
        v = VideoView()
        v.resize(640, 400)
        v.set_frame(np.zeros((400, 640, 3), np.uint8))
        v.set_reference(_ref(STRONG))
        v.set_measure_point((320.0, 300.0))
        self.assertTrue(v.has_measurement())
        v.grab()
        v.set_measure_point((320.0, 5.0))                        # beyond horizon: refused, no crash
        v.grab()
        v.begin_set_reference()                                  # set-ref mode with existing measurement
        v.grab()
        v.reference().set_point(1, (100, 200))
        v.grab()                                                 # incomplete reference
        self.assertIsNone(v.measure_line() if v.reference().null_line() is None else None)


# ---- (5) take-off frame + shadow ------------------------------------------------------------
class TestTakeoffShadowQA(unittest.TestCase):
    def test_pick_last_of_longest_run(self):
        self.assertEqual(pick_takeoff_frame([None, 0.0, 0.2, None, None, -2, -1.8, -1.9, -2.1, -2.0, 30]), 9)
        self.assertEqual(pick_takeoff_frame([None, None]), None)
        self.assertEqual(pick_takeoff_frame([None, 5.0, None, -3.0]), 3)   # fallback: closest to line

    def test_coloured_dark_shoe_kept(self):
        rng = np.random.default_rng(5)
        bg = rng.integers(150, 170, size=(360, 640, 3), dtype=np.uint8)
        f = bg.copy()
        f[150:198, 300:340] = (30, 30, 140)                      # dark red shoe (BGR)
        sh = shadow_mask(f, bg)
        self.assertFalse(sh[175, 320])
        pt = find_shoe_tip(f, bg, _ref(PTS_A), shadow=True)
        self.assertIsNotNone(pt)
        self.assertTrue(300 <= pt[0] <= 340)

    def test_grey_shoe_on_bright_board_is_treated_as_shadow(self):
        """Known limitation probe: a mid-grey shoe on a light board is exactly 'darker, same colour'."""
        bg = np.full((360, 640, 3), 210, np.uint8)
        f = bg.copy()
        f[150:198, 300:340] = (140, 140, 140)
        det = TipDetector(bg.shape, _ref(PTS_A))
        self.assertIsNotNone(det.tip(f, bg, shadow=False))
        self.grey_lost = det.tip(f, bg, shadow=True) is None
        print(f"\n[QA] grey shoe (140 on 210) lost with shadow reduction: {self.grey_lost}")

    def test_scan_clip_without_shadow_param_unchanged(self):
        rng = np.random.default_rng(3)
        bg = rng.integers(140, 160, size=(360, 640, 3), dtype=np.uint8)
        frames = [bg.copy()]
        for row in [150, 170, 196, 197, 197, 196, 240]:
            f = bg.copy()
            f[max(60, row - 80):row, 300:340] = (15, 15, 15)
            frames.append(f)
        self.assertEqual(scan_clip(frames, _ref(PTS_A))[0], 6)
        self.assertEqual(scan_clip(frames, _ref(PTS_A), shadow=True)[0], 6)


class _Win(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Config(os.path.join(self.tmp.name, "s.json"))
        self.cfg.set("updates", {"check_on_start": False})
        self.cfg.set("reference", _ref(PTS_A).to_dict())
        self.wins = []

    def win(self):
        w = MainWindow(self.cfg)
        w._ndi_started = True
        self.wins.append(w)
        return w

    def tearDown(self):
        for w in self.wins:
            w.results.close()
            w.close()
        self.tmp.cleanup()

    def review(self, w, name="c1.mp4", meta=None):
        clip = os.path.join(self.tmp.name, name)
        open(clip, "wb").close()
        if meta:
            with open(roi_core.meta_path(clip), "w") as fh:
                json.dump(meta, fh)
        frame = np.full((360, 640, 3), 120, np.uint8)
        w._clip_frames = [frame] * 5
        w._clip_path = clip
        w.video.set_reference(w._clip_reference(clip))
        w._update_clip_ref_state()
        w.mode_btn.setEnabled(True)
        w.mode_btn.setChecked(True)
        w.video.set_frame(frame)
        return clip

    def set_points(self, w, pts):
        w.ov_ref_btn.click()
        for i, p in pts.items():
            w.video.reference().set_point(i, p)
            w.video.reference_point_added.emit(i)
        w.video.reference_complete.emit()


# ---- settings wiring for shadow -------------------------------------------------------------
class TestShadowSettingQA(_Win):
    def test_persisted_and_passed_to_scan_thread(self):
        w = self.win()
        w.analysis.shadow.setChecked(False)
        w._persist_analysis()
        self.assertFalse(Config(self.cfg.path).get("auto_measure")["shadow_reduction"])
        w2 = self.win()
        self.assertFalse(w2.analysis.shadow.isChecked())
        self.review(w2)
        created = {}

        class Fake:
            def __init__(self, frames, ref, thr, parent=None, shadow=True):
                created["shadow"] = shadow
                self.done = mock.MagicMock()

            def isRunning(self):
                return False

            def start(self):
                pass
        with mock.patch.object(mw_mod, "_ClipScanThread", Fake):
            w2._scan_thread = None
            w2._scan_recorded_clip()
        self.assertIs(created.get("shadow"), False)


# ---- (3) auto verdict off -------------------------------------------------------------------
class TestAutoVerdictQA(_Win):
    def test_overruled_verdict_kept(self):
        st = ResultsStore(os.path.join(self.tmp.name, "r.db"))
        j = st.add_jump("x.mp4", {"name": "An"}, {})
        st.set_measurement(j, 3.0, False)
        st.set_verdict(j, FOUL, "Anders")
        row = st.set_measurement(j, 2.0, False, auto=False)
        self.assertEqual(row["verdict"], FOUL)
        self.assertEqual(row["distance_cm"], 2.0)
        st.close()

    def test_stale_automatic_verdict_after_switching_off(self):
        """Jump auto-judged VALID while ON; switched OFF and re-measured as foul: verdict stays VALID."""
        st = ResultsStore(os.path.join(self.tmp.name, "r.db"))
        j = st.add_jump("x.mp4", {"name": "An"}, {})
        st.set_measurement(j, 3.0, False)                        # auto VALID, not overruled
        row = st.set_measurement(j, 4.0, True, auto=False)
        print(f"\n[QA] stale verdict after auto off: verdict={row['verdict']} auto={row['auto_verdict']} "
              f"overridden={row['overridden']}")
        st.close()
        self.assertIsNone(row["verdict"], "automatic verdict left behind while auto verdict is off")

    def test_on_mode_unchanged_and_scan_places_point(self):
        w = self.win()
        self.review(w)
        w._current_jump_id = w.results.add_jump(w._clip_path, {"name": "An"}, {})
        w._on_clip_scanned((3, (320.0, 190.0)), "")
        self.assertEqual(w._clip_index, 3)
        self.assertTrue(w.video.has_measurement())
        row = w.results.get(w._current_jump_id)
        self.assertIn(row["verdict"], (VALID, FOUL))

    def test_off_no_foul_indication_in_readout(self):
        """With auto verdict OFF the readout/overlay should not show the automatic 'OVERTREDING'."""
        w = self.win()
        w.analysis.auto_verdict.setChecked(False)
        self.review(w)
        w.foul_check.setChecked(True)
        w._on_measured(4.0, True)
        print(f"\n[QA] readout with auto verdict off + foul: {w.readout.text()!r}")
        self.assertNotIn("OVERTREDING", w.readout.text())


# ---- (2) reference per jump -----------------------------------------------------------------
class TestJumpReferenceQA(_Win):
    def test_db_distance_updated_after_reset(self):
        w = self.win()
        clip = self.review(w)
        w._current_jump_id = w.results.add_jump(clip, {"name": "An"}, {})
        w.video.set_measure_point((300.0, 170.0))
        d0 = w.results.get(w._current_jump_id)["distance_cm"]
        self.set_points(w, PTS_B)
        d1 = w.results.get(w._current_jump_id)["distance_cm"]
        self.assertNotAlmostEqual(d0, d1, places=1)
        self.assertAlmostEqual(d1, round(w.video._measure_cm, 1), places=1)

    def test_roi_meta_preserved(self):
        w = self.win()
        clip = self.review(w, meta={"roi": [10, 20, 600, 300], "source": "device:0"})
        self.set_points(w, PTS_B)
        meta = roi_core.read_meta(clip)
        self.assertEqual(meta["roi"], [10, 20, 600, 300])
        self.assertEqual(meta["reference"]["points"]["2"], list(PTS_B[2]))
        w.ov_ref_reset.click()
        meta = roi_core.read_meta(clip)
        self.assertEqual(meta["roi"], [10, 20, 600, 300])
        self.assertNotIn("reference", meta)
        # camera reference translated into the cropped clip again
        self.assertEqual(w.video.reference().points[1], (90.0, 180.0))

    def test_alt_nudge_in_review_only_jump(self):
        w = self.win()
        clip = self.review(w)
        w.video.select_reference_point(1)
        self.assertTrue(w.video.nudge_reference(2, 0))
        self.assertEqual(roi_core.read_meta(clip)["reference"]["points"]["1"], [102.0, 200.0])
        self.assertEqual(Reference.from_dict(self.cfg.get("reference")).points[1], (100.0, 200.0))

    def test_back_to_live_mid_set_leaves_mode(self):
        w = self.win()
        clip = self.review(w)
        w.ov_ref_btn.click()
        w.video.reference().set_point(1, (5, 5))
        w.video.reference_point_added.emit(1)
        w.mode_btn.setChecked(False)
        self.assertNotEqual(w.video.mode(), "set_ref")
        self.assertEqual(w.video.reference().points, _ref(PTS_A).points)
        self.assertNotIn("reference", roi_core.read_meta(clip) or {})
        self.assertEqual(Reference.from_dict(self.cfg.get("reference")).points, _ref(PTS_A).points)

    def test_reenter_review_same_clip_uses_jump_reference(self):
        """Review (own ref) -> Back to Live -> Go to Review on the same clip: must use own ref again."""
        w = self.win()
        clip = self.review(w)
        self.set_points(w, PTS_B)
        w.mode_btn.setChecked(False)
        w.mode_btn.setChecked(True)                               # same clip, not reloaded
        print(f"\n[QA] re-enter review: view ref p1={w.video.reference().points.get(1)} "
              f"label={w.ov_ref_state.text()!r}")
        self.assertEqual(w.video.reference().points, _ref(PTS_B).points)

    def test_ref_buttons_inert_in_live(self):
        w = self.win()
        w.ov_ref_btn.click()                                      # live: no-op
        self.assertNotEqual(w.video.mode(), "set_ref")
        w.ov_ref_reset.click()
        self.assertEqual(w.video.reference().points, _ref(PTS_A).points)


# ---- (6) HSS cameras ------------------------------------------------------------------------
class TestHssQA(_Win):
    def setUp(self):
        super().setUp()
        self.cfg.set("atletieknu", {"enabled": True, "discipline": {"name": "HSS"},
                                    "athletes": [{"name": "An", "bib": "1"}]})

    def test_hidden_when_atletieknu_disabled(self):
        self.cfg.set("atletieknu", {"enabled": False, "discipline": {"name": "HSS"}, "athletes": []})
        self.cfg.set("hss_cameras", [{"name": "", "source": {"type": "device", "index": 0}, "reference": {}}])
        w = self.win()
        w.show()
        app.processEvents()
        self.assertFalse(w.hss_combo.isVisible())

    def test_rtsp_slot_applied_and_reference_mismatch_not_saved(self):
        w = self.win()
        w.show()
        w.source_type.setCurrentIndex(1)
        w.rtsp_url.setText("rtsp://10.0.0.5/cam")
        w.settings.mirror.setChecked(True)
        w.hss_page.assign_btns[3].click()
        w.source_type.setCurrentIndex(0)
        w.device_index.setValue(2)
        w.settings.mirror.setChecked(False)
        w.hss_page.assign_btns[0].click()
        w.hss_combo.activated.emit(w.hss_combo.findData(3))
        self.assertEqual(w.source_type.currentIndex(), 1)
        self.assertIn("10.0.0.5", w.rtsp_url.text())
        self.assertTrue(w.settings.mirror.isChecked())
        self.assertEqual(self.cfg.get("hss_active"), 3)
        # user switches the source by hand to something else: reference edits must not land in slot 3
        w.source_type.setCurrentIndex(0)
        w.device_index.setValue(7)
        w.video.set_reference(_ref(PTS_B))
        w._persist_reference()
        self.assertEqual(Reference.from_dict(w._hss_slots()[3]["reference"]).points, _ref(PTS_A).points)

    def test_pick_in_review_goes_live_and_clears_measurement(self):
        w = self.win()
        w.hss_page.assign_btns[0].click()
        self.review(w)
        w.video.set_measure_point((300.0, 170.0))
        w.hss_combo.activated.emit(w.hss_combo.findData(0))
        self.assertFalse(w._review_mode)
        self.assertFalse(w.video.has_measurement())

    def test_pick_restarts_running_capture(self):
        w = self.win()
        w.hss_page.assign_btns[0].click()
        calls = []
        w.capture = object()
        with mock.patch.object(w, "_stop_capture", side_effect=lambda: (calls.append("stop"),
                                                                        setattr(w, "capture", None))), \
                mock.patch.object(w, "_toggle_capture", side_effect=lambda: calls.append("start")):
            w.hss_combo.activated.emit(w.hss_combo.findData(0))
        self.assertEqual(calls, ["stop", "start"])

    def test_clear_active_slot_and_rename_survive_restart(self):
        w = self.win()
        w.hss_page.assign_btns[0].click()
        w.hss_page.assign_btns[1].click()
        w.hss_page.names[1].setText("Balk 11 m")
        w.hss_page.names[1].editingFinished.emit()
        self.assertEqual(self.cfg.get("hss_active"), 1)
        w.hss_page.clear_btns[1].click()
        self.assertIsNone(self.cfg.get("hss_active"))
        self.assertEqual(w._hss_slots()[1].get("name"), "Balk 11 m")
        w2 = self.win()
        self.assertEqual(w2.hss_page.names[1].text(), "Balk 11 m")
        self.assertFalse(w2.hss_page.clear_btns[1].isEnabled())
        self.assertEqual(w2.hss_combo.itemText(0), "Kies camera…")
        self.assertEqual(w2.hss_combo.count(), 2)


if __name__ == "__main__":
    unittest.main()
