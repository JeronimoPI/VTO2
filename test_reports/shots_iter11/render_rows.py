import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, "/app/vto-desktop")
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from vto.config import Config
from vto.ui import style
from vto.ui.main_window import MainWindow
OUT = "/app/test_reports/shots_iter11"
tmp = tempfile.mkdtemp()
cfg = Config(os.path.join(tmp, "s.json")); cfg.set("updates", {"check_on_start": False}); cfg.save()
w = MainWindow(cfg); w.resize(1600, 950); w.show(); app.processEvents()
ids = []
for i, (nm, cm, foul) in enumerate([("TEST_Anna", 12.3, False), ("TEST_Bram", 3.1, True), ("TEST_Anna", 0.0, False)]):
    j = w.results.add_jump(os.path.join(tmp, f"c{i}.mp4"), {"name": nm, "bib": str(10 + i)}, {})
    w.results.set_measurement(j, cm, foul); ids.append(j)
for theme in ("dark", "light"):
    w._on_theme_changed(theme); app.processEvents()
    w._refresh_live(); app.processEvents()
    w.live_panel.grab().save(f"{OUT}/{theme}_live_panel_rows.png")
    w.results_dialog.resize(900, 400); w.results_dialog.show(); w.results_dialog.refresh_table(); app.processEvents()
    w.results_dialog.grab().save(f"{OUT}/{theme}_results_rows.png"); w.results_dialog.hide()
    w.up_next.resize(1280, 720); w.up_next.show(); w.up_next.show_result("TEST_Anna", True, 12.3); app.processEvents()
    w.up_next.grab().save(f"{OUT}/{theme}_upnext_result.png"); w.up_next.hide()
    w.review.grab().save(f"{OUT}/{theme}_review_controls.png")
    print(theme, "results table dist col:", [w.results_dialog.table.item(r, 3).text() for r in range(w.results_dialog.table.rowCount())])
w.close()
