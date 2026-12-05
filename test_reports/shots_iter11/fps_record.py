import os, sys
sys.path.insert(0, "/app/vto-desktop"); sys.path.insert(0, "/app/vto-desktop/tests")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from unittest import mock
import numpy as np
from PySide6.QtCore import QCoreApplication
app = QCoreApplication.instance() or QCoreApplication([])
from vto.video import capture
from vto.video.capture import NS
from vto.video.recorder import missing_frames_warning

def run(kind, src_fps, max_fps, live=None, seconds=3):
    clock = {"t": 0}; step = int(NS / src_fps)
    class Src:
        fps = float(src_fps)
        def open(self): pass
        def read(self):
            clock["t"] += step
            if live and clock["t"] >= NS // 2 and not live.get("done"):
                th.set_max_fps(live["fps"]); live["done"] = True
            if clock["t"] >= NS and not th._recording and not th.last_clip and not th._output_path:
                th.start_recording("/tmp/none.mp4")
            if clock["t"] > seconds * NS: th.stop()
            return True, np.zeros((4, 4, 3), np.uint8)
        def release(self): pass
    th = capture.CaptureThread({"type": kind, "fps": src_fps}, pre_seconds=0.5, post_seconds=1.0,
                               clock=lambda: clock["t"], max_fps=max_fps)
    with mock.patch.object(capture, "write_clip_pair", return_value="/tmp/none.mp4"):
        with mock.patch.object(capture, "create_source", return_value=Src()):
            th.run()
    return th

for label, args in {"device 120->max60 (camera ignores request)": ("device", 120, 60),
                    "device 120, live 120->60": ("device", 120, 120, {"fps": 60}),
                    "device 60 max 120": ("device", 60, 120),
                    "ndi 60 max 120": ("ndi", 60, 120),
                    "ndi 120 max 100": ("ndi", 120, 100)}.items():
    th = run(*args)
    print(label, th.last_clip, "warning:", missing_frames_warning(th.last_clip))
