"""Compare a full-frame recording with a ROI recording of the SAME camera stream.

The stream is replayed identically twice through the real CaptureThread -> crop -> encoder
(write_clip_pair) chain. Reports CPU time, dropped frames and clip resolution, and measures the
same take-off point (a bright marker = shoe tip) in both clips with the perspective reference.

    python tools/roi_compare.py [--width 1920 --height 1080 --fps 120 --seconds 3]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vto.core import geometry, roi as roi_core  # noqa: E402
from vto.core.reference import Reference  # noqa: E402
from vto.video import capture  # noqa: E402
from vto.video.capture import NS  # noqa: E402
from vto.video.recorder import find_raw, load_clip_frames  # noqa: E402

TIP_WORLD = (60.0, -4.3)      # cm: along the board, 4.3 cm over the null line (foul side)


def scene(w, h):
    """World cm -> image px, like a camera looking along the board."""
    sx, sy = w / 1280.0, h / 720.0
    img_pts = [(930 * sx, 215 * sy), (950 * sx, 600 * sy), (1050 * sx, 212 * sy), (1262 * sx, 598 * sy)]
    G = geometry.homography([(0, 0), (120, 0), (0, 20), (120, 20)], img_pts)
    ref = Reference()
    for i, p in enumerate(img_pts, 1):
        ref.set_point(i, p)
    tip = tuple(float(v) for v in geometry.apply_homography(G, *TIP_WORLD))
    return ref, tip


class ReplaySource:
    """Deterministic camera: identical frames + timestamps on every replay."""

    def __init__(self, w, h, fps, seconds, tip, clock):
        self.fps, self.n, self.i = float(fps), int(fps * seconds), 0
        self.clock, self.step = clock, int(NS / fps)
        rng = np.random.default_rng(3)
        self.base = rng.integers(40, 90, (h, w, 3), dtype=np.uint8)
        self.tip = (int(round(tip[0])), int(round(tip[1])))
        import threading

        self.hold_at, self.go = self.n - 12, threading.Event()   # pause until the clip has started

    def open(self):
        pass

    def read(self):
        if self.i == self.hold_at:
            self.go.wait(10)
        if self.i >= self.n:
            time.sleep(0.001)
            return False, None
        self.i += 1
        self.clock["t"] += self.step
        f = self.base.copy()
        x, y = self.tip
        f[y - 3:y + 4, x - 3:x + 4] = 255                # the shoe tip marker
        return True, f

    def release(self):
        pass


def record(w, h, fps, seconds, roi, tip, folder, name):
    clock = {"t": 0}
    src = ReplaySource(w, h, fps, seconds, tip, clock)
    th = capture.CaptureThread({"type": "device", "index": 0, "fps": fps}, pre_seconds=seconds + 1,
                               post_seconds=8 / fps, clock=lambda: clock["t"])
    th.set_roi(roi)
    saved = {}
    th.recording_saved.connect(lambda p: saved.setdefault("path", p))
    cpu0, wall0 = time.process_time(), time.perf_counter()
    import threading
    from unittest import mock

    with mock.patch.object(capture, "create_source", return_value=src):
        t = threading.Thread(target=th.run, daemon=True)
        t.start()
        while src.i < src.hold_at:
            time.sleep(0.002)
        th.start_recording(os.path.join(folder, name))
        src.go.set()
        while src.i < src.n:
            time.sleep(0.002)
        time.sleep(0.05)
        th.stop()
        t.join(10)
    from PySide6.QtCore import QCoreApplication

    end = time.monotonic() + 120
    while "path" not in saved and time.monotonic() < end:
        QCoreApplication.processEvents()
        time.sleep(0.01)
    cpu, wall = time.process_time() - cpu0, time.perf_counter() - wall0
    frames, clip_fps = load_clip_frames(find_raw(saved["path"]) or saved["path"])
    exp = th.last_clip.get("expected") or len(frames)          # from the clip's own timestamps
    return {"path": saved["path"], "frames": len(frames), "expected": exp, "dropped": exp - len(frames),
            "resolution": f"{frames[0].shape[1]}x{frames[0].shape[0]}", "fps": round(clip_fps, 3),
            "cpu_s": round(cpu, 2), "wall_s": round(wall, 2), "meta": roi_core.read_meta(saved["path"]),
            "frame": frames[len(frames) // 2]}


def measure(frame, live_ref, clip_roi):
    """Find the marker in the clip and measure it with the reference in CLIP coordinates."""
    gray = frame.max(axis=2)
    ys, xs = np.nonzero(gray >= 250)
    p = (float(xs.mean()), float(ys.mean()))
    ref = Reference.from_dict(live_ref.to_dict())
    ref.points = roi_core.to_clip(live_ref.points, clip_roi)
    return ref.signed_cm(p)


def run_compare(w=1920, h=1080, fps=120, seconds=3.0, folder=None):
    from PySide6.QtCore import QCoreApplication

    QCoreApplication.instance() or QCoreApplication([])
    folder = folder or tempfile.mkdtemp(prefix="vto-roi-")
    ref, tip = scene(w, h)
    xs = [p[0] for p in ref.points.values()] + [tip[0]]
    ys = [p[1] for p in ref.points.values()] + [tip[1]]
    roi = roi_core.clamp((int(min(xs)) - 40, int(min(ys)) - 40, int(max(xs) - min(xs)) + 81,
                          int(max(ys) - min(ys)) + 81), w, h)
    full = record(w, h, fps, seconds, None, tip, folder, "full.mp4")
    crop = record(w, h, fps, seconds, roi, tip, folder, "roi.mp4")
    full["cm"] = measure(full.pop("frame"), ref, None)
    crop["cm"] = measure(crop.pop("frame"), ref, tuple(crop["meta"]["roi"]))
    return {"source": f"{w}x{h} @ {fps} fps, {seconds:g} s", "roi": roi, "true_cm": TIP_WORLD[1],
            "full": full, "roi_clip": crop}


def report(res) -> str:
    f, r = res["full"], res["roi_clip"]
    rows = [("Clipresolutie", f["resolution"], r["resolution"]), ("Frames (verwacht)", f"{f['frames']} ({f['expected']})",
            f"{r['frames']} ({r['expected']})"), ("Weggelaten frames", f["dropped"], r["dropped"]),
            ("Frametempo clip", f["fps"], r["fps"]), ("CPU-tijd opname (s)", f["cpu_s"], r["cpu_s"]),
            ("Meting afzet (cm)", f"{f['cm']:.2f}", f"{r['cm']:.2f}")]
    out = [f"# ROI-vergelijking ({res['source']})", "", f"Opnamekader: {roi_core.describe(res['roi'])}; "
           f"echte afstand van het meetpunt: {res['true_cm']} cm.", "", "| | Volledig beeld | ROI |", "|---|---|---|"]
    out += [f"| {a} | {b} | {c} |" for a, b, c in rows]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--fps", type=int, default=120)
    ap.add_argument("--seconds", type=float, default=3.0)
    a = ap.parse_args()
    res = run_compare(a.width, a.height, a.fps, a.seconds)
    print(report(res))
    print(json.dumps({k: v for k, v in res.items()}, default=str)[:400])
    os._exit(0)
