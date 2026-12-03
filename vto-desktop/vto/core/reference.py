"""The re-callable 4-point reference model.

Points 1 & 2 define the null line (take-off line, drawn red).
Points 3 & 4 define a known real-world distance (default 20 cm) giving the image scale.
The model is a plain data object with no Qt/OpenCV dependency so it can be serialised to
the local config file and unit-tested.
"""
from __future__ import annotations

from typing import Dict, Optional

from .geometry import (
    Line,
    Point,
    cm_per_pixel_from_gap,
    distance_cm_to_line,
    is_beyond_line,
    line_through,
)

DEFAULT_REF_CM = 20.0


class Reference:
    """Holds up to four named reference points and derives the line and scale.

    Points 1 & 2 are the outer ends of the null line (take-off line / plank, ~1.20 m).
    Points 3 & 4 are the outer ends of the take-off board, which sits DEFAULT_REF_CM
    (20 cm) in front of the null line. The perpendicular gap between the null line and
    the board line therefore represents 20 cm and gives the image scale.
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
        return line_through(self.points[1], self.points[2])

    def scale_cm_per_px(self) -> Optional[float]:
        line = self.null_line()
        if line is None or not self.has_scale():
            return None
        return cm_per_pixel_from_gap(line, self.points[3], self.points[4], self.ref_cm)

    def is_foul(self, p: Point) -> bool:
        """True when p is past the null line on the sand side AND the shown value (0.1 cm)
        differs from 0: a point that reads 0.0 cm is on the line, so valid."""
        line = self.null_line()
        if line is None or not self.has_scale():
            return False
        p3, p4 = self.points[3], self.points[4]
        board_mid = ((p3[0] + p4[0]) / 2.0, (p3[1] + p4[1]) / 2.0)
        if not is_beyond_line(line, p, board_mid):
            return False
        return round(distance_cm_to_line(line, p, self.scale_cm_per_px()), 1) > 0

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
