"""Real-time capture benchmark (informational, NOT a release gate).

Measures on the current machine, with real threads and the Qt event loop:
  read fps      frames the capture thread pulled per second (must follow the source)
  display fps   frames painted per second, over the painted frames' own time span (cap: 60)
  clip          frames / fps of a 1 s + 1 s recording
for 120 and 240 fps sources, with a fast GUI and with a slow GUI (25 ms per paint).
Shared CI runners schedule threads unpredictably, so the numbers are reported, not asserted.
Usage (from vto-desktop/):  python benchmarks/bench_capture.py [report.json]
"""
import json
import os
import sys
import tempfile
import time
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from vto.video import capture, recorder, sources  # noqa: E402


class Cam(sources.VideoSource):
    def __init__(self, fps):
        self.fps, self.n = fps, 0

    def open(self):
        self._next = time.perf_counter()

    def read(self):
        wait = self._next - time.perf_counter()
        if wait > 0:
            time.sleep(wait)
        self._next += 1 / self.fps
        self.n += 1
        return True, np.zeros((270, 480, 3), np.uint8)

    def release(self):
        pass


def bench(app, fps, paint_ms):
    cam, shown, stats, saved = Cam(fps), [], [], {}

    def paint(_f):
        shown.append(time.perf_counter())
        if paint_ms:
            time.sleep(paint_ms / 1000)

    with tempfile.TemporaryDirectory() as d, mock.patch.object(capture, "create_source", return_value=cam):
        th = capture.CaptureThread({"type": "device"}, pre_seconds=1.0, post_seconds=1.0)
        th.frame_ready.connect(paint)                    # queued to this (GUI) thread, as in the app
        th.stats.connect(lambda r, w, h: stats.append(r), Qt.DirectConnection)
        th.recording_saved.connect(lambda p: saved.setdefault("p", p), Qt.DirectConnection)
        th.start()
        t0, rec = time.perf_counter(), False
        while time.perf_counter() - t0 < 4.0 or ("p" not in saved and time.perf_counter() - t0 < 30):
            if not rec and time.perf_counter() - t0 > 1.2:
                th.start_recording(os.path.join(d, "bench.mp4"))
                rec = True
            app.processEvents()
            time.sleep(0.001)
        th.stop()
        th.wait(3000)
        frames, clip_fps = recorder.load_clip_frames(saved["p"]) if "p" in saved else ([], 0.0)
    span = shown[-1] - shown[0] if len(shown) > 1 else 0
    return {"source_fps": fps, "paint_ms": paint_ms,
            "read_fps": round(sum(stats[1:]) / max(1, len(stats) - 1), 1) if stats else 0,
            "display_fps": round((len(shown) - 1) / span, 1) if span else 0,
            "clip_frames": len(frames), "clip_fps": round(clip_fps, 2)}


def main():
    app = QApplication.instance() or QApplication([])
    rows = [bench(app, fps, paint) for fps in (120, 240) for paint in (0, 25)]
    lines = ["| source fps | paint ms | read fps | display fps | clip frames | clip fps |",
             "|---|---|---|---|---|---|"]
    lines += [f"| {r['source_fps']} | {r['paint_ms']} | {r['read_fps']} | {r['display_fps']} | "
              f"{r['clip_frames']} | {r['clip_fps']} |" for r in rows]
    text = "### VTO capture benchmark (informational)\n\n" + "\n".join(lines) + "\n"
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(text)
    if len(sys.argv) > 1:
        with open(sys.argv[1], "w", encoding="utf-8") as fh:
            json.dump(rows, fh, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
