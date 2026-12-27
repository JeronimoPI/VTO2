"""Manual lens correction (barrel / pincushion): radial K1, K2, K3 and tangential P1, P2.

Ultra low latency: one look-up table per (size, values, rotation) is built once; every frame then
costs a single cv2.remap with fixed-point maps. Rotation is folded into the same table, so a
corrected + rotated frame is still one pass. Same model as OpenCV (Brown-Conrady), with the focal
length = the longest image side and the optical centre in the middle of the image.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

KEYS = ("k1", "k2", "k3", "p1", "p2")
RANGES = {"k1": (-1.0, 1.0, 3), "k2": (-1.0, 1.0, 3), "k3": (-1.0, 1.0, 3),
          "p1": (-0.05, 0.05, 4), "p2": (-0.05, 0.05, 4)}     # min, max, decimals
NAMES = {"k1": "Radiaal K1", "k2": "Radiaal K2", "k3": "Radiaal K3",
         "p1": "Tangentieel P1", "p2": "Tangentieel P2"}


def coeffs(values: Optional[dict] = None) -> dict:
    """Always valid values (unknown / broken ones -> 0, clamped to the slider range)."""
    out = {}
    for k in KEYS:
        lo, hi, _d = RANGES[k]
        try:
            v = float((values or {}).get(k, 0.0))
        except (TypeError, ValueError):
            v = 0.0
        out[k] = min(hi, max(lo, v)) if np.isfinite(v) else 0.0
    return out


def is_identity(c: Optional[dict]) -> bool:
    return c is None or all(abs(c.get(k, 0.0)) < 1e-12 for k in KEYS)


def source_coords(xs: np.ndarray, ys: np.ndarray, w: int, h: int, c: dict):
    """Where an output (corrected) pixel takes its colour from in the camera image."""
    f = float(max(w, h))
    cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
    x = (xs - cx) / f
    y = (ys - cy) / f
    r2 = x * x + y * y
    radial = 1 + c["k1"] * r2 + c["k2"] * r2 * r2 + c["k3"] * r2 * r2 * r2
    xd = x * radial + 2 * c["p1"] * x * y + c["p2"] * (r2 + 2 * x * x)
    yd = y * radial + c["p1"] * (r2 + 2 * y * y) + 2 * c["p2"] * x * y
    return xd * f + cx, yd * f + cy


def build_maps(w: int, h: int, c: Optional[dict], rotation_deg: float = 0.0):
    """Fixed-point maps for cv2.remap: lens correction, then rotation, in one table."""
    import cv2

    xs, ys = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    if rotation_deg:
        from .roi import rotation_matrix

        inv = cv2.invertAffineTransform(np.array(rotation_matrix(rotation_deg, w, h), np.float32))
        xs, ys = (inv[0, 0] * xs + inv[0, 1] * ys + inv[0, 2], inv[1, 0] * xs + inv[1, 1] * ys + inv[1, 2])
    if not is_identity(c):
        xs, ys = source_coords(xs, ys, w, h, coeffs(c))
    return cv2.convertMaps(xs.astype(np.float32), ys.astype(np.float32), cv2.CV_16SC2)


class Corrector:
    """Keeps the table for the current values; apply() is one remap."""

    def __init__(self):
        self._key = None
        self._maps = None

    def apply(self, frame: np.ndarray, c: Optional[dict], rotation_deg: float = 0.0) -> np.ndarray:
        import cv2

        h, w = frame.shape[:2]
        key = (w, h, None if is_identity(c) else tuple(coeffs(c)[k] for k in KEYS), float(rotation_deg))
        if key != self._key:
            self._maps = build_maps(w, h, c, rotation_deg)
            self._key = key
        return cv2.remap(frame, self._maps[0], self._maps[1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
