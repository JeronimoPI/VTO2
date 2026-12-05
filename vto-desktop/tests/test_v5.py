import os
import stat
import sys
import tempfile
import unittest

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from vto.core import naming  # noqa: E402
from vto.core.results import FOUL, VALID, ResultsStore  # noqa: E402
from vto.integrations import atletieknu  # noqa: E402
from vto.updates import plain_notes  # noqa: E402
from vto.video import recorder  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
import release_notes  # noqa: E402


def _fixture(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as fh:
        return fh.read()


class TestRecordingFps(unittest.TestCase):
    def test_sane_fps(self):
        for bad in (0, -1, float("nan"), float("inf"), 90000, None, "x"):
            self.assertEqual(recorder.sane_fps(bad), 30.0)
        self.assertAlmostEqual(recorder.sane_fps(59.94), 59.94)

    def test_measured_fps_from_timestamps(self):
        ts = [i / 50.0 for i in range(101)]
        self.assertAlmostEqual(recorder.measured_fps(ts, 90000), 50.0, places=3)
        self.assertEqual(recorder.measured_fps([1.0], 90000), 30.0)

    def test_write_clip_with_bogus_fps_and_bgra(self):
        frames = [np.zeros((720, 1280, 4), np.uint8) for _ in range(5)]
        with tempfile.TemporaryDirectory() as d:
            for fps in (90000, float("inf"), 0):
                out = recorder.write_clip(frames, os.path.join(d, "VTO_sprong_001.mp4"), fps)
                self.assertTrue(os.path.getsize(out) > 0)
                got, rate = recorder.load_clip_frames(out)
                self.assertEqual(len(got), 5)
                self.assertEqual(got[0].shape, (720, 1280, 3))
                self.assertEqual(rate, 30.0)

    def test_fallback_to_avi_when_mp4_unavailable(self):
        saved = recorder.CODECS
        recorder.CODECS = [("XXXX", ".mp4"), ("MJPG", ".avi")]
        try:
            with tempfile.TemporaryDirectory() as d:
                out = recorder.write_clip([np.zeros((240, 320, 3), np.uint8)] * 3,
                                          os.path.join(d, "VTO_sprong_001.mp4"), 25)
                self.assertTrue(out.endswith("VTO_sprong_001.avi"), repr(out))
                self.assertTrue(os.path.isfile(out), repr(out))
                self.assertFalse(os.path.exists(os.path.join(d, "VTO_sprong_001.mp4")))
                got, _ = recorder.load_clip_frames(out)
                self.assertEqual(len(got), 3)
                self.assertEqual(naming.next_sequence_in_folder(d, "VTO_sprong"), 2)
        finally:
            recorder.CODECS = saved

    def test_never_uses_cap_any(self):
        import cv2

        for fourcc, _ext in recorder.CODECS + [("XXXX", ".mp4")]:
            self.assertNotIn(cv2.CAP_ANY, recorder.writer_backends(fourcc))
        self.assertEqual(recorder.writer_backends("MJPG"), [cv2.CAP_OPENCV_MJPEG])

    def test_unreadable_output_falls_through_to_next_codec(self):
        saved = recorder._readable
        calls = []
        recorder._readable = lambda p: calls.append(p) or p.endswith(".avi")
        try:
            with tempfile.TemporaryDirectory() as d:
                out = recorder.write_clip([np.zeros((240, 320, 3), np.uint8)] * 3,
                                          os.path.join(d, "VTO_sprong_001.mp4"), 25)
                self.assertTrue(out.endswith(".avi"), repr(out))
                self.assertEqual(sorted(os.listdir(d)), ["VTO_sprong_001.avi"])
        finally:
            recorder._readable = saved

    @unittest.skipIf(sys.platform.startswith("win") or (hasattr(os, "geteuid") and os.geteuid() == 0),
                     "permissions not enforceable here")
    def test_readonly_folder_gives_clear_message(self):
        with tempfile.TemporaryDirectory() as d:
            os.chmod(d, stat.S_IREAD | stat.S_IEXEC)
            try:
                with self.assertRaises(RuntimeError) as ctx:
                    recorder.write_clip([np.zeros((10, 10, 3), np.uint8)], os.path.join(d, "a.mp4"), 30)
                self.assertIn("mag niet schrijven", str(ctx.exception))
            finally:
                os.chmod(d, stat.S_IRWXU)

    def test_missing_folder_message(self):
        with self.assertRaises(RuntimeError) as ctx:
            recorder.write_clip([np.zeros((10, 10, 3), np.uint8)], "/no/such/dir/a.mp4", 30)
        self.assertIn("bestaat niet", str(ctx.exception))


class TestClearMeasurement(unittest.TestCase):
    def test_clear_keeps_override_only(self):
        with tempfile.TemporaryDirectory() as d:
            db = ResultsStore(os.path.join(d, "r.db"))
            a = db.add_jump("/x/a.mp4", {"name": "A"}, {})
            db.set_measurement(a, 4.2, False)
            row = db.clear_measurement(a)
            self.assertIsNone(row["distance_cm"])
            self.assertIsNone(row["verdict"])
            b = db.add_jump("/x/b.mp4", {"name": "B"}, {})
            db.set_measurement(b, 4.2, False)
            db.set_verdict(b, FOUL, "Landing")
            row = db.clear_measurement(b)
            self.assertIsNone(row["distance_cm"])
            self.assertEqual((row["verdict"], row["reason"]), (FOUL, "Landing"))
            db.set_measurement(b, 3.0, False)
            self.assertNotEqual(db.get(b)["verdict"], VALID)  # override still wins
            db.close()


class TestTimetable(unittest.TestCase):
    def test_parse_timetable_dedupes_and_sorts(self):
        rows = atletieknu.parse_timetable(_fixture("fixture_atn_timetable.html"))
        self.assertEqual(len(rows), 9)
        self.assertEqual([r["begin"] for r in rows], sorted(r["begin"] for r in rows))
        jumps = [r for r in rows if atletieknu.is_jump(r["name"])]
        self.assertEqual([(r["time"], r["group"]) for r in jumps],
                         [("18:20", "Kangoeroes Groep A"), ("18:40", "Benjamins Groep A"),
                          ("19:00", "Benjamins Groep B")])
        self.assertEqual((jumps[0]["startlist_id"], jumps[0]["discipline_id"]), ("1623648", "1"))
        self.assertNotIn("Uitslagen", jumps[0]["group"])

    def test_parse_startlist(self):
        athletes = atletieknu.parse_startlist(_fixture("fixture_atn_startlist.html"))
        self.assertEqual(len(athletes), 20)
        self.assertEqual(athletes[0], {"id": "2972781", "name": "Rachel Baffour", "bib": "5415",
                                       "category": "KAN-V", "club": "Atletiek Volharding"})

    def test_is_jump(self):
        for name in ("Verspringen", "Hinkstapspringen", "Hink-stap-springen", "Long Jump", "Triple jump",
                     "Weitsprung", "Saut en longueur", "Ver"):
            self.assertTrue(atletieknu.is_jump(name), name)
        for name in ("Overig", "Verenigingsestafette", "Driekamp", "40 meter", "Stoten", "Hoogspringen"):
            self.assertFalse(atletieknu.is_jump(name), name)

    def test_filter_by_time_and_name(self):
        from vto.ui.competition_dialog import filter_schedule, schedule_label

        rows = atletieknu.parse_timetable(_fixture("fixture_atn_timetable.html"))
        self.assertEqual(len(filter_schedule(rows, "", True)), 3)
        self.assertEqual([r["group"] for r in filter_schedule(rows, "18:40 versp", False)], ["Benjamins Groep A"])
        self.assertEqual(len(filter_schedule(rows, "18:20", False)), 3)
        self.assertEqual(schedule_label(rows[0], False).split("  ·  ")[0], "18:20")


class TestReleaseNotes(unittest.TestCase):
    def test_version_section_wins(self):
        changes = "# x\n\n## Unreleased\n\n- a\n\n## 1.0.0\n\n- versie\n"
        notes = release_notes.build_notes("1.0.0", changes, "", ["Fix x"], "v0.9.0")
        self.assertIn("- versie", notes)
        self.assertIn("sinds v0.9.0", notes)

    def test_unreleased_only_when_changed(self):
        changes = "## Unreleased\n\n- nieuw\n"
        self.assertIn("- nieuw", release_notes.build_notes("1.1.0", changes, "## Unreleased\n\n- oud\n", []))
        same = release_notes.build_notes("1.1.0", changes, changes, ["## Betere export", "Auto-generated changes"])
        self.assertNotIn("- nieuw", same)
        self.assertIn("- Betere export", same)
        self.assertNotIn("Auto-generated", same)

    def test_commit_items_cleaned_and_capped(self):
        subs = [f"## **Item {i}** done" for i in range(15)] + ["Merge branch x", "Bump numpy", "checkpoint before x"]
        items = release_notes.commit_items(subs)
        self.assertEqual(len(items), release_notes.MAX_ITEMS)
        self.assertEqual(items[0], "Item 0 done")

    def test_repo_changes_file_has_unreleased(self):
        with open(release_notes.CHANGES, encoding="utf-8") as fh:
            text = fh.read()
        self.assertRegex(text, r"(?m)^## Unreleased\s*$")
        self.assertTrue(release_notes.section(text, "0.3.2"))

    def test_plain_notes_generated_star_bullets(self):
        body = "## What's Changed\n* Fix export by @jan in https://github.com/a/b/pull/3\n"
        self.assertEqual(plain_notes(body), "\u2022 Fix export")

    def test_long_commit_subject_first_sentence(self):
        self.assertEqual(release_notes.clean_subject("## VTO 0.2.0 published. After your approval the run"),
                         "VTO 0.2.0 published.")

    def test_plain_notes_for_update_dialog(self):
        body = ("## Wat is er nieuw in VTO 0.3.0 (sinds v0.2.0)\n\n- **Meten**: klik\n- zie [link](http://x)\n\n"
                "**Full Changelog**: https://github.com/a/b/compare/v0.2.0...v0.3.0")
        self.assertEqual(plain_notes(body), "\u2022 Meten: klik\n\u2022 zie link")


class TestMainWindowControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from vto.config import Config
        from vto.core.reference import Reference
        from vto.ui.main_window import MainWindow

        self.tmp = tempfile.TemporaryDirectory()
        self.win = MainWindow(Config(os.path.join(self.tmp.name, "settings.json")))
        self.win._ndi_started = True  # no network scans / update checks in tests
        self.frame = np.full((400, 600, 3), 90, np.uint8)
        self.win.video.resize(600, 400)
        self.win.video.set_frame(self.frame)
        ref = Reference()
        for i, p in {1: (100, 300), 2: (500, 300), 3: (100, 200), 4: (500, 200)}.items():
            ref.set_point(i, p)
        self.win.video.set_reference(ref)
        self.win.video.grab()  # computes the source<->widget mapping

    def tearDown(self):
        self.win.results.close()
        self.win.deleteLater()
        self.tmp.cleanup()

    def _click(self, x, y):
        """Click at source-image coordinates (x, y)."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self.win.video.grab()
        QTest.mouseClick(self.win.video, Qt.LeftButton, Qt.NoModifier,
                         self.win.video._src_to_widget((x, y)).toPoint())

    def test_cam_control_collapsed_by_default(self):
        bar = self.win.camera_bar
        self.assertFalse(bar.is_expanded())
        self.assertIn("\u25bc", bar.toggle_btn.text())
        self.assertIn("CAM CONTROL", bar.toggle_btn.text())
        bar.toggle_btn.click()
        self.assertTrue(bar.is_expanded())
        self.assertIn("\u25b2", bar.toggle_btn.text())

    def test_every_click_is_new_measurement_and_esc_removes(self):
        self.win.measure_btn.setChecked(True)
        self._click(300, 250)
        first = self.win.readout.text()
        self._click(300, 200)
        second = self.win.readout.text()
        self.assertNotEqual(first, second)
        self.assertTrue(self.win.video.has_measurement())
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self.win.show()
        self.win.activateWindow()
        QTest.qWaitForWindowActive(self.win, 2000)
        self.win.video.setFocus()
        QTest.keyClick(self.win.video, Qt.Key_Escape)
        self.win.hide()
        self.assertFalse(self.win.video.has_measurement())
        self.assertEqual(self.win.readout.text(), "— cm")

    def test_reference_popup_asks_confirmation(self):
        asked = []
        self.win._confirm = lambda title, text: asked.append(title) or False
        self.win.clear_ref_btn.click()
        self.assertTrue(self.win.video.reference().is_complete())  # 'Nee' keeps it
        self.win._confirm = lambda title, text: asked.append(title) or True
        self.win.clear_ref_btn.click()
        self.assertFalse(self.win.video.reference().is_complete())
        self.win.set_ref_btn.click()
        self.assertEqual(asked, ["Referentie wissen?", "Referentie wissen?", "Referentie opnieuw zetten?"])
        self.assertEqual(self.win.video.mode(), "set_ref")

    def test_overlay_toggle(self):
        self.assertFalse(self.win.ov_toggle.isChecked())
        self.assertIsNone(self.win.video._overlay_side)
        self.win.ov_toggle.click()
        self.assertEqual(self.win.video._overlay_side, "front")
        self.assertTrue(self.win.config.get("overlay")["enabled"])
        self.win.ov_behind.setChecked(True)
        self.assertEqual(self.win.video._overlay_side, "behind")
        self.win.ov_toggle.click()
        self.assertIsNone(self.win.video._overlay_side)
        self.assertEqual(self.win.config.get("overlay")["side"], "behind")

    def test_overlay_restore_behind(self):
        from vto.config import Config
        from vto.ui.main_window import MainWindow

        for ov in ({"side": "behind"}, {"side": "behind", "enabled": True}):
            path = os.path.join(self.tmp.name, "ov.json")
            cfg = Config(path)
            cfg.set("overlay", dict(ov))
            cfg.save()
            win = MainWindow(Config(path))
            self.assertTrue(win.ov_toggle.isChecked())
            self.assertEqual(win.video._overlay_side, "behind")
            self.assertTrue(win.config.get("overlay")["enabled"])
            win.results.close()
            win.deleteLater()

    def test_empty_frame_and_auto_measure_respond(self):
        self.win.auto_btn.click()
        self.assertIn("Leeg beeld", self.win.status_label.text())
        self.win.empty_btn.click()
        self.assertIn("\u2713", self.win.empty_btn.text())
        shoe = self.frame.copy()
        shoe[260:330, 250:320] = 250  # a bright 'shoe' over the null line
        self.win.video.set_frame(shoe)
        self.win.auto_btn.click()
        self.win._auto_thread.wait(5000)
        self.app.processEvents()
        self.assertNotIn("Zoeken", self.win.auto_btn.text())
        self.assertTrue(self.win.status_label.text())
        self.assertNotIn("Leeg beeld wanneer", self.win.status_label.text())


def tearDownModule():
    try:
        from tests.qtclean import dispose_all
    except ImportError:
        from qtclean import dispose_all
    dispose_all()


if __name__ == "__main__":
    unittest.main()
