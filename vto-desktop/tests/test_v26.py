"""Scroll direction, jump reference in review, auto verdict off, iso-distance measuring line,
take-off frame = foot leaves the ground + shadow reduction, HSS cameras with their own reference."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QWheelEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from vto.config import Config  # noqa: E402
from vto.core import roi as roi_core  # noqa: E402
from vto.core.autodetect import TipDetector, pick_takeoff_frame, scan_clip, shadow_mask  # noqa: E402
from vto.core.reference import Reference  # noqa: E402
from vto.core.results import ResultsStore  # noqa: E402
from vto.ui.hss_cameras import is_hss  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402
from vto.ui.review_controls import ReviewControls  # noqa: E402
from vto.ui.video_view import VideoView  # noqa: E402

PTS_A = {1: (100, 200), 2: (540, 200), 3: (100, 140), 4: (540, 140)}
PTS_B = {1: (120, 260), 2: (520, 250), 3: (130, 190), 4: (510, 185)}
PERSPECTIVE = {1: (100, 300), 2: (540, 260), 3: (100, 200), 4: (540, 230)}   # gap shrinks to the right


def _ref(points):
    r = Reference()
    for i, p in points.items():
        r.set_point(i, p)
    return r


def _wheel(widget, dy):
    pos = QPointF(widget.width() / 2, widget.height() / 2)
    return QWheelEvent(pos, widget.mapToGlobal(pos), QPoint(0, 0), QPoint(0, dy), Qt.NoButton,
                       Qt.NoModifier, Qt.NoScrollPhase, False)


class TestScrollDirection(unittest.TestCase):
    def test_slider_and_picture_same_direction(self):
        rc = ReviewControls()
        rc.set_total_frames(50)
        got = []
        rc.step.connect(got.append)
        rc.position.wheelEvent(_wheel(rc.position, -120))       # wheel down
        rc.position.wheelEvent(_wheel(rc.position, 120))        # wheel up
        v = VideoView()
        v.resize(400, 300)
        v.set_frame(np.zeros((300, 400, 3), np.uint8))
        seen = []
        v.step_requested.connect(seen.append)
        v.wheelEvent(_wheel(v, -120))
        v.wheelEvent(_wheel(v, 120))
        self.assertEqual(got, [1, -1])
        self.assertEqual(seen, got)
        self.assertEqual(rc.position.value(), 0)                # wheel no longer moves the slider itself


class TestIsoLine(unittest.TestCase):
    def test_measuring_line_constant_distance_with_perspective(self):
        ref = _ref(PERSPECTIVE)
        p = (300.0, 250.0)
        cm = ref.signed_cm(p)
        a, b, c = ref.iso_line(cm)
        self.assertAlmostEqual(a * p[0] + b * p[1] + c, 0.0, places=6)
        for x in (110.0, 200.0, 420.0, 530.0):
            y = -(a * x + c) / b
            self.assertAlmostEqual(ref.signed_cm((x, y)), cm, places=4)
        # The old 'parallel to the null line' line would NOT keep the distance here.
        na, nb, _ = ref.null_line()
        q = (530.0, p[1] - na / nb * (530.0 - p[0]))
        self.assertGreater(abs(ref.signed_cm(q) - cm), 0.5)

    def test_view_uses_iso_line(self):
        v = VideoView()
        v.resize(640, 400)
        v.set_frame(np.zeros((400, 640, 3), np.uint8))
        v.set_reference(_ref(PERSPECTIVE))
        v.set_measure_point((300.0, 250.0))
        a, b, c = v.measure_line()
        cm = v.reference().signed_cm((300.0, 250.0))
        y = -(a * 120.0 + c) / b
        self.assertAlmostEqual(v.reference().signed_cm((120.0, y)), cm, places=4)
        v.grab()                                                 # paints without error


class TestTakeoffAndShadow(unittest.TestCase):
    def test_last_contact_frame(self):
        self.assertEqual(pick_takeoff_frame([None, -40, -20, -1.0, -0.8, -0.9, -1.1, 12, None]), 6)

    def test_shadow_removed_shoe_kept(self):
        rng = np.random.default_rng(1)
        bg = rng.integers(150, 170, size=(360, 640, 3), dtype=np.uint8)
        f = bg.copy()
        f[150:198, 300:340] = (20, 20, 20)                                 # dark shoe
        f[150:230, 380:470] = (bg[150:230, 380:470] * 0.6).astype(np.uint8)  # judge's shadow
        det = TipDetector(bg.shape, _ref(PTS_A))
        sh = shadow_mask(f, bg)
        self.assertTrue(sh[170, 420] and not sh[170, 320])
        m_plain = det.mask(f, bg)
        m_shadow = det.mask(f, bg, shadow=True)
        self.assertLess(int(m_shadow.sum()), int(m_plain.sum()) // 2)
        (x, _y), _cm = det.tip(f, bg, shadow=True)
        self.assertTrue(300 <= x <= 340)

    def test_scan_clip_ignores_shadow(self):
        rng = np.random.default_rng(3)
        bg = rng.integers(140, 160, size=(360, 640, 3), dtype=np.uint8)
        frames = [bg.copy()]
        for k, row in enumerate([150, 170, 196, 197, 197, 196, 240]):
            f = bg.copy()
            f[max(60, row - 80):row, 300:340] = (15, 15, 15)
            f[100:235, 420 + k * 6:520 + k * 6] = (f[100:235, 420 + k * 6:520 + k * 6] * 0.55).astype(np.uint8)
            frames.append(f)
        idx, pt = scan_clip(frames, _ref(PTS_A), shadow=True)
        self.assertEqual(idx, 6)
        self.assertTrue(300 <= pt[0] <= 340)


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

    def review(self, w, name="c1.mp4"):
        clip = os.path.join(self.tmp.name, name)
        open(clip, "wb").close()
        frame = np.full((360, 640, 3), 120, np.uint8)
        w._clip_frames = [frame] * 5
        w._clip_path = clip
        w.video.set_reference(w._clip_reference(clip))
        w._update_clip_ref_state()
        w.mode_btn.setEnabled(True)
        w.mode_btn.setChecked(True)
        w.video.set_frame(frame)
        return clip


class TestAutoVerdictOff(_Win):
    def test_store_distance_without_verdict(self):
        st = ResultsStore(os.path.join(self.tmp.name, "r.db"))
        j = st.add_jump("x.mp4", {"name": "An"}, {})
        row = st.set_measurement(j, -3.0, True, auto=False)
        self.assertEqual(row["distance_cm"], -3.0)
        self.assertIsNone(row["verdict"])
        self.assertIsNone(row["auto_verdict"])
        st.close()

    def test_window_measures_but_does_not_judge(self):
        w = self.win()
        w.analysis.auto_verdict.setChecked(False)
        self.review(w)
        w._current_jump_id = w.results.add_jump(w._clip_path, {"name": "An"}, {})
        w._on_measured(4.0, True)
        row = w.results.get(w._current_jump_id)
        self.assertEqual(row["distance_cm"], 4.0)
        self.assertIsNone(row["verdict"])
        self.assertFalse(w.valid_btn.isChecked() or w.foul_btn.isChecked())

    def test_scan_result_only_jumps_to_frame(self):
        w = self.win()
        w.analysis.auto_verdict.setChecked(False)
        self.review(w)
        w._on_clip_scanned((3, (320.0, 190.0)), "")
        self.assertEqual(w._clip_index, 3)
        self.assertFalse(w.video.has_measurement())

    def test_default_on_and_persisted(self):
        w = self.win()
        self.assertTrue(w.analysis.values()["auto_verdict"])
        self.assertTrue(w.analysis.values()["shadow_reduction"])
        w.analysis.auto_verdict.setChecked(False)
        w._persist_analysis()
        self.assertFalse(Config(self.cfg.path).get("auto_measure")["auto_verdict"])


class TestJumpReference(_Win):
    def set_points(self, w, pts):
        w.ov_ref_btn.click()
        for i, p in pts.items():
            w.video.reference().set_point(i, p)
            w.video.reference_point_added.emit(i)
        w.video.reference_complete.emit()

    def test_reset_in_review_only_for_this_jump(self):
        w = self.win()
        clip = self.review(w)
        self.assertEqual(w.ov_ref_state.text(), "Camera-referentie")
        self.assertFalse(w.ov_ref_reset.isEnabled())
        w.video.set_measure_point((300.0, 170.0))
        before = w.video._measure_cm
        self.set_points(w, PTS_B)
        self.assertEqual(roi_core.read_meta(clip)["reference"]["points"]["1"], list(PTS_B[1]))
        self.assertEqual(Reference.from_dict(self.cfg.get("reference")).points, _ref(PTS_A).points)
        self.assertNotAlmostEqual(w.video._measure_cm, before, places=2)   # measured again
        self.assertEqual(w.ov_ref_state.text(), "Eigen referentie")
        # Back to live: the camera reference; this clip again: its own.
        w.mode_btn.setChecked(False)
        self.assertEqual(w.video.reference().points, _ref(PTS_A).points)
        self.assertEqual(w._clip_reference(clip).points, _ref(PTS_B).points)
        other = self.review(w, "c2.mp4")
        self.assertEqual(w._clip_reference(other).points, _ref(PTS_A).points)

    def test_back_to_camera_reference(self):
        w = self.win()
        clip = self.review(w)
        self.set_points(w, PTS_B)
        w.ov_ref_reset.click()
        self.assertNotIn("reference", roi_core.read_meta(clip))
        self.assertEqual(w.video.reference().points, _ref(PTS_A).points)
        self.assertEqual(w.ov_ref_state.text(), "Camera-referentie")

    def test_buttons_in_overlay_sidebar(self):
        w = self.win()
        self.assertIs(w.ov_ref_btn.parentWidget(), w.overlay_menu)
        w.show()
        self.review(w)
        app.processEvents()
        self.assertTrue(w.ov_ref_btn.isVisible())


class TestHss(_Win):
    def setUp(self):
        super().setUp()
        self.cfg.set("atletieknu", {"enabled": True, "discipline": {"name": "Hink-stap-sprong"},
                                    "athletes": [{"name": "An", "bib": "1"}]})

    def test_detect(self):
        for n in ("HSS", "Hinkstapspringen", "hink-stap-sprong M", "Triple Jump"):
            self.assertTrue(is_hss(n), n)
        for n in ("Ver", "Verspringen", "Long jump"):
            self.assertFalse(is_hss(n), n)

    def test_four_cameras_own_reference(self):
        w = self.win()
        w.show()
        self.assertFalse(w.hss_combo.isVisible())                 # nothing assigned yet
        w.device_index.setValue(0)
        w.hss_page.assign_btns[0].click()
        w.hss_page.names[0].setText("Balk 9 m")
        w.hss_page.names[0].editingFinished.emit()
        w.device_index.setValue(1)
        w.video.set_reference(_ref(PTS_B))
        w._persist_reference()
        w.hss_page.assign_btns[1].click()
        app.processEvents()
        self.assertTrue(w.hss_combo.isVisible())
        self.assertEqual([w.hss_combo.itemText(i) for i in range(w.hss_combo.count())],
                         ["1. Balk 9 m", "2. Camera 2"])
        w.hss_combo.setCurrentIndex(0)
        w.hss_combo.activated.emit(0)
        self.assertEqual(w.device_index.value(), 0)
        self.assertEqual(w.video.reference().points, _ref(PTS_A).points)
        # A change of reference on camera 1 is remembered for camera 1 only.
        moved = {**PTS_A, 1: (104, 202)}
        w.video.set_reference(_ref(moved))
        w._persist_reference()
        w.hss_combo.activated.emit(1)
        self.assertEqual(w.device_index.value(), 1)
        self.assertEqual(w.video.reference().points, _ref(PTS_B).points)
        w.hss_combo.activated.emit(0)
        self.assertEqual(w.video.reference().points, _ref(moved).points)
        # Survives a restart.
        w2 = self.win()
        self.assertEqual(w2.hss_combo.count(), 2)
        self.assertEqual(Reference.from_dict(w2._hss_slots()[1]["reference"]).points, _ref(PTS_B).points)

    def test_hidden_for_other_disciplines(self):
        self.cfg.set("hss_cameras", [{"name": "", "source": {"type": "device", "index": 0}, "reference": {}}])
        self.cfg.set("atletieknu", {"enabled": True, "discipline": {"name": "Verspringen"}, "athletes": []})
        w = self.win()
        w.show()
        app.processEvents()
        self.assertFalse(w.hss_combo.isVisible())
        w.config.set("atletieknu", {"enabled": True, "discipline": {"name": "HSS"}, "athletes": []})
        w._apply_athlete_mode()
        app.processEvents()
        self.assertTrue(w.hss_combo.isVisible())

    def test_clear_slot(self):
        w = self.win()
        w.hss_page.assign_btns[2].click()
        w.hss_page.clear_btns[2].click()
        self.assertFalse(w._hss_slots()[2].get("source"))
        self.assertIsNone(w.config.get("hss_active"))


if __name__ == "__main__":
    unittest.main()
