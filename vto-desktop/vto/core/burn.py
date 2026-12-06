"""Burn the null line, the 20 cm line and reference points 1–4 into recorded frames.

Same look as the live overlay (Instellingen > Weergave): null line across the image, 20 cm
line between points 3 and 4, numbered points with a white ring. Smooth, sub-pixel lines.
"""
from __future__ import annotations

import math
from typing import Callable, Dict, Optional, Tuple

import numpy as np

from . import geometry, lines

Point = Tuple[float, float]
RED = (45, 45, 255)       # BGR of #ff2d2d
ORANGE = (53, 107, 255)   # BGR of #ff6b35
WHITE = (255, 255, 255)


NULL_STYLE = lines.LINE_DEFAULTS["null"]   # Instellingen > Weergave > Nullijn


def null_style(style: Optional[dict]) -> dict:
    return lines.line_style("null", style)


def _hex_bgr(c: str) -> tuple:
    c = c.lstrip("#")
    return (int(c[4:6], 16), int(c[2:4], 16), int(c[0:2], 16))


def stroke(img: np.ndarray, p1: Point, p2: Point, style: dict, opts: Optional[dict] = None) -> None:
    """Blend one styled line into img (in place): smooth (anti-aliased) and with sub-pixel
    positions unless switched off; widths below 1 px are drawn 1 px with less coverage."""
    import cv2

    o = lines.render_opts(opts)
    if not style["visible"] or style["opacity"] <= 0:
        return
    h, w = img.shape[:2]
    shift = 4 if o["subpixel"] else 0
    k = 1 << shift

    def pt(p):
        return (int(round(p[0] * k)), int(round(p[1] * k)))

    mask = np.zeros((h, w), np.uint8)
    thick = max(1, int(round(style["width"])))
    for a, b in lines.pieces(p1, p2, style["style"], style["width"]):
        cv2.line(mask, pt(a), pt(b), 255, thick, cv2.LINE_AA if o["antialias"] else cv2.LINE_8, shift)
    sel = mask > 0
    alpha = (mask[sel].astype(np.float32) / 255.0 * min(1.0, style["width"]) * style["opacity"])[:, None]
    img[sel] = (img[sel] * (1 - alpha) + np.array(_hex_bgr(style["color"]), np.float32) * alpha).astype(np.uint8)


def draw_null_line(img: np.ndarray, p1: Point, p2: Point, style: Optional[dict] = None,
                   opts: Optional[dict] = None) -> None:
    """Across the whole image, in its own style (in place)."""
    h, w = img.shape[:2]
    seg = geometry.clip_segment_to_rect(geometry.line_through(p1, p2), w, h)
    if seg:
        stroke(img, seg[0], seg[1], null_style(style), opts)


def burn_reference(frame: np.ndarray, points: Dict[int, Point], style: Optional[dict] = None,
                   ref_style: Optional[dict] = None, opts: Optional[dict] = None) -> np.ndarray:
    """Copy of `frame` with the reference drawn in (frame itself is not changed)."""
    import cv2  # lazy

    if not points:
        return frame
    img = np.ascontiguousarray(frame[:, :, :3]).copy() if frame.ndim == 3 else cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
    h, w = img.shape[:2]
    k = max(1.0, h / 540.0)
    if 1 in points and 2 in points and points[1] != points[2]:
        draw_null_line(img, points[1], points[2], style, opts)
    if 3 in points and 4 in points:
        stroke(img, points[3], points[4], lines.line_style("reference", ref_style), opts)
    r = int(6 * k)
    for idx in (1, 2, 3, 4):
        if idx not in points:
            continue
        c = (int(points[idx][0]), int(points[idx][1]))
        cv2.circle(img, c, r, RED if idx in (1, 2) else ORANGE, -1, cv2.LINE_AA)
        cv2.circle(img, c, r, WHITE, max(1, int(2 * k)), cv2.LINE_AA)
        cv2.putText(img, str(idx), (c[0] + r + 3, c[1] - r - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.5 * k, WHITE,
                    max(1, int(1.5 * k)), cv2.LINE_AA)
    return img


def make_burner(points: Dict[int, Point], style: Optional[dict] = None, ref_style: Optional[dict] = None,
                opts: Optional[dict] = None) -> Optional[Callable[[np.ndarray], np.ndarray]]:
    pts = {int(i): (float(p[0]), float(p[1])) for i, p in (points or {}).items()}
    st, rs, o = null_style(style), lines.line_style("reference", ref_style), lines.render_opts(opts)
    return (lambda f: burn_reference(f, pts, st, rs, o)) if pts else None
