"""Render every window/dialog/tab in dark and light (offscreen) and save PNGs."""
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, "/app/vto-desktop")
from PySide6.QtWidgets import QApplication, QMessageBox, QToolTip, QLabel
from PySide6.QtCore import QPoint
app = QApplication.instance() or QApplication([])
from vto.config import Config
from vto.ui import style
from vto.ui.main_window import MainWindow

OUT = "/app/test_reports/shots_iter11"
tmp = tempfile.mkdtemp()
cfg = Config(os.path.join(tmp, "s.json"))
cfg.set("updates", {"check_on_start": False})
cfg.set("theme", "light"); cfg.save()
w = MainWindow(cfg)
print("startup theme from config:", style.current(), "combo:", w.settings.theme_combo.currentText())
w.resize(1600, 950); w.show(); app.processEvents()

def shot(widget, name):
    app.processEvents()
    widget.grab().save(f"{OUT}/{name}.png")

for theme_idx, theme in ((0, "dark"), (1, "light")):
    w.settings.theme_combo.setCurrentIndex(theme_idx); app.processEvents()
    if w.settings.theme_combo.currentData() != theme:
        w._on_theme_changed(theme)
    print(theme, "current:", style.current(), "config:", cfg.get("theme"))
    # main window with a foul readout
    w._last_measure = (3.1, True); w.foul_check.setChecked(True); w._style_readout()
    shot(w, f"{theme}_main_foul")
    w.foul_check.setChecked(False); w._style_readout()
    print(theme, "readout alert off:", w.readout.text())
    # settings tabs
    w.settings.resize(820, 640); w.settings.show()
    for i in range(w.settings.tabs.count()):
        w.settings.tabs.setCurrentIndex(i)
        shot(w.settings, f"{theme}_settings_{i}_{w.settings.tabs.tabText(i).replace(' ', '_').replace('&&', 'en')}")
    w.settings.hide()
    for attr in ("analysis", "competition", "results_dialog"):
        d = getattr(w, attr); d.resize(900, 650); d.show(); shot(d, f"{theme}_{attr}"); d.hide()
    w.up_next.resize(1280, 720); w.up_next.show(); shot(w.up_next, f"{theme}_upnext"); w.up_next.hide()
    shot(w.live_panel, f"{theme}_live_panel")
    mb = QMessageBox(QMessageBox.Warning, "Opname mislukt", "Testbericht: de camera reageert niet.\nProbeer opnieuw.",
                     QMessageBox.Ok | QMessageBox.Cancel, w)
    mb.show(); shot(mb, f"{theme}_messagebox"); mb.hide()
    for m in w.menuBar().findChildren(type(w.menuBar().actions()[0].menu())):
        if m.title():
            m.adjustSize(); shot(m, f"{theme}_menu_{m.title()}")
    QToolTip.showText(w.mapToGlobal(QPoint(100, 100)), "Netwerkkaart en videobron kiezen.", w)
    app.processEvents()
    tips = [t for t in app.topLevelWidgets() if t.metaObject().className() == "QTipLabel" and t.isVisible()]
    if tips:
        shot(tips[0], f"{theme}_tooltip")
    QToolTip.hideText()
    # slow-motion dialog with caption
    import numpy as np
    from vto.ui.slowmo_dialog import SlowmoDialog
    frames = [np.full((360, 640, 3), 120, np.uint8) for _ in range(10)]
    sd = SlowmoDialog(w, frames, 120.0, os.path.join(tmp, "c.mp4"), 4, 4, "blend", w.settings.interp(),
                      "TEST_Jan (12)  |  AV Test  |  Poging 2  |  -3.1 cm  |  OVERTREDING")
    sd.show(); shot(sd, f"{theme}_slowmo_dialog"); sd.close()
    sd2 = SlowmoDialog(w, frames, 120.0, os.path.join(tmp, "c.mp4"), 4, 4, "blend", w.settings.interp(), "")
    sd2.show(); shot(sd2, f"{theme}_slowmo_dialog_nocaption"); sd2.close()

# contrast audit of all visible labels/buttons: palette-resolved colours
print("done")
w.close()
