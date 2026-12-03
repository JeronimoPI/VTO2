"""Independent QA for VTO iteration 3 features (offscreen Qt). Run from /app/vto-desktop."""
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
APP = "/app/vto-desktop"
sys.path.insert(0, APP)
sys.path.insert(0, os.path.join(APP, "tools"))

from vto.core import naming  # noqa: E402
from vto.core.results import FOUL, VALID, ResultsStore  # noqa: E402
from vto.integrations import atletieknu  # noqa: E402
from vto.updates import plain_notes  # noqa: E402
from vto.video import recorder  # noqa: E402
import release_notes  # noqa: E402

FIX = os.path.join(APP, "tests")


def fx(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as fh:
        return fh.read()


def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def wait_until(pred, timeout=5.0):
    a = app()
    end = time.time() + timeout
    while time.time() < end:
        a.processEvents()
        if pred():
            return True
        time.sleep(0.01)
    return pred()


# ---- Recorder ---------------------------------------------------------------
class TestRecorder(unittest.TestCase):
    def test_nan_fps_odd_size_bgra(self):
        frames = [np.random.randint(0, 255, (241, 321, 4), np.uint8) for _ in range(4)]
        with tempfile.TemporaryDirectory() as d:
            for fps in (float("nan"), 90000, float("inf"), 0, -5, 1e9):
                out = recorder.write_clip(frames, os.path.join(d, "c.mp4"), fps)
                self.assertTrue(os.path.getsize(out) > 0)
                got, rate = recorder.load_clip_frames(out)
                self.assertEqual(len(got), 4)
                self.assertEqual(rate, 30.0)

    def test_gray_float_and_mixed_sizes(self):
        frames = [np.zeros((240, 320), np.uint8), np.zeros((240, 320, 3), np.float32),
                  np.zeros((100, 100, 3), np.uint8)]
        with tempfile.TemporaryDirectory() as d:
            out = recorder.write_clip(frames, os.path.join(d, "g.mp4"), 25)
            got, rate = recorder.load_clip_frames(out)
            self.assertEqual(len(got), 3)
            self.assertEqual(got[2].shape[:2], (240, 320))
            self.assertAlmostEqual(rate, 25.0, places=1)

    def test_sane_and_measured(self):
        self.assertEqual(recorder.sane_fps(240), 240)
        self.assertEqual(recorder.sane_fps(241), 30.0)
        self.assertEqual(recorder.sane_fps(1), 1)
        self.assertEqual(recorder.sane_fps(0.5), 30.0)
        self.assertAlmostEqual(recorder.measured_fps([0, 0.04, 0.08, 0.12], 90000), 25.0)
        self.assertEqual(recorder.measured_fps([], 50), 50)
        self.assertEqual(recorder.measured_fps([1, 1, 1], 90000), 30.0)
        # absurd measured rate -> falls back to sane fallback
        self.assertEqual(recorder.measured_fps([0, 1e-6], 59.94), 59.94)

    def test_all_codecs_fail_raises_clear(self):
        with mock.patch.object(recorder, "CODECS", [("XXXX", ".mp4"), ("YYYY", ".mp4")]):
            with tempfile.TemporaryDirectory() as d:
                with self.assertRaises(RuntimeError) as ctx:
                    recorder.write_clip([np.zeros((20, 20, 3), np.uint8)], os.path.join(d, "a.mp4"), 30)
                self.assertIn("Geen video-encoder", str(ctx.exception))
                self.assertEqual(os.listdir(d), [])  # no empty leftovers

    def test_readonly_simulated(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(recorder.tempfile, "mkstemp", side_effect=PermissionError(13, "Permission denied")):
                with self.assertRaises(RuntimeError) as ctx:
                    recorder.write_clip([np.zeros((10, 10, 3), np.uint8)], os.path.join(d, "a.mp4"), 30)
            self.assertIn("mag niet schrijven", str(ctx.exception))
            self.assertIn("Permission denied", str(ctx.exception))

    def test_empty_frames(self):
        with self.assertRaises(ValueError):
            recorder.write_clip([], "/tmp/x.mp4", 30)

    def test_root_cause_cv2_rejects_bogus_fps(self):
        import cv2
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.mp4")
            w = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"mp4v"), 90000, (320, 240))
            opened = w.isOpened()
            w.release()
            print(f"\n[root-cause] cv2 mp4v open @90000fps -> {opened}")


