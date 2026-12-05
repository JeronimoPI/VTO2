"""Frame interpolation for review: estimated in-between frames at 2x/4x/8x.

The virtual timeline has (n - 1) * factor + 1 frames; virtual frame v lies between original
frames v // factor and v // factor + 1 at fraction (v % factor) / factor. Originals are never
changed; in-between frames are computed from the motion between their two neighbours.

Methods: "flow" (built in: dense optical flow from OpenCV, CPU) and "rife" (RIFE ncnn-Vulkan
executable on the GPU, used only when the executable is available; otherwise flow is used).
"""
from __future__ import annotations

import heapq
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from collections import OrderedDict
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

FACTORS = (1, 2, 4, 8)


class Timeline:
    """Maps virtual frame numbers to original frames and times (clip duration unchanged)."""

    def __init__(self, n_frames: int, fps: float, factor: int = 1):
        self.n = max(0, int(n_frames))
        self.fps = float(fps) if fps and fps > 0 else 30.0
        self.factor = factor if factor in FACTORS else 1

    @property
    def count(self) -> int:
        return (self.n - 1) * self.factor + 1 if self.n else 0

    @property
    def virtual_fps(self) -> float:
        return self.fps * self.factor

    def split(self, v: int) -> Tuple[int, int]:
        """(original index, sub step 0..factor-1)."""
        v = max(0, min(int(v), self.count - 1))
        return v // self.factor, v % self.factor

    def is_original(self, v: int) -> bool:
        return self.split(v)[1] == 0

    def time_ms(self, v: int) -> float:
        return v * 1000.0 / self.virtual_fps

    def from_original(self, i: int) -> int:
        return max(0, min(int(i), self.n - 1)) * self.factor

    def nearest_original(self, v: int) -> int:
        i, sub = self.split(v)
        return min(self.n - 1, i + (1 if sub * 2 >= self.factor else 0))


def _flow_size(shape) -> Tuple[int, int]:
    h, w = shape[:2]
    s = min(1.0, 960.0 / max(w, 1))
    return max(16, int(w * s)), max(16, int(h * s))


