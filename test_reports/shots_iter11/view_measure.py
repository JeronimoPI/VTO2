import os, sys, traceback
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, "/app/vto-desktop")
import numpy as np
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from vto.core.reference import Reference
from vto.ui.video_view import VideoView

errs = []
sys.excepthook = lambda *a: errs.append("".join(traceback.format_exception(*a)))

def view_with(pts, alert=True):
    v = VideoView(); v.resize(1280, 720)
    v.set_frame(np.full((720, 1280, 3), 90, np.uint8))
    r = Reference()
    for k, p in pts.items():
        r.set_point(k, p)
    v.set_reference(r); v.set_foul_alert(alert)
    return v

cust = {1: (930, 215), 2: (950, 600), 3: (1050, 212), 4: (1262, 598)}
for alert in (True, False):
    v = view_with(cust, alert)
    got = []
    v.measured.connect(lambda cm, f: got.append((round(cm, 2), f)))
    v._do_measure((850, 400)); v.grab().save(f"/app/test_reports/shots_iter11/measure_neg_alert{alert}.png")
    v._do_measure((1156, 405)); v._do_measure((940, 407.5))
    print("alert", alert, got)

for name, pts in {"p1==p2": {1: (100, 100), 2: (100, 100), 3: (200, 100), 4: (200, 300)},
                  "34 on null": {1: (100, 100), 2: (100, 300), 3: (100, 150), 4: (100, 250)}}.items():
    errs.clear()
    try:
        v = view_with(pts)
        v.grab()
        v._do_measure((300, 300))
        print(name, "no exception; excepthook errs:", len(errs), (errs[0].splitlines()[-1] if errs else ""))
    except Exception as e:
        print(name, "EXCEPTION", type(e).__name__, e)
