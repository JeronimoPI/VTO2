"""Repro: overlay restore for configs with side='behind'. Run from /app/vto-desktop, offscreen."""
import json
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, "/app/vto-desktop")
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
from vto.config import Config  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402

for ov in ({"side": "front"}, {"side": "behind"}, {"side": "behind", "enabled": True},
           {"side": "front", "enabled": True}, {"side": None}):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "settings.json")
        json.dump({"overlay": ov}, open(p, "w"))
        w = MainWindow(Config(p))
        w._ndi_started = True
        print(f"stored={ov} -> toggle={w.ov_toggle.isChecked()} side={w.video._overlay_side} "
              f"saved={json.load(open(p))['overlay'] if os.path.exists(p) else None}")
        w.results.close()
        w.deleteLater()
        app.processEvents()
