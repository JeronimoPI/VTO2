import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from vto.core.results import FOUL, VALID, context_rows, live_summary, next_in_order  # noqa: E402

ATHLETES = [{"name": "An", "bib": "1"}, {"name": "Bo", "bib": "2"}, {"name": "Cas", "bib": "3"}]
CTX = {"competition": "Meeting", "discipline": "Verspringen", "group": "18:20 Pupillen"}


class TestOrderLogic(unittest.TestCase):
    def test_next_in_order_wraps_to_next_round(self):
        self.assertEqual(next_in_order(0, 1, 3), (1, 1))
        self.assertEqual(next_in_order(2, 1, 3), (0, 2))
        self.assertEqual(next_in_order(0, 4, 0), (0, 4))

    def test_live_summary_follows_start_list(self):
        rows = [{"athlete": "Cas", "bib": "3", "verdict": VALID, "distance_cm": 5.0},
                {"athlete": "Cas", "bib": "3", "verdict": VALID, "distance_cm": 2.5},
                {"athlete": "An", "bib": "1", "verdict": FOUL, "distance_cm": 1.0},
                {"athlete": "Zed", "verdict": VALID, "distance_cm": 9.0}]
        out = live_summary(rows, ["1 – An", "2 – Bo", "3 – Cas"])
        self.assertEqual([(s["order"], s["athlete"], s["best_valid_cm"], s["fouls"]) for s in out],
                         [(1, "1 – An", None, 1), (2, "2 – Bo", None, 0), (3, "3 – Cas", 2.5, 0),
                          (None, "Zed", 9.0, 0)])

    def test_context_rows(self):
        now = datetime.now(timezone.utc)
        rows = [{"competition": "Meeting", "discipline": "Verspringen", "grp": "18:20 Pupillen", "created_at": now.isoformat()},
                {"competition": "Meeting", "discipline": "Verspringen", "grp": "19:00 Mini", "created_at": now.isoformat()},
                {"competition": "", "discipline": "", "grp": "", "created_at": now.isoformat()},
                {"competition": "", "discipline": "", "grp": "", "created_at": (now - timedelta(days=3)).isoformat()}]
        self.assertEqual(context_rows(rows, CTX), [rows[0]])
        self.assertEqual(context_rows(rows, {}), [rows[2]])


class TestJumpOrderInWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from vto.config import Config
        from vto.ui.main_window import MainWindow

        self.tmp = tempfile.TemporaryDirectory()
        cfg = Config(os.path.join(self.tmp.name, "settings.json"))
        cfg.set("atletieknu", {"enabled": True, "competition": {"name": "Meeting"},
                               "discipline": {"name": "Verspringen"}, "group": {"name": "Pupillen"},
                               "event": {"time": "18:20"}, "athletes": ATHLETES})
        cfg.save()
        self.win = MainWindow(Config(cfg.path))
        self.win._ndi_started = True

    def tearDown(self):
        self.win.results.close()
        self.win.deleteLater()
        self.tmp.cleanup()

    def _record(self):
        """Simulate REC for the athlete in the field + opening the clip in review."""
        n = len(self.win.results.jumps()) + 1
        path = os.path.join(self.tmp.name, f"VTO_sprong_{n:03d}.mp4")
        self.win._last_recorded_id = self.win.results.add_jump(
            path, self.win._current_athlete(), self.win._competition_context())
        self.win._current_jump_id = self.win._last_recorded_id
        self.win._review_mode = True
        return self.win._last_recorded_id

    def test_start_list_order_in_field(self):
        combo = self.win.athlete_combo
        self.assertEqual([combo.itemText(i) for i in range(3)], ["1. 1 – An", "2. 2 – Bo", "3. 3 – Cas"])
        self.assertEqual(combo.currentIndex(), 0)
        self.assertEqual(self.win.round_label.text(), "RONDE 1")

    def test_advance_only_after_verdict_and_wrap(self):
        combo = self.win.athlete_combo
        jid = self._record()
        self.win.results.set_measurement(jid, 3.0, False)
        self.win._refresh_verdict_panel()
        self.assertEqual(combo.currentIndex(), 0)  # measuring alone does not advance
        self.win.valid_btn.click()
        self.assertEqual(combo.currentIndex(), 1)
        self.win.foul_btn.click()  # changing the same jump again: no second advance
        self.assertEqual(combo.currentIndex(), 1)
        for _ in range(2):
            self._record()
            self.win.foul_btn.click()
        self.assertEqual(combo.currentIndex(), 0)
        self.assertEqual(self.win.round_label.text(), "RONDE 2")
        self.assertEqual(self.win.config.get("atletieknu")["cursor"], {"index": 0, "round": 2})

    def test_older_jump_or_other_athlete_does_not_advance(self):
        first = self._record()
        self.win.valid_btn.click()  # -> Bo
        self._record()  # Bo's jump is now the latest
        self.win._current_jump_id = first  # official corrects An's older jump
        self.win.foul_btn.click()
        self.assertEqual(self.win.athlete_combo.currentIndex(), 1)
        self.win.athlete_combo.setCurrentIndex(2)  # typed/chosen someone else than the cursor
        self.win.athlete_combo.activated.emit(2)
        self.assertEqual(self.win._cursor(), (2, 1))

    def test_live_panel_rows_and_toggle(self):
        jid = self._record()
        self.win.results.set_measurement(jid, 4.2, False)
        self.win.valid_btn.click()
        jid = self._record()
        self.win.results.set_measurement(jid, 1.0, True)
        self.win.foul_btn.click()
        panel = self.win.live_panel
        self.assertEqual(panel.table.rowCount(), 3)
        self.assertEqual(panel.row_values(0), ["1", "1 – An", "4.2", "0"])
        self.assertEqual(panel.row_values(1), ["2", "2 – Bo", "—", "1"])
        self.assertIn("ronde 1", panel.context_label.text())
        self.assertTrue(panel.table.item(2, 1).font().bold())  # Cas is up
        self.win.live_btn.click()
        self.assertFalse(panel.isVisibleTo(self.win))
        self.assertFalse(self.win.config.get("live_panel"))

    def test_up_next_display_follows_order(self):
        win = self.win
        win.up_next.show()
        win._refresh_up_next()
        up = win.up_next
        self.assertEqual((up.now_name.text(), up.now_info.text()), ("An", "1"))
        self.assertEqual((up.next_title.text(), up.next_name.text()), ("VOLGENDE", "Bo"))
        self.assertIn("RONDE 1", up.event_label.text())
        self.assertIn("Verspringen", up.event_label.text())
        for _ in range(2):
            self._record()
            win.valid_btn.click()
        self.assertEqual((up.now_name.text(), up.next_name.text()), ("Cas", "An"))
        self.assertEqual(up.next_title.text(), "VOLGENDE  ·  RONDE 2")
        win.athlete_combo.activated.emit(0)  # official picks An by hand
        self.assertEqual(up.now_name.text(), "An")
        up.close()

    def test_up_next_manual_mode(self):
        from vto.ui.up_next_window import athlete_lines

        self.win.competition.enable.setChecked(False)
        self.win._on_link_toggled(False)
        self.win.up_next.show()
        self.win.athlete_combo.setEditText("512 Lisa Peeters")
        self.assertEqual(self.win.up_next.now_name.text(), "Lisa Peeters")
        self.assertEqual(self.win.up_next.now_info.text(), "512")
        self.assertEqual(self.win.up_next.next_name.text(), "—")
        self.assertEqual(athlete_lines({"bib": "77", "name": ""}), ("Borstnummer 77", ""))
        self.assertEqual(athlete_lines({"name": "An", "bib": "1", "club": "AC X"}), ("An", "1 · AC X"))
        self.win.up_next.close()

    def test_manual_mode_has_no_auto_advance(self):
        self.win.competition.enable.setChecked(False)
        self.win._on_link_toggled(False)
        self.win.athlete_combo.setEditText("Lisa")
        self._record()
        self.win.valid_btn.click()
        self.assertEqual(self.win.athlete_combo.currentText(), "Lisa")
        self.assertEqual(self.win.live_panel.row_values(0)[1], "Lisa")
        self.assertEqual(self.win.round_label.text(), "")


def tearDownModule():
    try:
        from tests.qtclean import dispose_all
    except ImportError:
        from qtclean import dispose_all
    dispose_all()


if __name__ == "__main__":
    unittest.main()