class TestNaming(unittest.TestCase):
    def test_counts_mp4_and_avi(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ("VTO_sprong_001.mp4", "VTO_sprong_004.avi", "VTO_sprong_003.MP4", "other_009.avi",
                      "VTO_sprong_010.txt"):
                open(os.path.join(d, n), "w").close()
            self.assertEqual(naming.next_sequence_in_folder(d, "VTO_sprong"), 5)
            self.assertEqual(naming.next_sequence_in_folder("/no/such", "VTO_sprong"), 1)


# ---- CaptureThread ----------------------------------------------------------
class _FakeSource:
    fps = 90000.0

    def __init__(self):
        self.n = 0

    def open(self):
        pass

    def read(self):
        time.sleep(0.02)  # ~50 fps real
        self.n += 1
        return True, np.full((120, 160, 4), self.n % 255, np.uint8)

    def release(self):
        pass


class TestCaptureThread(unittest.TestCase):
    def test_preroll_by_time_and_measured_fps(self):
        app()
        from PySide6.QtCore import Qt
        from vto.video import capture

        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(capture, "create_source", lambda spec: _FakeSource()):
            th = capture.CaptureThread({"type": "fake"}, pre_seconds=0.5, post_seconds=0.5)
            saved, failed, fps_used = [], [], []
            th.recording_saved.connect(lambda p: saved.append(p), Qt.DirectConnection)
            th.recording_failed.connect(lambda e: failed.append(e), Qt.DirectConnection)
            orig = capture.write_clip

            def spy(frames, path, fps):
                fps_used.append((len(frames), fps))
                return orig(frames, path, fps)

            with mock.patch.object(capture, "write_clip", spy):
                th.start()
                time.sleep(1.0)
                with th._lock:
                    buf = list(th._buffer)
                self.assertTrue(all(isinstance(x, tuple) and len(x) == 2 for x in buf))
                self.assertLessEqual(buf[-1][0] - buf[0][0], 0.5 + 1e-6)
                self.assertEqual(th.fps, 30.0)  # 90000 clamped
                th.start_recording(os.path.join(d, "VTO_sprong_001.mp4"))
                self.assertTrue(wait_until(lambda: saved or failed, 6))
            th.stop()
            th.wait(2000)
            self.assertFalse(failed, failed)
            self.assertTrue(os.path.exists(saved[0]))
            n, fps = fps_used[0]
            print(f"\n[capture] frames={n} measured_fps={fps:.1f}")
            self.assertTrue(35 <= fps <= 55, fps)
            self.assertTrue(30 <= n <= 60, n)

    def test_saved_emits_real_path_on_avi_fallback(self):
        app()
        from PySide6.QtCore import Qt
        from vto.video import capture

        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(capture, "create_source", lambda spec: _FakeSource()), \
                mock.patch.object(recorder, "CODECS", [("XXXX", ".mp4"), ("MJPG", ".avi")]):
            th = capture.CaptureThread({"type": "fake"}, pre_seconds=0.2, post_seconds=0.2)
            saved, failed = [], []
            th.recording_saved.connect(lambda p: saved.append(p), Qt.DirectConnection)
            th.recording_failed.connect(lambda e: failed.append(e), Qt.DirectConnection)
            th.start()
            time.sleep(0.4)
            th.start_recording(os.path.join(d, "VTO_sprong_001.mp4"))
            self.assertTrue(wait_until(lambda: saved or failed, 6))
            th.stop()
            th.wait(2000)
            self.assertTrue(saved and saved[0].endswith(".avi"), (saved, failed))

    def test_failed_signal_for_missing_folder(self):
        app()
        from PySide6.QtCore import Qt
        from vto.video import capture

        with mock.patch.object(capture, "create_source", lambda spec: _FakeSource()):
            th = capture.CaptureThread({"type": "fake"}, pre_seconds=0.2, post_seconds=0.2)
            failed = []
            th.recording_failed.connect(lambda e: failed.append(e), Qt.DirectConnection)
            th.start()
            time.sleep(0.3)
            th.start_recording("/no/such/dir/VTO_sprong_001.mp4")
            self.assertTrue(wait_until(lambda: failed, 6))
            th.stop()
            th.wait(2000)
            self.assertIn("bestaat niet", failed[0])


# ---- Results ----------------------------------------------------------------
class TestResults(unittest.TestCase):
    def test_clear_measurement(self):
        with tempfile.TemporaryDirectory() as d:
            db = ResultsStore(os.path.join(d, "r.db"))
            a = db.add_jump("/x/a.mp4", {"name": "A"}, {})
            db.set_measurement(a, -3.0, True)
            self.assertEqual(db.get(a)["verdict"], FOUL)
            r = db.clear_measurement(a)
            self.assertIsNone(r["distance_cm"])
            self.assertIsNone(r["verdict"])
            self.assertIsNone(r["auto_verdict"])
            b = db.add_jump("/x/b.mp4", {"name": "B"}, {})
            db.set_measurement(b, 5.0, False)
            db.set_verdict(b, VALID, "")  # same as auto -> not override
            r = db.clear_measurement(b)
            self.assertIsNone(r["verdict"])
            db.close()


# ---- Atletiek.nu ------------------------------------------------------------
class TestAtn(unittest.TestCase):
    def test_timetable_fields(self):
        rows = atletieknu.parse_timetable(fx("fixture_atn_timetable.html"))
        self.assertEqual(len({(r["startlist_id"], r["discipline_id"], r["begin"]) for r in rows}), len(rows))
        for r in rows:
            for k in ("time", "name", "group", "startlist_id", "discipline_id", "date", "begin"):
                self.assertIn(k, r)
            self.assertNotIn("Uitslagen", r["group"])
            self.assertRegex(r["time"], r"^\d\d:\d\d$")

    def test_empty_page(self):
        self.assertEqual(atletieknu.parse_timetable("<html></html>"), [])
        self.assertEqual(atletieknu.parse_startlist(""), [])

    def test_filter_schedule(self):
        from vto.ui.competition_dialog import filter_schedule
        rows = atletieknu.parse_timetable(fx("fixture_atn_timetable.html"))
        self.assertEqual(filter_schedule(rows, "VERSP benj", True)[0]["time"], "18:40")
        self.assertEqual(len(filter_schedule(rows, "versp benj", True)), 2)
        self.assertEqual(filter_schedule(rows, "stoten", True), [])
        self.assertEqual(len(filter_schedule(rows, "stoten", False)), 3)
        self.assertEqual(filter_schedule(rows, "zzz", False), [])


class TestCompetitionDialog(unittest.TestCase):
    def setUp(self):
        app()
        from vto.ui.competition_dialog import CompetitionDialog
        self.dlg = CompetitionDialog()
        self.dlg.enable.setChecked(True)
        self.dlg._on_competitions([{"id": "45566", "name": "TEST_Wedstrijd", "date": "20 nov", "place": "X"}], "")

    def tearDown(self):
        if self.dlg._worker:
            self.dlg._worker.wait(2000)
        self.dlg.deleteLater()

    def _click_comp(self):
        self.dlg._on_competition(self.dlg.comp_list.item(0))
        self.assertTrue(wait_until(lambda: not self.dlg._worker.isRunning() and self.dlg.load_btn.isEnabled()))
        app().processEvents()

    def test_timetable_then_startlist(self):
        rows = atletieknu.parse_timetable(fx("fixture_atn_timetable.html"))
        ath = atletieknu.parse_startlist(fx("fixture_atn_startlist.html"))
        calls = []
        with mock.patch.object(atletieknu, "timetable", lambda eid: calls.append(("tt", eid)) or rows), \
                mock.patch.object(atletieknu, "startlist",
                                  lambda e, s, dd: calls.append(("sl", e, s, dd)) or ath):
            self._click_comp()
            self.assertEqual(self.dlg.schedule_list.count(), 3)
            self.assertFalse(self.dlg.fallback.isVisible())
            self.dlg.schedule_filter.setText("18:40 versp")
            self.assertEqual(self.dlg.schedule_list.count(), 1)
            self.dlg.jumps_only.setChecked(False)
            self.dlg.schedule_filter.setText("")
            self.assertEqual(self.dlg.schedule_list.count(), 9)
            self.dlg.schedule_filter.setText("18:40 versp")
            got = []
            self.dlg.athletes_loaded.connect(got.append)
            self.dlg.load_btn.click()
            self.assertTrue(wait_until(lambda: got, 5))
        sec = got[0]
        self.assertEqual(calls, [("tt", "45566"), ("sl", "45566", "1623645", "1")])
        self.assertEqual(sec["discipline"], {"id": "1", "name": "Verspringen"})
        self.assertEqual(sec["group"]["name"], "Benjamins Groep A")
        self.assertEqual(sec["event"]["time"], "18:40")
        self.assertEqual(len(sec["athletes"]), 20)
        self.assertEqual(sec["competition"]["id"], "45566")
        self.assertIn("20 atleten", self.dlg.status.text())

    def test_empty_timetable_falls_back(self):
        filters = {"disciplines": [{"id": "5", "name": "100m", "count": "3"},
                                   {"id": "1", "name": "Verspringen", "count": "9"}],
                   "groups": [{"id": "7", "name": "Pupillen", "count": "9"}]}
        got, calls = [], []
        with mock.patch.object(atletieknu, "timetable", lambda eid: []), \
                mock.patch.object(atletieknu, "competition_filters", lambda eid: filters), \
                mock.patch.object(atletieknu, "athletes",
                                  lambda e, d, g: calls.append((e, d, g)) or [{"id": "1", "name": "TEST_A"}]):
            self.dlg.show()
            self.dlg._on_competition(self.dlg.comp_list.item(0))
            self.assertTrue(wait_until(lambda: self.dlg.fallback.isVisible() and not self.dlg._worker.isRunning(), 5))
            app().processEvents()
            self.assertEqual(self.dlg.discipline.currentData()["name"], "Verspringen")  # jumps first
            self.dlg.athletes_loaded.connect(got.append)
            self.dlg.load_btn.click()
            self.assertTrue(wait_until(lambda: got, 5))
            self.dlg.hide()
        self.assertEqual(calls, [("45566", "1", "7")])
        self.assertNotIn("event", got[0])
        self.assertEqual(got[0]["group"], {"id": "7", "name": "Pupillen"})

    def test_network_error_shown(self):
        def boom(eid):
            raise RuntimeError("Geen verbinding met Atletiek.nu: x")
        with mock.patch.object(atletieknu, "timetable", boom):
            self._click_comp()
        self.assertIn("Geen verbinding", self.dlg.status.text())
        self.assertTrue(self.dlg.load_btn.isEnabled())


@unittest.skipUnless(os.environ.get("VTO_LIVE") == "1", "live smoke only with VTO_LIVE=1")
class TestLive(unittest.TestCase):
    def test_live_timetable(self):
        rows = atletieknu.timetable("45566")
        print(f"\n[live] timetable rows={len(rows)} first={rows[:1]}")
        self.assertTrue(rows)
        r = next(r for r in rows if atletieknu.is_jump(r["name"]))
        ath = atletieknu.startlist("45566", r["startlist_id"], r["discipline_id"])
        print(f"[live] startlist {r['time']} {r['name']} {r['group']}: {len(ath)} athletes")


# ---- Release notes ----------------------------------------------------------
class TestRelease(unittest.TestCase):
    def test_fallbacks(self):
        n = release_notes.build_notes("2.0.0", "", None, [])
        self.assertIn("Kleine verbeteringen", n)
        n = release_notes.build_notes("2.0.0", "## Unreleased\n\n- x\n", None, [])
        self.assertIn("- x", n)  # first release, no prev changes
        n = release_notes.build_notes("2.0.0", "## v2.0.0\n- y\n## 1.0.0\n- old\n", "", [])
        self.assertIn("- y", n)
        self.assertNotIn("old", n)
        subs = ["Merge pull request #1", "Auto-generated changes", "Bump x", "Fix A", "Fix A", "WIP stuff"]
        self.assertEqual(release_notes.commit_items(subs), ["Fix A"])

    def test_plain_notes(self):
        body = ("## What's Changed\n* Fix by @x in https://github.com/a/b/pull/1\n\n"
                "**Full Changelog**: https://x")
        out = plain_notes(body)
        self.assertNotIn("Full Changelog", out)
        self.assertNotIn("What's Changed", out)
        self.assertTrue(out.startswith("\u2022 Fix"))

    def test_workflow(self):
        import yaml
        wf = yaml.safe_load(open("/app/.github/workflows/release.yml"))
        steps = wf["jobs"]["publish"]["steps"]
        self.assertEqual(steps[0]["with"]["fetch-depth"], 0)
        runs = "\n".join(s.get("run", "") for s in steps)
        self.assertIn("release_notes.py", runs)
        self.assertIn("> notes.md", runs)
        self.assertIn("--notes-file notes.md", runs)
        self.assertIn("--generate-notes", runs)


# ---- MainWindow ---------------------------------------------------------------
class TestMainWindow(unittest.TestCase):
    def make(self, cfg_extra=None):
        app()
        from vto.config import Config
        from vto.core.reference import Reference
        from vto.ui.main_window import MainWindow
        self.tmp = tempfile.TemporaryDirectory()
        cfgp = os.path.join(self.tmp.name, "settings.json")
        cfg = Config(cfgp)
        for k, v in (cfg_extra or {}).items():
            cfg.set(k, v)
        cfg.save()
        self.win = MainWindow(Config(cfgp))
        self.win._ndi_started = True
        self.frame = np.full((400, 600, 3), 90, np.uint8)
        self.win.video.resize(600, 400)
        self.win.video.set_frame(self.frame)
        ref = Reference()
        for i, p in {1: (100, 300), 2: (500, 300), 3: (100, 200), 4: (500, 200)}.items():
            ref.set_point(i, p)
        self.win.video.set_reference(ref)
        self.win.video.grab()
        return self.win

    def tearDown(self):
        if getattr(self, "win", None):
            if self.win._auto_thread is not None:
                self.win._auto_thread.wait(3000)
            self.win.hide()
            self.win.results.close()
            self.win.deleteLater()
            app().processEvents()
            self.tmp.cleanup()

    def click(self, x, y, mod=None):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.win.video.grab()
        QTest.mouseClick(self.win.video, Qt.LeftButton, mod or Qt.NoModifier,
                         self.win.video._src_to_widget((x, y)).toPoint())

    def esc(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.win.show()
        self.win.activateWindow()
        QTest.qWaitForWindowActive(self.win, 2000)
        QTest.keyClick(self.win, Qt.Key_Escape)
        app().processEvents()

    def test_clicks_and_esc_and_shift(self):
        w = self.make()
        w.measure_btn.setChecked(True)
        texts = []
        for y in (280, 250, 220, 290):
            self.click(300, y)
            texts.append(w.readout.text())
        self.assertEqual(len(set(texts)), 4, texts)
        self.esc()
        self.assertFalse(w.video.has_measurement())
        self.assertEqual(w.readout.text(), "— cm")
        self.assertIn("verwijderd", w.status_label.text())
        # Esc with no measurement: no crash, no change
        self.esc()
        self.assertEqual(w.readout.text(), "— cm")
        # Shift+click in idle mode moves/creates point
        from PySide6.QtCore import Qt
        w.measure_btn.setChecked(False)
        self.click(300, 260, Qt.ShiftModifier)
        self.assertTrue(w.video.has_measurement())
        t1 = w.readout.text()
        self.click(300, 230, Qt.ShiftModifier)
        self.assertNotEqual(t1, w.readout.text())

    def test_esc_in_review_clears_stored_distance(self):
        w = self.make()
        d = self.tmp.name
        clip = recorder.write_clip([self.frame] * 5, os.path.join(d, "VTO_sprong_001.mp4"), 25)
        w.results.add_jump(clip, {"name": "TEST_A"}, {})
        w._load_clip(clip)
        self.assertTrue(w._review_mode)
        jid = w._current_jump_id
        self.assertIsNotNone(jid)
        w.measure_btn.setChecked(True)
        w.video.reset_view()
        self.click(300, 250)
        self.assertIsNotNone(w.results.get(jid)["distance_cm"])
        self.esc()
        self.assertIsNone(w.results.get(jid)["distance_cm"])
        self.assertIsNone(w.results.get(jid)["verdict"])

    def test_cam_bar(self):
        w = self.make()
        bar = w.camera_bar
        self.assertEqual(bar.toggle_btn.text(), "\u25bc   CAM CONTROL")
        self.assertFalse(bar.content.isVisible() and bar.content.isVisibleTo(bar))
        self.assertFalse(bar.content.isVisibleTo(bar))
        bar.toggle_btn.click()
        self.assertTrue(bar.content.isVisibleTo(bar))
        self.assertTrue(bar.toggle_btn.text().startswith("\u25b2"))
        bar.toggle_btn.click()
        self.assertFalse(bar.content.isVisibleTo(bar))
        from vto.ui import control_bar

        class FakeMenu:
            def __init__(self, *a):
                self.acts = []

            def addAction(self, text):
                act = mock.MagicMock()
                self.acts.append(text)
                return act

            def exec(self, *a):
                return None
        with mock.patch.object(control_bar, "QMenu", FakeMenu):
            bar.show_discovered([{"name": "Z", "ip": "10.0.0.9", "via": "x"}])
        self.assertTrue(bar.is_expanded())
        self.assertTrue(bar.content.isVisibleTo(bar))
        self.assertNotIn("ZOWIE", bar.toggle_btn.text().upper())

    def test_reference_popup(self):
        w = self.make()
        self.assertEqual(w.ref_btn.text(), "Reference \u25be")
        w.show()
        w.ref_btn.click()
        app().processEvents()
        self.assertTrue(w.ref_popup.isVisible())
        self.assertIs(w.set_ref_btn.window(), w.ref_popup)
        self.assertIs(w.clear_ref_btn.window(), w.ref_popup)
        asked = []
        w._confirm = lambda t, x: asked.append((t, x)) or False
        w.set_ref_btn.click()
        self.assertFalse(w.ref_popup.isVisible())
        self.assertNotEqual(w.video.mode(), "set_ref")
        self.assertTrue(w.video.reference().is_complete())
        self.assertIn("Weet je het zeker?", asked[0][1])
        w._confirm = lambda t, x: True
        w.set_ref_btn.click()
        self.assertEqual(w.video.mode(), "set_ref")

    def test_confirm_buttons_ja_nee(self):
        w = self.make()
        from PySide6.QtWidgets import QMessageBox
        seen = {}

        def fake_exec(box):
            seen["buttons"] = sorted(b.text() for b in box.buttons())
            seen["default"] = box.defaultButton().text()
            nee = [b for b in box.buttons() if b.text() == "Nee"][0]
            nee.click()
            return 0
        with mock.patch.object(QMessageBox, "exec", fake_exec):
            self.assertFalse(w._confirm("T", "x"))
        self.assertEqual(seen["buttons"], ["Ja", "Nee"])
        self.assertEqual(seen["default"], "Nee")

        def fake_exec_yes(box):
            [b for b in box.buttons() if b.text() == "Ja"][0].click()
            return 0
        with mock.patch.object(QMessageBox, "exec", fake_exec_yes):
            self.assertTrue(w._confirm("T", "x"))

    def test_overlay_toggle_text_and_persist(self):
        w = self.make()
        self.assertEqual(w.ov_toggle.text(), "OVERLAY  UIT")
        self.assertFalse(w.ov_front.isEnabled())
        w.ov_toggle.click()
        self.assertEqual(w.ov_toggle.text(), "OVERLAY  AAN")
        self.assertTrue(w.ov_front.isEnabled())
        w.ov_behind.setChecked(True)
        ov = w.config.get("overlay")
        self.assertEqual((ov["enabled"], ov["side"]), (True, "behind"))

    def test_overlay_restore(self):
        for cfg, exp_on, exp_side in (
                ({"overlay": {"side": None}}, False, None),
                ({"overlay": {"side": "behind"}}, True, "behind"),
                ({"overlay": {"side": "front", "enabled": False}}, False, None),
                ({"overlay": {"side": "behind", "enabled": True}}, True, "behind")):
            w = self.make(cfg)
            self.assertEqual(w.ov_toggle.isChecked(), exp_on, cfg)
            self.assertEqual(w.video._overlay_side, exp_side, cfg)
            self.tearDown()
            self.win = None

    def test_empty_and_auto_feedback(self):
        w = self.make()
        from vto.ui import main_window as mw
        tips = []
        with mock.patch.object(mw.QToolTip, "showText", lambda *a, **k: tips.append(a[1])):
            # without frame
            w.video._frame = None
            w.empty_btn.click()
            self.assertIn("Geen beeld", w.status_label.text())
            w.auto_btn.click()
            self.assertIn("Geen beeld", w.status_label.text())
            w.video.set_frame(self.frame)
            # without complete ref
            ref = w.video.reference()
            saved = ref.to_dict()
            from vto.core.reference import Reference
            w.video.set_reference(Reference())
            w.auto_btn.click()
            self.assertIn("referentie", w.status_label.text())
            w.video.set_reference(Reference.from_dict(saved))
            # without empty frame (diff method)
            if w.analysis.values()["method"] == "diff":
                w.auto_btn.click()
                self.assertIn("Leeg beeld", w.status_label.text())
            # different-size empty frame
            w.video.set_frame(np.zeros((200, 300, 3), np.uint8))
            w.empty_btn.click()
            self.assertEqual(w.empty_btn.text(), "Leeg beeld \u2713")
            w.video.set_frame(self.frame)
            w.auto_btn.click()
            if w.analysis.values()["method"] == "diff":
                self.assertIn("ander formaat", w.status_label.text())
        self.assertGreaterEqual(len(tips), 5)
        # proper run
        w.empty_btn.click()
        shoe = self.frame.copy()
        shoe[260:330, 250:320] = 250
        w.video.set_frame(shoe)
        w.auto_btn.click()
        self.assertTrue(wait_until(lambda: w.auto_btn.isEnabled(), 6))
        self.assertEqual(w.auto_btn.text(), "Auto-meten")
        print(f"\n[auto] status={w.status_label.text()!r} measured={w.video.has_measurement()} readout={w.readout.text()}")
        # new clip resets Leeg beeld
        clip = recorder.write_clip([self.frame] * 3, os.path.join(self.tmp.name, "VTO_sprong_001.mp4"), 25)
        w._load_clip(clip)
        self.assertEqual(w.empty_btn.text(), "Leeg beeld")

    def test_recording_failed_message(self):
        w = self.make()
        from vto.ui import main_window as mw
        shown = []
        with mock.patch.object(mw.QMessageBox, "warning", lambda *a: shown.append(a[1:])):
            w._on_recording_failed("VTO mag niet schrijven in /x")
        self.assertIn("Opname mislukt", w.status_label.text())
        self.assertEqual(shown[0][0], "Opname mislukt")


if __name__ == "__main__":
    unittest.main(verbosity=2)
