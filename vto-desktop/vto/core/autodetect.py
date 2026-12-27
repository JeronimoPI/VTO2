"""Find the front tip of the take-off shoe automatically.

Offline method: compare the chosen frame with an 'empty' frame (nobody on the board,
by default the first frame of the clip's pre-roll). Changed pixels near the plank form
the athlete's foot; the changed pixel furthest toward the sand side is the shoe tip.
Work is done on a crop around the plank, so scanning a whole clip stays fast.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

import numpy as np

from .geometry import signed_distance
from .reference import Reference

Point = Tuple[float, float]


def forward_sign(ref: Reference) -> float:
    """+1/-1 so that sign * signed_distance is positive on the sand side."""
    p3, p4 = ref.points[3], ref.points[4]
    mid = ((p3[0] + p4[0]) / 2.0, (p3[1] + p4[1]) / 2.0)
    return -1.0 if signed_distance(ref.null_line(), mid) > 0 else 1.0


def _fields(shape, ref: Reference, back_cm: float, ahead_cm: float, margin: float = 0.15):
    """Per-pixel forward distance (cm, + = sand side) and the region of interest mask."""
    h, w = shape[:2]
    a, b, c = ref.null_line()
    cmpp = ref.scale_cm_per_px()
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    H = ref.plane_map()
    if H is not None:                        # perspective-correct, like the manual measurement
        from .geometry import apply_homography

        fwd = (-apply_homography(H, xs.astype(np.float64), ys.astype(np.float64))[1]).astype(np.float32)
        w = H[2, 0] * xs + H[2, 1] * ys + H[2, 2]
        fwd[w * ref._w_sign <= 0] = np.inf       # beyond the horizon: never in the plank region
    else:
        fwd = forward_sign(ref) * (a * xs + b * ys + c) * cmpp
    t = -b * xs + a * ys  # position along the null line
    p1, p2 = ref.points[1], ref.points[2]
    t1, t2 = -b * p1[0] + a * p1[1], -b * p2[0] + a * p2[1]
    lo, hi = min(t1, t2), max(t1, t2)
    pad = (hi - lo) * margin
    roi = (fwd >= -back_cm) & (fwd <= ahead_cm) & (t >= lo - pad) & (t <= hi + pad)
    return fwd, roi


def roi_bbox(shape, ref: Reference, back_cm: float = 60.0, ahead_cm: float = 40.0):
    """(x0, y0, x1, y1) pixel box around the plank region."""
    _fwd, roi = _fields(shape, ref, back_cm, ahead_cm)
    ys, xs = np.nonzero(roi)
    if len(xs) == 0:
        h, w = shape[:2]
        return 0, 0, w, h
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def shadow_mask(frame: np.ndarray, background: np.ndarray) -> np.ndarray:
    """Pixels that only got darker with the same colour (a shadow, e.g. of a judge), bool."""
    import cv2

    f = cv2.GaussianBlur(frame, (5, 5), 0).astype(np.float32) + 1.0
    g = cv2.GaussianBlur(background, (5, 5), 0).astype(np.float32) + 1.0
    fs, gs = f.sum(axis=2), g.sum(axis=2)
    ratio = fs / gs
    chroma = np.abs(f / fs[..., None] - g / gs[..., None]).max(axis=2)
    return (ratio > SHADOW_RATIO[0]) & (ratio < SHADOW_RATIO[1]) & (chroma < SHADOW_CHROMA)


SHADOW_RATIO = (0.35, 0.92)     # a shadow keeps 35-92 % of the light; a shoe is darker or another colour
SHADOW_CHROMA = 0.05


class TipDetector:
    """Precomputes the plank region once per frame size + reference."""

    def __init__(self, shape, ref: Reference, back_cm: float = 60.0, ahead_cm: float = 40.0,
                 min_area_cm2: float = 4.0):
        if not ref.is_complete() or ref.scale_cm_per_px() is None:
            raise ValueError("Zet eerst de volledige referentie (4 punten).")
        self.shape = tuple(shape[:2])
        fwd, roi = _fields(shape, ref, back_cm, ahead_cm)
        self.x0, self.y0, self.x1, self.y1 = roi_bbox(shape, ref, back_cm, ahead_cm)
        self.fwd = fwd[self.y0:self.y1, self.x0:self.x1]
        self.roi = roi[self.y0:self.y1, self.x0:self.x1].astype(np.uint8)
        cmpp = ref.scale_cm_per_px()
        self.min_area_px = min_area_cm2 / (cmpp * cmpp)

    def _crop(self, img: np.ndarray) -> np.ndarray:
        return img[self.y0:self.y1, self.x0:self.x1]

    def mask(self, frame: np.ndarray, background: np.ndarray, threshold: int = 35,
             shadow: bool = False) -> np.ndarray:
        """Changed pixels inside the plank region (crop coordinates, uint8 0/1)."""
        import cv2

        if frame.shape[:2] != self.shape or background.shape[:2] != self.shape:
            raise ValueError("Het lege beeld heeft een andere grootte dan dit frame.")
        f, g = self._crop(frame), self._crop(background)
        diff = cv2.absdiff(f, g).max(axis=2)
        diff = cv2.GaussianBlur(diff, (5, 5), 0)
        m = (diff > threshold).astype(np.uint8)
        if shadow:
            m[shadow_mask(f, g)] = 0
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        return m & self.roi

    def tip(self, frame: np.ndarray, background: np.ndarray, threshold: int = 35, shadow: bool = False):
        """(point in source px, forward cm) of the shoe tip, or None."""
        import cv2

        m = self.mask(frame, background, threshold, shadow)
        n, labels, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
        if n <= 1:
            return None
        best = int(np.argmax(stats[1:, cv2.CC_STAT_AREA])) + 1
        if stats[best, cv2.CC_STAT_AREA] < self.min_area_px:
            return None
        ys, xs = np.nonzero(labels == best)
        f = self.fwd[ys, xs]
        i = int(np.argmax(f))
        return (float(xs[i] + self.x0), float(ys[i] + self.y0)), float(f[i])


def find_shoe_tip(frame: np.ndarray, background: np.ndarray, ref: Reference,
                  threshold: int = 35, back_cm: float = 60.0, ahead_cm: float = 40.0,
                  min_area_cm2: float = 4.0, shadow: bool = False) -> Optional[Point]:
    """Return the shoe tip (source px) or None if no foot is found near the plank."""
    if frame.shape != background.shape:
        raise ValueError("Het lege beeld heeft een andere grootte dan dit frame.")
    res = TipDetector(frame.shape, ref, back_cm, ahead_cm, min_area_cm2).tip(frame, background, threshold, shadow)
    return res[0] if res else None


def pick_takeoff_frame(forward: List[Optional[float]], still_cm: float = 1.5,
                       band: Tuple[float, float] = (-30.0, 15.0)) -> Optional[int]:
    """Choose the take-off frame from the per-frame tip position (cm, + = sand side).

    The planted foot barely moves: take the longest run of 'still' frames whose tip is near
    the line, and within it the LAST frame: the moment the take-off foot leaves the ground.
    Falls back to the frame whose tip is closest to the line within the band.
    """
    n = len(forward)

    def still(i: int) -> bool:
        f = forward[i]
        if f is None or not (band[0] <= f <= band[1]):
            return False
        prev_ok = i > 0 and forward[i - 1] is not None and abs(f - forward[i - 1]) <= still_cm
        next_ok = i < n - 1 and forward[i + 1] is not None and abs(forward[i + 1] - f) <= still_cm
        return prev_ok or next_ok

    best_run: List[int] = []
    run: List[int] = []
    for i in range(n):
        if still(i):
            run.append(i)
        else:
            if len(run) > len(best_run):
                best_run = run
            run = []
    if len(run) > len(best_run):
        best_run = run
    if len(best_run) >= 2:
        return best_run[-1]

    near = [i for i, f in enumerate(forward) if f is not None and band[0] <= f <= band[1]]
    if not near:
        return None
    return min(near, key=lambda i: abs(forward[i]))


def scan_clip(frames: List[np.ndarray], ref: Reference, threshold: int = 35, progress=None,
              shadow: bool = False):
    """Return (take-off frame index, tip point) for a clip, using frame 0 as empty frame."""
    if len(frames) < 3:
        return None
    det = TipDetector(frames[0].shape, ref)
    bg = frames[0]
    tips = []
    for i, fr in enumerate(frames):
        tips.append(det.tip(fr, bg, threshold, shadow) if i > 0 else None)
        if progress and i % 20 == 0:
            progress(i, len(frames))
    idx = pick_takeoff_frame([t[1] if t else None for t in tips])
    if idx is None:
        return None
    return idx, tips[idx][0]
