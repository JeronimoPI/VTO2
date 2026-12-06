"""Semi-transparent half-plane overlay in front of OR behind the null line.

Only one overlay is ever visible at a time: 'front', 'behind' or None. The functions
work on numpy BGR uint8 frames and use numpy only (no OpenCV) so they are testable.
"""
from __future__ import annotations

from typing import Optional, Sequence

import numpy as np

from .geometry import Line

SIDE_FRONT = "front"
SIDE_BEHIND = "behind"


def half_plane_mask(shape: Sequence[int], line: Line, positive: bool) -> np.ndarray:
    """Boolean mask (H, W) selecting the pixels on one side of the line.

    positive=True selects pixels where a*x + b*y + c >= 0.
    """
    h, w = int(shape[0]), int(shape[1])
    a, b, c = line
    ys, xs = np.mgrid[0:h, 0:w]
    d = a * xs + b * ys + c
    return d >= 0 if positive else d < 0


def coverage(shape: Sequence[int], line: Line, positive: bool) -> np.ndarray:
    """Float mask (H, W) 0..1: like half_plane_mask but with a 1-pixel soft (anti-aliased) edge,
    from each pixel's distance to the line (the line is in normal form: distance in pixels)."""
    h, w = int(shape[0]), int(shape[1])
    a, b, c = (np.float32(v) for v in line)
    d = a * np.arange(w, dtype=np.float32)[None, :] + b * np.arange(h, dtype=np.float32)[:, None] + c
    return np.clip(d + 0.5 if positive else 0.5 - d, 0.0, 1.0)


def apply_overlay(
    frame: np.ndarray,
    line: Optional[Line],
    side: Optional[str],
    color_bgr: Sequence[int],
    alpha: float,
    front_positive: bool = True,
    antialias: bool = False,
) -> np.ndarray:
    """Return a copy of frame with the chosen half-plane tinted.

    side: 'front', 'behind' or None (None/invalid line -> unchanged copy).
    color_bgr: 3-tuple 0..255. alpha: 0..1 opacity of the tint.
    """
    out = frame.copy()
    if line is None or side not in (SIDE_FRONT, SIDE_BEHIND):
        return out
    alpha = float(max(0.0, min(1.0, alpha)))
    if alpha == 0.0:
        return out
    positive = front_positive if side == SIDE_FRONT else (not front_positive)
    if antialias:
        weight = (coverage(frame.shape, line, positive) * np.float32(alpha))[:, :, None]
        color = np.array(color_bgr[:3], dtype=np.float32)
        return (out.astype(np.float32) * (1.0 - weight) + color * weight + 0.5).astype(out.dtype)
    mask = half_plane_mask(frame.shape, line, positive)
    color = np.array(color_bgr[:3], dtype=np.float32)
    region = out[mask].astype(np.float32)
    blended = region * (1.0 - alpha) + color * alpha
    out[mask] = blended.astype(out.dtype)
    return out
