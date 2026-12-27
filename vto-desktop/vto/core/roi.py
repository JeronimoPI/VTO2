"""Recording ROI (crop of the camera image) and image rotation - pure geometry, no Qt.

Coordinates are SOURCE pixels of the (mirrored and rotated) live frame. A ROI is
(x, y, w, h) with integer pixels, always fully inside the frame."""
from __future__ import annotations

import json
import math
import os
from typing import Dict, Optional, Tuple

Roi = Tuple[int, int, int, int]
MIN_SIZE = 32
EDGES = ("left", "right", "top", "bottom")


def full(w: int, h: int) -> Roi:
    return (0, 0, int(w), int(h))


def clamp(roi: Optional[Roi], w: int, h: int) -> Roi:
    """Inside a w x h frame, at least MIN_SIZE (or the frame) wide/high."""
    if not roi:
        return full(w, h)
    x, y, rw, rh = (int(round(v)) for v in roi)
    rw, rh = max(min(MIN_SIZE, w), min(rw, w)), max(min(MIN_SIZE, h), min(rh, h))
    return (min(max(0, x), w - rw), min(max(0, y), h - rh), rw, rh)


def is_full(roi: Optional[Roi], w: int, h: int) -> bool:
    return roi is None or tuple(roi) == full(w, h)


def move_edge(roi: Roi, edge: str, delta: int, w: int, h: int) -> Roi:
    """Move ONLY this edge by delta source pixels (+ = right/down); the opposite edge stays."""
    x, y, rw, rh = roi
    if edge == "left":
        nx = min(max(0, x + delta), x + rw - MIN_SIZE)
        return (nx, y, rw + x - nx, rh)
    if edge == "right":
        return (x, y, min(max(MIN_SIZE, rw + delta), w - x), rh)
    if edge == "top":
        ny = min(max(0, y + delta), y + rh - MIN_SIZE)
        return (x, ny, rw, rh + y - ny)
    if edge == "bottom":
        return (x, y, rw, min(max(MIN_SIZE, rh + delta), h - y))
    raise ValueError(edge)


def move(roi: Roi, dx: int, dy: int, w: int, h: int) -> Roi:
    x, y, rw, rh = roi
    return (min(max(0, x + dx), w - rw), min(max(0, y + dy), h - rh), rw, rh)


def rescale(roi: Roi, old_size: Tuple[int, int], new_size: Tuple[int, int]) -> Roi:
    """Source resolution changed: same part of the picture, then clamped."""
    (ow, oh), (nw, nh) = old_size, new_size
    sx, sy = nw / ow, nh / oh
    x, y, rw, rh = roi
    return clamp((round(x * sx), round(y * sy), round(rw * sx), round(rh * sy)), nw, nh)


def describe(roi: Roi) -> str:
    x, y, rw, rh = roi
    return f"x {x}  y {y}  \u00b7  {rw} \u00d7 {rh} px"


def outside(points: Dict[int, Tuple[float, float]], roi: Roi) -> list:
    """Reference points (1-4) that fall outside the recording frame."""
    x, y, rw, rh = roi
    return sorted(i for i, (px, py) in points.items() if not (x <= px <= x + rw - 1 and y <= py <= y + rh - 1))


def to_clip(points: Dict[int, Tuple[float, float]], roi: Optional[Roi]) -> Dict[int, Tuple[float, float]]:
    """Live (source) coordinates -> clip coordinates of a cropped clip."""
    if not roi:
        return dict(points)
    return {i: (px - roi[0], py - roi[1]) for i, (px, py) in points.items()}


def to_source(points: Dict[int, Tuple[float, float]], roi: Optional[Roi]) -> Dict[int, Tuple[float, float]]:
    if not roi:
        return dict(points)
    return {i: (px + roi[0], py + roi[1]) for i, (px, py) in points.items()}


def source_key(spec: dict) -> str:
    """One remembered ROI/rotation per camera source."""
    t = spec.get("type", "device")
    ident = {"device": spec.get("index"), "ndi": spec.get("name"), "rtsp": spec.get("url")}.get(t)
    return f"{t}:{ident}"


# ---- rotation ---------------------------------------------------------------------------
def rotation_matrix(deg: float, w: int, h: int):
    """2x3 affine (same as cv2.getRotationMatrix2D) about the frame centre; + = counter-clockwise."""
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
    return [[c, s, (1 - c) * cx - s * cy], [-s, c, s * cx + (1 - c) * cy]]


def rotate_point(p, deg: float, w: int, h: int) -> Tuple[float, float]:
    m = rotation_matrix(deg, w, h)
    return (m[0][0] * p[0] + m[0][1] * p[1] + m[0][2], m[1][0] * p[0] + m[1][1] * p[1] + m[1][2])


def rotate_points(points: Dict[int, Tuple[float, float]], deg: float, w: int, h: int) -> dict:
    return {i: rotate_point(p, deg, w, h) for i, p in points.items()}


def angle_for_vertical(p1, p2) -> float:
    """Extra rotation (deg, + = counter-clockwise) that makes the line p1-p2 vertical (90 deg)."""
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    if dx == 0 and dy == 0:
        return 0.0
    ang = math.degrees(math.atan2(-dy, dx))          # image y points down
    extra = 90.0 - ang
    while extra > 90:                                # smallest turn: up or down both vertical
        extra -= 180
    while extra <= -90:
        extra += 180
    return round(extra, 2)


def normal_angle(deg: float) -> float:
    deg = (deg + 180.0) % 360.0 - 180.0
    return round(deg, 1)


# ---- per-clip geometry ------------------------------------------------------------------
def meta_path(clip: str) -> str:
    return clip + ".vto.json"


def write_meta(clip: str, source_size, roi: Roi, rotation: float, fps: float, clip_size=None) -> None:
    data = {"source_size": list(source_size), "roi": list(roi), "rotation": rotation, "fps": fps,
            "clip_size": list(clip_size) if clip_size else None}
    with open(meta_path(clip), "w", encoding="utf-8") as fh:
        json.dump(data, fh)


def read_meta(clip: str) -> Optional[dict]:
    p = meta_path(clip)
    if not os.path.isfile(p):
        return None
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def update_meta(clip: str, **kw) -> None:
    """Change keys in the clip's metadata (None removes the key); creates the file if needed."""
    data = read_meta(clip) or {}
    for k, v in kw.items():
        if v is None:
            data.pop(k, None)
        else:
            data[k] = v
    with open(meta_path(clip), "w", encoding="utf-8") as fh:
        json.dump(data, fh)
