"""Central coordinate engine: camera original <-> corrected (lens + rotation) <-> ROI crop.

One model for everything image-anchored: the remap tables (lens.build_maps) take every corrected
pixel from camera_coords(); orig_to_corr() is its exact inverse. Display coordinates (zoom / pan)
stay in the view; measurement coordinates come from Reference.plane_map() on corrected pixels.
"""
from __future__ import annotations

import math
from typing import Iterable, List, Optional, Tuple

import numpy as np

from . import calib, lens
from .roi import rotation_matrix


class CoordEngine:
    """Immutable for one calibration version; build a new one when anything changes."""

    def __init__(self, w: int, h: int, k1: float = 0.0, k2: float = 0.0, rotation: float = 0.0,
                 version: int = 0):
        self.w, self.h = int(w), int(h)
        self.k1, self.k2, self.rotation, self.version = float(k1), float(k2), float(rotation), int(version)
        m = np.array(rotation_matrix(self.rotation, self.w, self.h), float) if self.rotation else None
        self._rot = m
        self._rot_inv = None
        if m is not None:
            import cv2

            self._rot_inv = cv2.invertAffineTransform(m.astype(np.float64))
        self._inv_maps = None

    @classmethod
    def from_calibration(cls, cal: Optional[dict], w: int, h: int, rotation: float = 0.0):
        if calib.usable(cal):
            return cls(w, h, cal["k1"], cal.get("k2", 0.0), rotation, int(cal.get("version", 0)))
        return cls(w, h, 0.0, 0.0, rotation, 0)

    def lens_values(self) -> Optional[dict]:
        return None if self.identity_lens() else {"k1": self.k1, "k2": self.k2, "k3": 0.0, "p1": 0.0, "p2": 0.0}

    def identity_lens(self) -> bool:
        return abs(self.k1) < 1e-12 and abs(self.k2) < 1e-12

    def identity(self) -> bool:
        return self.identity_lens() and not self.rotation

    # ---- points -------------------------------------------------------------------------------
    def corr_to_orig(self, pts) -> np.ndarray:
        p = np.asarray(pts, float).reshape(-1, 2)
        if self._rot_inv is not None:
            p = p @ self._rot_inv[:, :2].T + self._rot_inv[:, 2]
        if not self.identity_lens():
            x, y = lens.source_coords(p[:, 0], p[:, 1], self.w, self.h,
                                      {"k1": self.k1, "k2": self.k2, "k3": 0.0, "p1": 0.0, "p2": 0.0})
            p = np.stack([x, y], axis=1)
        return p

    def orig_to_corr(self, pts) -> np.ndarray:
        p = np.asarray(pts, float).reshape(-1, 2)
        if not self.identity_lens():
            p = calib.undistort_points(p, self.w, self.h, self.k1, self.k2)
        if self._rot is not None:
            p = p @ self._rot[:, :2].T + self._rot[:, 2]
        return p

    def point_o2c(self, p) -> Tuple[float, float]:
        q = self.orig_to_corr([p])[0]
        return (float(q[0]), float(q[1]))

    def point_c2o(self, p) -> Tuple[float, float]:
        q = self.corr_to_orig([p])[0]
        return (float(q[0]), float(q[1]))

    @staticmethod
    def densify(poly: Iterable, step: float = 4.0) -> np.ndarray:
        """More points along a polyline, so its mapped image is the real curve, not a chord."""
        pts = [np.asarray(p, float) for p in poly]
        out = [pts[0]]
        for a, b in zip(pts, pts[1:]):
            n = max(1, int(math.ceil(np.hypot(*(b - a)) / step)))
            out += [a + (b - a) * (i / n) for i in range(1, n + 1)]
        return np.array(out)

    def polyline_c2o(self, poly, step: float = 4.0) -> np.ndarray:
        return self.corr_to_orig(self.densify(poly, step))

    def polyline_o2c(self, poly, step: float = 4.0) -> np.ndarray:
        return self.orig_to_corr(self.densify(poly, step))

    # ---- ROI (corrected pixels) ---------------------------------------------------------------
    @staticmethod
    def to_roi(pts, roi) -> np.ndarray:
        return np.asarray(pts, float).reshape(-1, 2) - (roi[0], roi[1]) if roi else np.asarray(pts, float)

    @staticmethod
    def from_roi(pts, roi) -> np.ndarray:
        return np.asarray(pts, float).reshape(-1, 2) + (roi[0], roi[1]) if roi else np.asarray(pts, float)

    def remap_roi(self, roi, new: "CoordEngine"):
        """Same physical area after a calibration change: border -> original -> new corrected, bbox."""
        if roi is None:
            return None
        x, y, w, h = roi
        border = self.densify([(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)], 8.0)
        q = new.orig_to_corr(self.corr_to_orig(border))
        x0, y0 = np.floor(q.min(axis=0))
        x1, y1 = np.ceil(q.max(axis=0))
        x0, y0 = max(0, int(x0)), max(0, int(y0))
        return (x0, y0, int(min(new.w, x1)) - x0, int(min(new.h, y1)) - y0)

    # ---- images ---------------------------------------------------------------------------------
    def maps(self):
        """Corrected <- original remap tables (fixed point), same as the live pipeline."""
        return lens.build_maps(self.w, self.h, self.lens_values(), self.rotation)

    def inverse_maps(self):
        """Original <- corrected (float): where every camera pixel lies in the corrected image.
        Used to draw corrected-image overlays onto the original image. Built once per version."""
        if self._inv_maps is None:
            xs, ys = np.meshgrid(np.arange(self.w, dtype=np.float64), np.arange(self.h, dtype=np.float64))
            q = self.orig_to_corr(np.stack([xs.ravel(), ys.ravel()], axis=1))
            self._inv_maps = (q[:, 0].reshape(self.h, self.w).astype(np.float32),
                              q[:, 1].reshape(self.h, self.w).astype(np.float32))
        return self._inv_maps

    def correct(self, frame: np.ndarray) -> np.ndarray:
        import cv2

        if self.identity():
            return frame
        m1, m2 = self.maps()
        return cv2.remap(frame, m1, m2, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)

    def to_original_layer(self, layer: np.ndarray, roi=None) -> np.ndarray:
        """Warp an image drawn on corrected pixels (ROI clip: offset roi) onto the original image."""
        import cv2

        mx, my = self.inverse_maps()
        if roi:
            mx, my = mx - roi[0], my - roi[1]
        return cv2.remap(layer, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)

    def describe(self) -> dict:
        return {"version": self.version, "k1": self.k1, "k2": self.k2, "rotation": self.rotation,
                "size": [self.w, self.h]}

    @classmethod
    def from_description(cls, d: Optional[dict]) -> Optional["CoordEngine"]:
        if not d or not d.get("size"):
            return None
        return cls(d["size"][0], d["size"][1], d.get("k1", 0.0), d.get("k2", 0.0), d.get("rotation", 0.0),
                   int(d.get("version", 0)))


def reference_points(cal: dict, engine: CoordEngine) -> dict:
    """4-point measuring reference in corrected pixels from the ten confirmed original points:
    1 = N1, 2 = N5, 3 = the R end on N1's side, 4 = the other R end."""
    z = {int(k): v for k, v in cal["zero"].items()}
    r = {int(k): v for k, v in cal["ref"].items()}
    n1, n5 = engine.point_o2c(z[1]), engine.point_o2c(z[5])
    r1, r5 = engine.point_o2c(r[1]), engine.point_o2c(r[5])
    if math.dist(r1, n1) > math.dist(r5, n1):
        r1, r5 = r5, r1
    return {1: n1, 2: n5, 3: r1, 4: r5}


def corrected_line(points: dict, engine: CoordEngine) -> List[Tuple[float, float]]:
    """A calibration line (original points) in corrected pixels, all five points."""
    return [engine.point_o2c(points[i]) for i in sorted(points)]
