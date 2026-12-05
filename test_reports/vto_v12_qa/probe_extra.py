"""Probes: fragment control (no stepping), I after runtime default change, flow error table."""
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, "/app/vto-desktop")
sys.path.insert(0, "/app/test_reports/vto_v12_qa")
import numpy as np  # noqa: E402
import cv2  # noqa: E402

from test_v12_qa import scene, app  # noqa: E402
from vto.video.interp import flow_interpolate  # noqa: E402

a_ = app()
from vto.config import Config  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402

tmp = tempfile.mkdtemp()
cfg = Config(os.path.join(tmp, "s.json"))
cfg.set("updates", {"check_on_start": False})
cfg.set("interpolation", {"enabled": True, "factor": 2, "show_info": True})
w = MainWindow(cfg)

# 1. fragment control without stepping
w.settings.fi_fragment.setValue(0.5)
w.settings.fi_radius.setValue(1)
w._clip_frames = [scene(40 + 4 * i) for i in range(60)]
w._clip_fps = 60.0
w._timeline = None
w._review_mode = True
w.review.set_factor(8)
w._show_clip_frame(30)
t0 = time.monotonic()
w._prepare_fragment()
while w._fragment and time.monotonic() - t0 < 60:
    a_.processEvents()
    time.sleep(0.02)
print(f"[fragment control] done={w._fragment is None} in {time.monotonic() - t0:.1f}s progress_hidden={w.review.progress.isHidden()}")

# 2. I toggle after runtime default change and real _load_clip
p = os.path.join(tmp, "clip.mp4")
vw = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (320, 180))
for i in range(12):
    vw.write(scene(40 + 8 * i))
vw.release()
w.settings.fi_factor.setCurrentIndex(w.settings.fi_factor.findData(4))
w._interp_last = 2  # as after start with default 2 (user never touched the player combo since)
w._load_clip(p)
print("[I] after load factor", w.review.factor())
w._toggle_interp()
print("[I] after 1st I", w.review.factor())
w._toggle_interp()
print("[I] after 2nd I", w.review.factor(), "(expected 4 = factor the clip was opened with)")

# 3. flow error table
def err(x, t):
    return float(np.abs(x.astype(int) - t.astype(int)).mean())

for dx in (10, 20, 30, 40, 60):
    a, b = scene(100), scene(100 + dx)
    row = []
    for t in (0.25, 0.5, 0.75):
        truth = scene(100 + dx * t)
        est = flow_interpolate(a, b, t)
        blend = (a.astype(float) * (1 - t) + b.astype(float) * t).astype(np.uint8)
        near = a if t < 0.5 else b
        row.append(f"t={t}: flow {err(est, truth):.2f} blend {err(blend, truth):.2f} nearest {err(near, truth):.2f}")
    print(f"[flow dx={dx}] " + " | ".join(row))
if w._interp:
    w._interp.close()
w.close()
