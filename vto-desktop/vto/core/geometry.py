"""2D geometry helpers used for the null line, scale and distance readout.

All coordinates are in *source image pixels* (floats), origin top-left, x right, y down.
A line is stored as a normalised tuple (a, b, c) representing a*x + b*y + c = 0 with
a**2 + b**2 == 1, so signed_distance returns a true pixel distance.
"""
from __future__ import annotations

import math
from typing import Tuple

Point = Tuple[float, float]
Line = Tuple[float, float, float]


def line_through(p1: Point, p2: Point) -> Line:
    """Return the normalised line (a, b, c) passing through p1 and p2."""
    x1, y1 = p1
    x2, y2 = p2
    a = y2 - y1
    b = x1 - x2
    c = -(a * x1 + b * y1)
    norm = math.hypot(a, b)
    if norm == 0:
        raise ValueError("The two reference points coincide; cannot build a line.")
    return (a / norm, b / norm, c / norm)


def signed_distance(line: Line, p: Point) -> float:
    """Signed perpendicular distance (in pixels) from point p to the line.

    The sign indicates which side of the line the point is on and is used to decide
    the 'front' vs 'behind' half-plane for the overlay.
    """
    a, b, c = line
    return a * p[0] + b * p[1] + c


def point_distance(p1: Point, p2: Point) -> float:
    """Euclidean distance between two points, in pixels."""
    return math.hypot(p2[0] - p1[0], p2[1] - p1[1])


def cm_per_pixel(p3: Point, p4: Point, ref_cm: float = 20.0) -> float:
    """Image scale: centimetres represented by a single pixel.

    p3 and p4 are the two ends of the known real-world reference distance (ref_cm).
    """
    pixels = point_distance(p3, p4)
    if pixels == 0:
        raise ValueError("The two scale points coincide; cannot compute scale.")
    return ref_cm / pixels


def perpendicular_gap(line: Line, p3: Point, p4: Point) -> float:
    """Average perpendicular pixel distance of p3 and p4 to the (null) line.

    Used for calibration: points 3 & 4 are the ends of the take-off board, which lies
    a known real-world distance (ref_cm, default 20 cm) in front of the null line, so
    this gap in pixels represents that known distance.
    """
    return (abs(signed_distance(line, p3)) + abs(signed_distance(line, p4))) / 2.0


def cm_per_pixel_from_gap(line: Line, p3: Point, p4: Point, ref_cm: float = 20.0) -> float:
    """Scale (cm per pixel) from the perpendicular gap between the null line and the
    board line through p3/p4, which represents ref_cm centimetres."""
    gap = perpendicular_gap(line, p3, p4)
    if gap == 0:
        raise ValueError("The board line coincides with the null line; cannot calibrate.")
    return ref_cm / gap


def distance_cm_to_line(line: Line, p: Point, cm_per_px: float) -> float:
    """Absolute real-world distance (cm) from point p to the null line."""
    return abs(signed_distance(line, p)) * cm_per_px


def clip_segment_to_rect(line: Line, width: float, height: float):
    """Return two points where the infinite line crosses the rectangle [0,w]x[0,h].

    Used to draw the null line fully across the image. Returns None if the line does
    not intersect the rectangle.
    """
    a, b, c = line
    pts = []
    # Intersections with the vertical edges x = 0 and x = width.
    if b != 0:
        for x in (0.0, width):
            y = -(a * x + c) / b
            if -1e-6 <= y <= height + 1e-6:
                pts.append((x, y))
    # Intersections with the horizontal edges y = 0 and y = height.
    if a != 0:
        for y in (0.0, height):
            x = -(b * y + c) / a
            if -1e-6 <= x <= width + 1e-6:
                pts.append((x, y))
    # De-duplicate near-identical corner hits.
    unique = []
    for p in pts:
        if not any(abs(p[0] - q[0]) < 1e-6 and abs(p[1] - q[1]) < 1e-6 for q in unique):
            unique.append(p)
    if len(unique) < 2:
        return None
    return unique[0], unique[1]


def is_beyond_line(line: Line, p: Point, board_point: Point) -> bool:
    """True when p lies on the opposite side of the null line from the board (the sand side)."""
    d = signed_distance(line, p)
    b = signed_distance(line, board_point)
    return b != 0 and d * b < 0


# ---- perspective (camera looks at the board at an angle) ---------------------------
def _normalizer(pts):
    """Hartley normalisation: centroid to 0, mean distance sqrt(2)."""
    import numpy as np

    p = np.asarray(pts, float)
    c = p.mean(axis=0)
    d = np.sqrt(((p - c) ** 2).sum(axis=1)).mean()
    s = math.sqrt(2.0) / d if d > 0 else 1.0
    return np.array([[s, 0.0, -s * c[0]], [0.0, s, -s * c[1]], [0.0, 0.0, 1.0]])


def homography(src, dst):
    """3x3 projective map taking the 4 image points src to the 4 plane points dst.

    Solved on normalised coordinates: the raw pixel system is badly conditioned (~1e6), which made
    the result differ in the last digits between CPUs / math libraries."""
    import numpy as np

    Ts, Td = _normalizer(src), _normalizer(dst)
    rows, rhs = [], []
    for (x0, y0), (u0, v0) in zip(src, dst):
        x, y, _ = Ts @ (x0, y0, 1.0)
        u, v, _ = Td @ (u0, v0, 1.0)
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        rhs.append(u)
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        rhs.append(v)
    hn = np.append(np.linalg.solve(np.array(rows, float), np.array(rhs, float)), 1.0).reshape(3, 3)
    H = np.linalg.inv(Td) @ hn @ Ts
    return H / H[2, 2] if abs(H[2, 2]) > 1e-12 else H / np.linalg.norm(H)


def apply_homography(H, x, y):
    """Plane coordinates (u, v) of image point(s) x, y (scalars or numpy arrays)."""
    w = H[2, 0] * x + H[2, 1] * y + H[2, 2]
    return (H[0, 0] * x + H[0, 1] * y + H[0, 2]) / w, (H[1, 0] * x + H[1, 1] * y + H[1, 2]) / w


def segments_cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0