def flow_interpolate(a: np.ndarray, b: np.ndarray, t: float) -> np.ndarray:
    """Estimated frame at fraction t (0..1) between a and b, from bidirectional optical flow."""
    import cv2

    h, w = a.shape[:2]
    sw, sh = _flow_size(a.shape)
    ga = cv2.cvtColor(cv2.resize(a, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    gb = cv2.cvtColor(cv2.resize(b, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    args = dict(pyr_scale=0.5, levels=4, winsize=21, iterations=3, poly_n=7, poly_sigma=1.5, flags=0)
    f_ab = cv2.calcOpticalFlowFarneback(ga, gb, None, **args)
    f_ba = cv2.calcOpticalFlowFarneback(gb, ga, None, **args)
    scale = np.array([w / sw, h / sh], np.float32)
    f_ab = cv2.resize(f_ab, (w, h)) * scale
    f_ba = cv2.resize(f_ba, (w, h)) * scale
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    # pixel x at time t came from a at x - t*F_ab and goes to b at x - (1-t)*F_ba
    wa = cv2.remap(a, gx - t * f_ab[..., 0], gy - t * f_ab[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    wb = cv2.remap(b, gx - (1 - t) * f_ba[..., 0], gy - (1 - t) * f_ba[..., 1], cv2.INTER_LINEAR,
                   borderMode=cv2.BORDER_REPLICATE)
    return cv2.addWeighted(wa, 1.0 - t, wb, t, 0.0)


def rife_executable() -> Optional[str]:
    """Bundled (or installed) rife-ncnn-vulkan executable, if any."""
    name = "rife-ncnn-vulkan.exe" if sys.platform == "win32" else "rife-ncnn-vulkan"
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    for cand in (os.path.join(base, "rife", name), os.path.join(base, "tools", "rife", name)):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return shutil.which(name)


def rife_interpolate(a: np.ndarray, b: np.ndarray, t: float, exe: str, gpu: str = "auto") -> np.ndarray:
    """One frame via RIFE (v4 models support any t). gpu: 'auto' | 'gpu' | 'cpu'."""
    import cv2

    with tempfile.TemporaryDirectory(prefix="vto_rife_") as d:
        pa, pb, po = (os.path.join(d, n) for n in ("a.png", "b.png", "o.png"))
        cv2.imwrite(pa, a)
        cv2.imwrite(pb, b)
        model = os.path.join(os.path.dirname(exe), "rife-v4.6")
        cmd = [exe, "-0", pa, "-1", pb, "-o", po, "-s", f"{t:.4f}"]
        if os.path.isdir(model):
            cmd += ["-m", model]
        if gpu == "cpu":
            cmd += ["-g", "-1"]
        subprocess.run(cmd, capture_output=True, timeout=60, check=True)
        out = cv2.imread(po)
    if out is None:
        raise RuntimeError("RIFE gaf geen beeld terug")
    return out


class Interpolator:
    """Background computation with an LRU cache around the current position.

    request(center) re-prioritises: frames nearest to the current position first, in both
    directions; a new request cancels pending work (generation counter). `on_ready(v)` is
    called from the worker thread when frame v is available.
    """

    def __init__(self, frames: List[np.ndarray], timeline: Timeline, method: str = "flow",
                 gpu: str = "auto", cache_mb: int = 1024, radius: int = 8,
                 on_ready: Optional[Callable[[int], None]] = None,
                 on_notice: Optional[Callable[[str], None]] = None):
        self.frames, self.timeline = frames, timeline
        self.cache_bytes = max(64, int(cache_mb)) * 1024 * 1024
        self.radius = max(1, int(radius))
        self.on_ready, self.on_notice = on_ready, on_notice
        self.gpu = gpu
        self.method = method
        self._rife = rife_executable() if method == "rife" else None
        if method == "rife" and not self._rife:
            self.method = "flow"
            self._notice("AI (RIFE) is niet beschikbaar op deze computer; de ingebouwde methode wordt gebruikt.")
        self._cache: "OrderedDict[Tuple[int, int, int], np.ndarray]" = OrderedDict()
        self._size = 0
        self._lock = threading.Condition()
        self._queue: list = []
        self._gen = 0
        self._stop = False
        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()

    def _notice(self, text: str) -> None:
        if self.on_notice:
            self.on_notice(text)

    def _key(self, v: int) -> Tuple[int, int, int]:
        i, sub = self.timeline.split(v)
        return i, sub, self.timeline.factor

    def get(self, v: int) -> Optional[np.ndarray]:
        """Frame v if ready (originals always), else None."""
        i, sub = self.timeline.split(v)
        if sub == 0:
            return self.frames[i]
        with self._lock:
            img = self._cache.get(self._key(v))
            if img is not None:
                self._cache.move_to_end(self._key(v))
            return img

    def compute(self, v: int) -> np.ndarray:
        """Frame v now (blocking), cached."""
        img = self.get(v)
        if img is not None:
            return img
        i, sub = self.timeline.split(v)
        a, b = self.frames[i], self.frames[min(i + 1, len(self.frames) - 1)]
        t = sub / self.timeline.factor
        img = None
        if self.method == "rife" and self._rife:
            try:
                img = rife_interpolate(a, b, t, self._rife, self.gpu)
            except Exception as exc:  # noqa: BLE001
                self.method = "flow"
                self._notice(f"AI (RIFE) mislukt ({type(exc).__name__}); de ingebouwde methode wordt gebruikt.")
        if img is None:
            img = flow_interpolate(a, b, t)
        self._store(self._key(v), img)
        return img

    def _store(self, key, img) -> None:
        with self._lock:
            if key in self._cache:
                return
            self._cache[key] = img
            self._size += img.nbytes
            while self._size > self.cache_bytes and len(self._cache) > 1:
                _k, old = self._cache.popitem(last=False)
                self._size -= old.nbytes

    def missing(self, v_from: int, v_to: int) -> List[int]:
        lo, hi = max(0, v_from), min(self.timeline.count - 1, v_to)
        return [v for v in range(lo, hi + 1) if not self.timeline.is_original(v) and self.get(v) is None]

    def request(self, center: int, radius_frames: Optional[int] = None) -> None:
        """Prepare in-between frames around `center` (both directions); cancels older work."""
        r = (radius_frames if radius_frames is not None else self.radius) * self.timeline.factor
        todo = self.missing(center - r, center + r)
        with self._lock:
            self._gen += 1
            self._queue = [(abs(v - center), v, self._gen) for v in todo]
            heapq.heapify(self._queue)
            self._lock.notify_all()

    def pending(self) -> int:
        with self._lock:
            return len(self._queue)

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()
            self._size = 0
            self._queue = []
            self._gen += 1

    def close(self) -> None:
        with self._lock:
            self._stop = True
            self._queue = []
            self._lock.notify_all()

    def _work(self) -> None:
        while True:
            with self._lock:
                while not self._queue and not self._stop:
                    self._lock.wait()
                if self._stop:
                    return
                _d, v, gen = heapq.heappop(self._queue)
                if gen != self._gen:
                    continue
            if self.get(v) is not None:
                continue
            try:
                self.compute(v)
            except Exception as exc:  # noqa: BLE001
                self._notice(f"Tussenbeeld berekenen mislukt: {exc}")
                continue
            if self.on_ready and not self._stop:
                try:
                    self.on_ready(v)
                except RuntimeError:            # receiver (window) already deleted
                    return


def frame_info(timeline: Timeline, v: int) -> Dict:
    i, sub = timeline.split(v)
    return {"virtual": v, "original": i, "sub": sub, "is_original": sub == 0,
            "time_ms": timeline.time_ms(v), "source_fps": timeline.fps,
            "virtual_fps": timeline.virtual_fps, "factor": timeline.factor,
            "between": (i, min(i + 1, timeline.n - 1))}


# ---- speed test -------------------------------------------------------------------------
def _bench_pair(size: Tuple[int, int]) -> Tuple[np.ndarray, np.ndarray]:
    """Two textured frames with a moving disk (deterministic)."""
    import cv2

    w, h = size
    rng = np.random.default_rng(7)
    base = cv2.GaussianBlur(rng.integers(0, 255, (h, w, 3), dtype=np.uint8), (0, 0), 3)
    a, b = base.copy(), base.copy()
    cv2.circle(a, (w // 3, h // 2), h // 8, (40, 200, 240), -1)
    cv2.circle(b, (w // 3 + w // 40, h // 2), h // 8, (40, 200, 240), -1)
    return a, b


def benchmark(size: Tuple[int, int] = (1920, 1080), runs: int = 3, gpu: str = "auto",
              methods=("flow", "rife")) -> Dict[str, Optional[float]]:
    """Seconds per in-between frame for each method on this computer (None = not available)."""
    import time

    a, b = _bench_pair(size)
    out: Dict[str, Optional[float]] = {}
    for m in methods:
        exe = rife_executable() if m == "rife" else None
        if m == "rife" and not exe:
            out[m] = None
            continue
        fn = (lambda: rife_interpolate(a, b, 0.5, exe, gpu)) if m == "rife" else (lambda: flow_interpolate(a, b, 0.5))
        try:
            fn()                                    # warm-up (library / model load)
            t0 = time.perf_counter()
            for _ in range(runs):
                fn()
            out[m] = (time.perf_counter() - t0) / runs
        except Exception:  # noqa: BLE001
            out[m] = None
    return out


PREP_LIMIT_S = 30.0       # preparing the take-off fragment should not take longer than this
STEP_LIMIT_S = 0.25       # stepping feels immediate below this


def recommend(results: Dict[str, Optional[float]], source_fps: float, fragment_s: float = 0.5,
              speed: float = 0.5) -> Dict:
    """Best method + multiplier for this computer, with a Dutch explanation per method."""
    names = {"flow": "Ingebouwd", "rife": "AI (RIFE)"}
    fps = source_fps if source_fps and source_fps > 0 else 30.0
    originals = max(1, round(2 * fragment_s * fps))         # +- fragment around the take-off
    rows, choice = [], None
    for m in ("rife", "flow"):                              # RIFE first: better quality
        t = results.get(m)
        if t is None:
            rows.append(f"{names[m]}: niet beschikbaar")
            continue
        prep = {f: originals * (f - 1) * t for f in (2, 4, 8)}
        live = [f for f in (2, 4, 8) if fps * speed * (f - 1) * t <= 1.0]
        rows.append(f"{names[m]}: {t * 1000:.0f} ms per tussenbeeld \u00b7 voorbereiden "
                    + " / ".join(f"{f}\u00d7 {prep[f]:.0f} s" for f in (2, 4, 8))
                    + (f" \u00b7 vloeiend afspelen tot {max(live)}\u00d7" if live else ""))
        ok = [f for f in (8, 4, 2) if prep[f] <= PREP_LIMIT_S]
        if choice is None and ok:
            choice = (m, ok[0], prep[ok[0]], t, bool(live and max(live) >= ok[0]))
    if choice is None:
        avail = [(results[m], m) for m in ("flow", "rife") if results.get(m) is not None]
        if not avail:
            return {"method": None, "factor": None, "rows": rows,
                    "text": "Geen methode werkte op deze computer; tussenbeelden worden afgeraden."}
        t, m = min(avail)
        choice = (m, 2, originals * t, t, False)
    m, f, prep, t, live = choice
    text = (f"Advies: {names[m]} {f}\u00d7. Fragment rond de afzet voorbereiden duurt ongeveer {prep:.0f} s"
            + ("; stappen gaat direct." if t <= STEP_LIMIT_S else "; stappen per tussenbeeld kost even tijd.")
            + (" Afspelen is vloeiend zonder voorbereiden." if live else " Gebruik 'Fragment voorbereiden' voor vloeiend afspelen."))
    return {"method": m, "factor": f, "rows": rows, "text": text}
