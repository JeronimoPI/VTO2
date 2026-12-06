import os, sys, tempfile
sys.path.insert(0, '/app/vto-desktop')
import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication
a = QApplication([])
from vto.config import Config
from vto.ui import style
from vto.ui.main_window import MainWindow
theme = sys.argv[1]; out = sys.argv[2]
d = tempfile.mkdtemp(); cfg = Config(os.path.join(d, 's.json')); cfg.set("updates", {"check_on_start": False})
w = MainWindow(cfg); w._ndi_started = True; w.resize(1600, 1000); style.apply_theme(theme); w.show()
f = np.full((720, 1280, 3), 110, np.uint8); f[400:, :] = (60, 120, 170)
w._on_live_frame(f)
ref = w.video.reference()
for i, p in {1: (600, 100), 2: (640, 650), 3: (760, 100), 4: (820, 650)}.items(): ref.set_point(i, p)
w._persist_reference(); w.video.set_measure_point((700, 420))
a.processEvents(); w.video.grab(); w.video._mag_pos = w.video._src_to_widget((640, 380)); a.processEvents()
w.grab().save(f'{out}_live.png')
w._clip_frames = [f.copy() for _ in range(10)]; w._clip_fps = 100.0; w.mode_btn.setEnabled(True)
w.mode_btn.setChecked(True)
for _ in range(30):
    a.processEvents(); import time; time.sleep(0.01)
w.grab().save(f'{out}_review.png')
print("video", w.video.size().toTuple(), "bottom", w.bottom.height(), "live", w.bottom.live.sizeHint().height(), "review", w.bottom.review.sizeHint().height())
os._exit(0)
