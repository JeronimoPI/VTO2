"""Look of the lines over the picture (Instellingen > Weergave), shared by the view and the burn-in.

Only the drawing changes: calibration, measuring coordinates and results never depend on this.
"""
from __future__ import annotations

import math
from typing import Optional

KINDS = ("null", "reference", "measure")
STYLES = ("solid", "dash", "dot")
STYLE_NAMES = {"solid": "Vol", "dash": "Gestreept", "dot": "Gestippeld"}
CONFIG_KEYS = {"null": "null_line", "reference": "reference_line", "measure": "measure_line"}
TITLES = {"null": "NULLIJN", "reference": "REFERENTIELIJN", "measure": "MEETLIJN"}
LINE_DEFAULTS = {
    "null": {"visible": True, "color": "#ff2d2d", "width": 1.0, "style": "solid", "opacity": 1.0},
    "reference": {"visible": True, "color": "#ff6b35", "width": 1.0, "style": "solid", "opacity": 1.0},
    "measure": {"visible": True, "color": "#00e0a4", "width": 1.0, "style": "solid", "opacity": 1.0},
}
RENDER_DEFAULTS = {"antialias": True, "subpixel": True, "scale_with_zoom": False, "hw_accel": True}
MIN_WIDTH, MAX_WIDTH = 0.5, 5.0
FOUL_COLOR = "#ff2d2d"


def line_style(kind: str, style: Optional[dict] = None) -> dict:
    s = {**LINE_DEFAULTS[kind], **{k: v for k, v in (style or {}).items() if k in LINE_DEFAULTS[kind]}}
    s["visible"] = bool(s["visible"])
    s["opacity"] = min(1.0, max(0.0, float(s["opacity"])))
    s["width"] = min(MAX_WIDTH, max(MIN_WIDTH, float(s["width"])))
    if s["style"] not in STYLES:
        s["style"] = "solid"
    return s


def render_opts(opts: Optional[dict] = None) -> dict:
    return {k: bool((opts or {}).get(k, v)) for k, v in RENDER_DEFAULTS.items()}


def dash_lengths(style: str, width: float) -> Optional[tuple]:
    """(on, off) in pixels, the same multiples of the width as Qt's DashLine / DotLine."""
    w = max(1.0, width)
    return {"dash": (4 * w, 2 * w), "dot": (1 * w, 2 * w)}.get(style)


def pieces(p1, p2, style: str, width: float) -> list:
    """The drawn parts of a line from p1 to p2 (one piece when solid)."""
    pat = dash_lengths(style, width)
    length = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    if pat is None or length < 1e-9:
        return [(p1, p2)]
    on, off = pat
    out, t = [], 0.0
    while t < length:
        a, b = t / length, min(length, t + on) / length
        out.append(((p1[0] + (p2[0] - p1[0]) * a, p1[1] + (p2[1] - p1[1]) * a),
                    (p1[0] + (p2[0] - p1[0]) * b, p1[1] + (p2[1] - p1[1]) * b)))
        t += on + off
    return out
