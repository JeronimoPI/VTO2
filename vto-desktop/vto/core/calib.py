"""Sequential five-point line calibration and the shared plumb-line lens model.

Both ground lines (zero line N1..N5 and reference line R1..R5) are physically straight. Their ten
points, clicked in the ORIGINAL camera image, give one radial distortion model (OpenCV model,
optical centre in the image middle, focal = longest side, same as the remap tables) that makes
both lines straight together. K1 first; K2 only when it clearly helps and stays well determined.
The curved guide through the points is a clicking aid only, never the correction model.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import numpy as np

ORDER = (1, 5, 3, 2, 4)               # placement order: outer, outer, centre, between, between
K1_RANGE = (-0.6, 0.6)
K2_RANGE = (-0.4, 0.4)
MAX_SHIFT = 0.12                      # corners may move at most 12 % of the diagonal
SIGMA_OK, SIGMA_WEAK = 0.01, 0.03     # standard error of K1 for 'hoog' / 'matig'
K2_GAIN = 0.75                        # K2 must cut the RMS by 25 % ...
K2_MIN_RMS = 0.3                      # ... and only when K1 alone leaves > 0.3 px


class LineCal:
    """Five points of one line; only 1 and 5 are placed by hand, 3 then 2/4 are generated."""

    def __init__(self, points: Optional[Dict[int, Tuple[float, float]]] = None):
        self.points: Dict[int, Tuple[float, float]] = {int(k): (float(v[0]), float(v[1]))
                                                       for k, v in (points or {}).items()}
        self.centre_done = len(self.points) == 5

    def next_index(self) -> Optional[int]:
        for i in ORDER:
            if i not in self.points:
                return i
        return None

    def place(self, i: int, p) -> None:
        self.points[i] = (float(p[0]), float(p[1]))
        if i in (1, 5) and 1 in self.points and 5 in self.points and 3 not in self.points:
            a, b = self.points[1], self.points[5]
            self.points[3] = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)        # start on the straight line

    def confirm_centre(self) -> None:
        """N3 is where it belongs: put N2 / N4 on the guide curve through 1-3-5."""
        if not all(i in self.points for i in (1, 3, 5)):
            return
        for i, t in ((2, 0.25), (4, 0.75)):
            if i not in self.points:
                self.points[i] = curve_point(self.points, t)
        self.centre_done = True

    def complete(self) -> bool:
        return len(self.points) == 5 and self.centre_done

    def ordered(self) -> List[Tuple[float, float]]:
        return [self.points[i] for i in (1, 2, 3, 4, 5) if i in self.points]

    def to_dict(self) -> dict:
        return {str(k): list(v) for k, v in sorted(self.points.items())}


def _chord(points):
    a, b = np.array(points[1], float), np.array(points[5], float)
    d = b - a
    L = float(np.hypot(*d)) or 1.0
    u = d / L
    return a, u, np.array([-u[1], u[0]]), L


def curve_point(points: dict, t: float):
    """Point at fraction t along the chord on the parabola through 1, 3 and 5 (guide only)."""
    a, u, n, L = _chord(points)
    q = np.array(points[3], float) - a
    s3, v3 = float(q @ u) / L, float(q @ n)
    s3 = min(max(s3, 0.05), 0.95)
    v = v3 * (t * (1 - t)) / (s3 * (1 - s3))                 # 0 at both ends, v3 at the centre point
    p = a + u * (t * L) + n * v
    return (float(p[0]), float(p[1]))


def guide_curve(points: dict, n: int = 64) -> List[Tuple[float, float]]:
    """Smooth guide through the available points (Catmull-Rom, along the chord); display only."""
    if not (1 in points and 5 in points):
        return []
    known = sorted(points.items(), key=lambda kv: float((np.array(kv[1]) - _chord(points)[0]) @ _chord(points)[1]))
    pts = [np.array(p, float) for _i, p in known]
    if len(pts) == 2:
        return [tuple(pts[0]), tuple(pts[1])]
    ext = [2 * pts[0] - pts[1]] + pts + [2 * pts[-1] - pts[-2]]
    out = []
    for k in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[k - 1], ext[k], ext[k + 1], ext[k + 2]
        steps = max(2, n // (len(pts) - 1))
        for j in range(steps):
            t = j / steps
            t2, t3 = t * t, t * t * t
            p = 0.5 * (2 * p1 + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3)
            out.append((float(p[0]), float(p[1])))
    out.append(tuple(map(float, pts[-1])))
    return out


# ---- plumb-line solver ------------------------------------------------------------------------
def undistort_points(pts: np.ndarray, w: int, h: int, k1: float, k2: float = 0.0) -> np.ndarray:
    """Camera pixel -> corrected pixel for the remap model (inverse of lens.source_coords)."""
    f = float(max(w, h))
    c = np.array([(w - 1) / 2.0, (h - 1) / 2.0])
    d = (np.asarray(pts, float) - c) / f
    x = d.copy()
    for _ in range(30):                               # fixed point: x = xd / (1 + k1 r^2 + k2 r^4)
        r2 = (x * x).sum(axis=-1, keepdims=True)
        x = d / (1 + k1 * r2 + k2 * r2 * r2)
    return x * f + c


def _line_residuals(pts: np.ndarray) -> np.ndarray:
    """Perpendicular distances to the total-least-squares line."""
    m = pts.mean(axis=0)
    _u, _s, vt = np.linalg.svd(pts - m)
    n = vt[1] if (vt[1][1], vt[1][0]) >= (0, 0) else -vt[1]      # one sign: derivatives stay meaningful
    return (pts - m) @ n


def residuals(lines: List[np.ndarray], w: int, h: int, k1: float, k2: float = 0.0) -> List[np.ndarray]:
    return [_line_residuals(undistort_points(p, w, h, k1, k2)) for p in lines]


def _rms(res: List[np.ndarray]) -> float:
    allr = np.concatenate(res)
    return float(np.sqrt((allr ** 2).mean()))


def _golden(fn, lo, hi, it=60):
    g = (math.sqrt(5) - 1) / 2
    a, b = lo, hi
    c, d = b - g * (b - a), a + g * (b - a)
    fc, fd = fn(c), fn(d)
    for _ in range(it):
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - g * (b - a)
            fc = fn(c)
        else:
            a, c, fc = c, d, fd
            d = a + g * (b - a)
            fd = fn(d)
    return (a + b) / 2


def _best_k1(lines, w, h, k2=0.0):
    cost = lambda k: _rms(residuals(lines, w, h, k, k2))   # noqa: E731
    grid = np.linspace(*K1_RANGE, 121)
    i = int(np.argmin([cost(k) for k in grid]))
    lo, hi = grid[max(0, i - 1)], grid[min(len(grid) - 1, i + 1)]
    return _golden(cost, lo, hi)


def _plausible(w, h, k1, k2) -> Tuple[bool, str]:
    f = float(max(w, h))
    rmax = math.hypot(w / 2.0, h / 2.0) / f
    r = np.linspace(0, rmax * 1.02, 200)
    rd = r * (1 + k1 * r ** 2 + k2 * r ** 4)
    if np.any(np.diff(rd) <= 0):
        return False, "de correctie zou het beeld omvouwen (niet fysiek)"
    shift = abs(rd[-1] - r[-1]) * f / math.hypot(w, h)
    if shift > MAX_SHIFT:
        return False, f"de hoeken zouden {shift * 100:.0f} % verschuiven (max {MAX_SHIFT * 100:.0f} %)"
    return True, ""


def _sigma(lines, w, h, k1, k2, rms_after) -> float:
    """Standard error of K1 from the Jacobian of the straightness residuals."""
    e = 1e-4
    r0 = np.concatenate(residuals(lines, w, h, k1 - e, k2))
    r1 = np.concatenate(residuals(lines, w, h, k1 + e, k2))
    j = (r1 - r0) / (2 * e)
    dof = max(1, len(j) - 2 * len(lines) - 1)
    jtj = float(j @ j)
    if jtj < 1e-9:
        return float("inf")
    s2 = max(rms_after, 0.05) ** 2 * len(j) / dof          # noise floor: clicks are never exact
    return math.sqrt(s2 / jtj)


def solve(zero: dict, ref: dict, w: int, h: int, prior: Optional[dict] = None) -> dict:
    """Shared model from both lines. Returns coefficients, quality and a status with reasons."""
    lines = [np.array([zero[i] for i in (1, 2, 3, 4, 5)], float), np.array([ref[i] for i in (1, 2, 3, 4, 5)], float)]
    before = residuals(lines, w, h, 0.0)
    k1 = _best_k1(lines, w, h)
    res1 = residuals(lines, w, h, k1)
    k2 = 0.0
    if _rms(res1) > K2_MIN_RMS:                           # try K2 only when K1 leaves a clear error
        best = (_rms(res1), k1, 0.0)
        for c2 in np.linspace(*K2_RANGE, 41):
            c1 = _best_k1(lines, w, h, c2)
            r = _rms(residuals(lines, w, h, c1, c2))
            if r < best[0]:
                best = (r, c1, c2)
        if best[0] < K2_GAIN * _rms(res1) and _plausible(w, h, best[1], best[2])[0]:
            k1, k2 = best[1], best[2]
    after = residuals(lines, w, h, k1, k2)
    rms_after = _rms(after)
    sigma = _sigma(lines, w, h, k1, k2, rms_after)
    ok, why = _plausible(w, h, k1, k2)
    reasons = [] if ok else [why]
    if not math.isfinite(sigma) or sigma > SIGMA_WEAK:
        reasons.append("de punten bepalen de lensvervorming onvoldoende (lijnen te kort of te dicht bij het midden)")
    if abs(k1 - K1_RANGE[0]) < 1e-3 or abs(k1 - K1_RANGE[1]) < 1e-3:
        reasons.append("K1 ligt op de grens van het toegelaten bereik")
    confidence = "hoog" if not reasons and sigma <= SIGMA_OK else ("matig" if not reasons else "laag")
    status = "ok" if not reasons else "onbetrouwbaar"
    used_prior = False
    if reasons and prior and prior.get("status") == "ok":
        k1, k2, used_prior = float(prior["k1"]), float(prior.get("k2", 0.0)), True
        after = residuals(lines, w, h, k1, k2)
        rms_after = _rms(after)
    allp = np.vstack([undistort_points(p, w, h, k1, k2) for p in lines])
    x0, y0 = allp.min(axis=0)
    x1, y1 = allp.max(axis=0)
    kind = "geen" if abs(k1) < 0.005 and abs(k2) < 0.005 else ("tonvormig (barrel)" if k1 < 0 else "kussenvormig (pincushion)")
    return {
        "k1": float(k1), "k2": float(k2), "kind": kind,
        "status": "bestaand profiel" if used_prior else status,
        "reasons": reasons, "confidence": confidence, "sigma_k1": float(sigma),
        "zero_before": _rms([before[0]]), "zero_after": _rms([after[0]]),
        "ref_before": _rms([before[1]]), "ref_after": _rms([after[1]]),
        "rms_before": _rms(before), "rms_after": rms_after,
        "max_after": float(np.abs(np.concatenate(after)).max()),
        "region": [float(x0), float(y0), float(x1 - x0), float(y1 - y0)],
        "region_pct": float((x1 - x0) * (y1 - y0) / (w * h) * 100.0),
        "size": [int(w), int(h)],
    }


def usable(cal: Optional[dict]) -> bool:
    return bool(cal) and cal.get("status") in ("ok", "bestaand profiel")
