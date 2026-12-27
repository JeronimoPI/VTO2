"""The re-callable 4-point reference model.

Points 1 & 2 define the null line (take-off line, drawn red).
Points 3 & 4 define a known real-world distance (default 20 cm) giving the image scale.
The model is a plain data object with no Qt/OpenCV dependency so it can be serialised to
the local config file and unit-tested.
"""
from __future__ import annotations

import math
from typing import Dict, Optional

from .geometry import (
    Line,
    Point,
    apply_homography,
    cm_per_pixel_from_gap,
    homography,
    line_through,
    perpendicular_gap,
    point_distance,
    segments_cross,
    signed_distance,
)

DEFAULT_REF_CM = 20.0
AXIS_EPS = 1e-9          # |normal component| below this is rounding noise (1e-9 rad tilt)


class Reference:
    """Holds up to four named reference points and derives the line and scale.

    Points 1 & 2 are the outer ends of the null line (take-off line / plank, ~1.20 m).
    Points 3 & 4 are the outer ends of the take-off board, which sits DEFAULT_REF_CM
    (20 cm) in front of the null line. The perpendicular gap between the null line and
    the board line therefore represents 20 cm and gives the image scale.

    Perspective: the camera looks at the board at an angle, so one cm-per-pixel value is wrong
    (far points too small, near points too large). The 4 points define a projective map of the
    ground plane: 1-2 on y = 0, 3-4 on y = ref_cm (3 opposite 1, 4 opposite 2). A point's
    distance is its plane y: the perpendicular to the null line through that point, in cm,
    positive on the board side, negative on the other side.
    """

    def __init__(self, ref_cm: float = DEFAULT_REF_CM, front_positive: bool = True):
        self.points: Dict[int, Point] = {}
        self.ref_cm: float = ref_cm
        # Which side of the null line counts as 'front' (toward the runway/approach).
        # Flipped by the user if the overlay ends up on the wrong side.
        self.front_positive: bool = front_positive

    # ---- editing -------------------------------------------------------------
    def set_point(self, index: int, xy: Point) -> None:
        if index not in (1, 2, 3, 4):
            raise ValueError("Reference point index must be 1..4")
        self.points[index] = (float(xy[0]), float(xy[1]))

    def next_unset_index(self) -> Optional[int]:
        """Index of the next point to capture during a 'set reference' pass, or None."""
        for i in (1, 2, 3, 4):
            if i not in self.points:
                return i
        return None

    def clear(self) -> None:
        self.points.clear()

    def flip_front(self) -> None:
        self.front_positive = not self.front_positive

    # ---- derived -------------------------------------------------------------
    def has_null_line(self) -> bool:
        return 1 in self.points and 2 in self.points

    def has_scale(self) -> bool:
        return 3 in self.points and 4 in self.points

    def is_complete(self) -> bool:
        return len(self.points) == 4

    def null_line(self) -> Optional[Line]:
        if not self.has_null_line():
            return None
        try:
            return line_through(self.points[1], self.points[2])
        except ValueError:                       # 1 and 2 on the same pixel
            return None

    def plane_map(self):
        """Image -> ground-plane homography (cm), or None when the 4 points are degenerate."""
        if not self.is_complete():
            return None
        key = (tuple(sorted(self.points.items())), self.ref_cm)
        if getattr(self, "_plane_key", None) != key:
            self._plane_key, self._plane = key, None
            p1, p2, p3, p4 = (self.points[i] for i in (1, 2, 3, 4))
            if segments_cross(p1, p3, p2, p4):           # 3 was placed opposite 2: swap pairing
                p3, p4 = p4, p3
            if not self._valid_quad(p1, p2, p3, p4):
                return None
            try:
                gap = perpendicular_gap(self.null_line(), p3, p4)
                length = point_distance(p1, p2) * self.ref_cm / gap   # any length works; keeps it well scaled
                self._plane = homography([p1, p2, p3, p4],
                                         [(0, 0), (length, 0), (0, self.ref_cm), (length, self.ref_cm)])
            except (ValueError, ZeroDivisionError, ArithmeticError):
                self._plane = None
            except Exception:  # numpy.linalg.LinAlgError (singular)
                self._plane = None
            if self._plane is not None:              # side of the horizon the reference is on
                self._w_sign = 1.0 if (self._plane[2] @ [p1[0], p1[1], 1.0]) > 0 else -1.0
        return self._plane

    def _valid_quad(self, p1, p2, p3, p4) -> bool:
        """3 and 4 on the same side of the null line, at a real distance, convex 1-2-4-3."""
        line = self.null_line()
        if line is None:
            return False
        d3, d4 = signed_distance(line, p3), signed_distance(line, p4)
        if d3 * d4 <= 0 or min(abs(d3), abs(d4)) < 2.0 or point_distance(p3, p4) < 2.0:
            return False
        quad = (p1, p2, p4, p3)
        cross = [(quad[(i + 1) % 4][0] - quad[i][0]) * (quad[(i + 2) % 4][1] - quad[i][1])
                 - (quad[(i + 1) % 4][1] - quad[i][1]) * (quad[(i + 2) % 4][0] - quad[i][0]) for i in range(4)]
        return all(c > 0 for c in cross) or all(c < 0 for c in cross)

    def problem(self) -> Optional[str]:
        """Dutch explanation when the 4 points cannot give a measurement, else None."""
        if not self.is_complete():
            return "Zet eerst de volledige referentie (4 punten)."
        if self.null_line() is None:
            return "Punt 1 en 2 liggen op dezelfde plek: zet de nullijn opnieuw."
        if self.plane_map() is None:
            return ("Referentie ongeldig: zet punt 3 en 4 aan dezelfde kant van de nullijn, op de "
                    "referentielijn, recht tegenover punt 1 en 2.")
        return None

    def signed_cm(self, p: Point) -> Optional[float]:
        """Distance (cm) from the null line along its real-world perpendicular through p:
        + on the board/reference side, - on the other side. None without a full reference."""
        if self.null_line() is None or not self.has_scale():
            return None
        H = self.plane_map()
        if H is None:
            return None                          # invalid reference: see problem()
        if (H[2] @ [float(p[0]), float(p[1]), 1.0]) * self._w_sign <= 0:
            return None                          # beyond the horizon: not on the ground plane
        _u, v = apply_homography(H, float(p[0]), float(p[1]))
        return float(v)

    def iso_line(self, cm: float):
        """Image line of all ground points at `cm` from the null line (straight, follows the
        perspective of the 4 points), or None without a valid reference."""
        H = self.plane_map()
        if H is None:
            return None
        import numpy as np

        a, b, c = np.asarray(H, dtype=float).T @ np.array([0.0, 1.0, -float(cm)])
        n = math.hypot(a, b)
        if n == 0:
            return None
        a, b, c = a / n, b / n, c / n
        if abs(a) < AXIS_EPS:                    # float noise of an axis-aligned line: exactly axis-aligned
            a, b, c = 0.0, math.copysign(1.0, b), c / abs(b)
        elif abs(b) < AXIS_EPS:
            a, b, c = math.copysign(1.0, a), 0.0, c / abs(a)
        return (float(a), float(b), float(c))

    def scale_cm_per_px(self) -> Optional[float]:
        line = self.null_line()
        if line is None or not self.has_scale():
            return None
        try:
            return cm_per_pixel_from_gap(line, self.points[3], self.points[4], self.ref_cm)
        except ValueError:
            return None

    def is_foul(self, p: Point) -> bool:
        """True when p is past the null line on the sand side AND the shown value (0.1 cm)
        differs from 0: a point that reads 0.0 cm is on the line, so valid."""
        cm = self.signed_cm(p)
        return cm is not None and round(cm, 1) < 0

    # ---- (de)serialisation ---------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "points": {str(k): list(v) for k, v in self.points.items()},
            "ref_cm": self.ref_cm,
            "front_positive": self.front_positive,
        }

    @classmethod
    def from_dict(cls, data: Optional[dict]) -> "Reference":
        ref = cls()
        if not data:
            return ref
        ref.ref_cm = float(data.get("ref_cm", DEFAULT_REF_CM))
        ref.front_positive = bool(data.get("front_positive", True))
        for k, v in (data.get("points") or {}).items():
            ref.points[int(k)] = (float(v[0]), float(v[1]))
        return ref
