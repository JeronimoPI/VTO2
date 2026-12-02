"""Find the front tip of the take-off shoe automatically.

Offline method: compare the chosen frame with an 'empty' frame (nobody on the board,
by default the first frame of the clip's pre-roll). Changed pixels near the plank form
the athlete's foot; the changed pixel furthest toward the sand side is the shoe tip.
"""
from __future__ import annotations

from typing import Optional, Tuple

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
    fwd = forward_sign(ref) * (a * xs + b * ys + c) * cmpp
    t = -b * xs + a * ys  # position along the null line
    p1, p2 = ref.points[1], ref.points[2]
    t1, t2 = -b * p1[0] + a * p1[1], -b * p2[0] + a * p2[1]
    lo, hi = min(t1, t2), max(t1, t2)
    pad = (hi - lo) * margin
    roi = (fwd >= -back_cm) & (fwd <= ahead_cm) & (t >= lo - pad) & (t <= hi + pad)
    return fwd, roi


def roi_bbox(shape, ref: Reference, back_cm: float = 60.0, ahead_cm: float = 40.0):
    """(x0, y0, x1, y1) pixel box around the plank region, used to crop for AI analysis."""
    _fwd, roi = _fields(shape, ref, back_cm, ahead_cm)
    ys, xs = np.nonzero(roi)
    if len(xs) == 0:
        h, w = shape[:2]
        return 0, 0, w, h
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def find_shoe_tip(frame: np.ndarray, background: np.ndarray, ref: Reference,
                  threshold: int = 35, back_cm: float = 60.0, ahead_cm: float = 40.0,
                  min_area_cm2: float = 4.0) -> Optional[Point]:
    """Return the shoe tip (source px) or None if no foot is found near the plank."""
    import cv2

    if not ref.is_complete() or ref.scale_cm_per_px() is None:
        raise ValueError("Zet eerst de volledige referentie (4 punten).")
    if frame.shape != background.shape:
        raise ValueError("Het lege beeld heeft een andere grootte dan dit frame.")

    diff = cv2.absdiff(frame, background).max(axis=2)
    diff = cv2.GaussianBlur(diff, (5, 5), 0)
    mask = (diff > threshold).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))

    fwd, roi = _fields(frame.shape, ref, back_cm, ahead_cm)
    mask &= roi.astype(np.uint8)

    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if n <= 1:
        return None
    cmpp = ref.scale_cm_per_px()
    min_area_px = min_area_cm2 / (cmpp * cmpp)
    areas = stats[1:, cv2.CC_STAT_AREA]
    best = int(np.argmax(areas)) + 1
    if stats[best, cv2.CC_STAT_AREA] < min_area_px:
        return None
    ys, xs = np.nonzero(labels == best)
    i = int(np.argmax(fwd[ys, xs]))
    return float(xs[i]), float(ys[i])
