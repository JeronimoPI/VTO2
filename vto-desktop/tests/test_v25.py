"""Uitslagen window: newest jump on top; delete/open still target the right jump."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from vto.core.results import ResultsStore  # noqa: E402
from vto.ui.results_dialog import ResultsDialog  # noqa: E402


class TestNewestFirst(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = ResultsStore(os.path.join(self.tmp.name, "r.db"))
        self.ids = [self.store.add_jump(os.path.join(self.tmp.name, f"c{i}.mp4"), {"name": n, "bib": str(i)}, {})
                    for i, n in enumerate(["An", "Bo", "Cas"])]
        self.dlg = ResultsDialog(self.store, lambda: self.tmp.name)
        self.dlg.refresh()

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_order_newest_first(self):
        ids = [self.dlg.table.item(r, 0).data(256) for r in range(self.dlg.table.rowCount())]
        self.assertEqual(ids, list(reversed(self.ids)))
        self.assertIn("Cas", self.dlg.table.item(0, 1).text())

    def test_store_order_stays_chronological(self):
        self.assertEqual([r["id"] for r in self.store.jumps()], self.ids)

    def test_delete_top_row_removes_newest(self):
        from unittest import mock
        from PySide6.QtWidgets import QMessageBox
        self.dlg.table.setCurrentCell(0, 0)
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.dlg._delete()
        self.assertEqual([r["id"] for r in self.store.jumps()], self.ids[:2])

    def test_filtered_athlete_newest_first(self):
        j = self.store.add_jump(os.path.join(self.tmp.name, "c9.mp4"), {"name": "An", "bib": "0"}, {})
        self.dlg.refresh()
        self.dlg.athlete.setCurrentIndex(self.dlg.athlete.findText(self.dlg.athlete.itemText(1)))
        self.assertEqual(self.dlg.table.item(0, 0).data(256), j)


if __name__ == "__main__":
    unittest.main()
