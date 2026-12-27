"""Recording-ROI frame on the live view: darkened outside, an arrow handle per edge (each moves
only that edge), drag inside to move the frame, arrow keys nudge the selected edge (1 px,
Shift 10 px). Everything in source pixels. Mixed into VideoView."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF

from ..core import roi as roi_core

HANDLE = 22          # handle size in widget px
ACCENT = QColor("#ff6b35")


class RoiMixin:
    def _roi_init(self) -> None:
        self._roi: Optional[tuple] = None
        self._roi_edit = False
        self._roi_sel: Optional[str] = None
        self._roi_drag = None            # (kind, start_src, start_roi)

    # ---- API ----------------------------------------------------------------------
    def set_roi(self, roi) -> None:
        self._roi = tuple(roi) if roi else None
        self.update()

    def roi(self) -> Optional[tuple]:
        return self._roi

    def set_roi_edit(self, on: bool) -> None:
        self._roi_edit = bool(on)
        if not on:
            self._roi_sel = None
        self.setCursor(Qt.ArrowCursor)
        self.update()

    def roi_selected_edge(self) -> Optional[str]:
        return self._roi_sel

    def select_roi_edge(self, edge: Optional[str]) -> None:
        self._roi_sel = edge
        self.update()

    def nudge_roi(self, horizontal: bool, delta: int) -> bool:
        """Arrow key on the selected edge. Returns True when it was used."""
        if not (self._roi_edit and self._roi and self._roi_sel and self._frame is not None):
            return False
        if (self._roi_sel in ("left", "right")) != horizontal:
            return True                   # e.g. Up on a side edge: swallow, do nothing
        h, w = self._frame.shape[:2]
        self._set_roi_value(roi_core.move_edge(self._roi, self._roi_sel, delta, w, h), final=True)
        x, y, rw, rh = self._roi                       # magnifier follows the moved edge
        self._mag_src = {"left": (x, y + rh / 2), "right": (x + rw, y + rh / 2),
                         "top": (x + rw / 2, y), "bottom": (x + rw / 2, y + rh)}[self._roi_sel]
        self.update()
        return True

    # ---- geometry -------------------------------------------------------------------
    def _roi_widget_rect(self) -> QRectF:
        x, y, w, h = self._roi
        a, b = self._src_to_widget((x, y)), self._src_to_widget((x + w, y + h))
        return QRectF(a, b)

    def _roi_handles(self) -> dict:
        r = self._roi_widget_rect()
        c = r.center()
        return {"left": QPointF(r.left(), c.y()), "right": QPointF(r.right(), c.y()),
                "top": QPointF(c.x(), r.top()), "bottom": QPointF(c.x(), r.bottom())}

    def _set_roi_value(self, roi, final: bool) -> None:
        self._roi = roi
        self.update()
        self.roi_changed.emit(roi, final)

    # ---- mouse ------------------------------------------------------------------------
    def _roi_press(self, pos) -> bool:
        if not (self._roi_edit and self._roi and self._frame is not None):
            return False
        for edge, hp in self._roi_handles().items():
            if abs(pos.x() - hp.x()) <= HANDLE * 0.75 and abs(pos.y() - hp.y()) <= HANDLE * 0.75:
                self._roi_sel = edge
                self._roi_drag = ("edge", self._widget_to_src_raw(pos), self._roi)
                self.update()
                return True
        if self._roi_widget_rect().contains(pos):
            self._roi_drag = ("move", self._widget_to_src_raw(pos), self._roi)
            self.setCursor(Qt.ClosedHandCursor)
            return True
        self._roi_sel = None
        self.update()
        return True                        # edit mode: clicks never measure / set points

    def _roi_move(self, pos) -> bool:
        if not self._roi_drag:
            return False
        kind, start, r0 = self._roi_drag
        now = self._widget_to_src_raw(pos)
        dx, dy = round(now[0] - start[0]), round(now[1] - start[1])
        h, w = self._frame.shape[:2]
        if kind == "move":
            roi = roi_core.move(r0, dx, dy, w, h)
        else:
            roi = roi_core.move_edge(r0, self._roi_sel, dx if self._roi_sel in ("left", "right") else dy, w, h)
        self._set_roi_value(roi, final=False)
        return True

    def _roi_release(self) -> bool:
        if not self._roi_drag:
            return False
        self._roi_drag = None
        self.setCursor(Qt.ArrowCursor)
        self.roi_changed.emit(self._roi, True)
        return True

    # ---- paint ------------------------------------------------------------------------
    def _paint_roi(self, painter: QPainter, width: int, height: int) -> None:
        if not self._roi or self._frame is None or self._view_crop() is not None or getattr(self, "_no_crop", False):
            return                       # live shows only the frame itself / full-frame photo: nothing to mark
        r = self._roi_widget_rect()
        shade = QColor(0, 0, 0, 150)
        painter.fillRect(QRectF(0, 0, width, r.top()), shade)
        painter.fillRect(QRectF(0, r.bottom(), width, height - r.bottom()), shade)
        painter.fillRect(QRectF(0, r.top(), r.left(), r.height()), shade)
        painter.fillRect(QRectF(r.right(), r.top(), width - r.right(), r.height()), shade)
        painter.setPen(QPen(ACCENT if self._roi_edit else QColor("#ffffff"), 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(r)
        painter.setFont(QFont("Barlow", 11, QFont.Bold))
        label = "OPNAMEKADER  " + roi_core.describe(self._roi)
        tw = painter.fontMetrics().horizontalAdvance(label) + 14
        # Outside the frame (above, else below) so it never covers reference points.
        top = r.top() - 26 if r.top() >= 28 else (r.bottom() + 4 if r.bottom() + 28 <= height else r.bottom() - 26)
        box = QRectF(max(2.0, min(r.left(), width - tw - 2)), top, tw, 22)
        painter.fillRect(box, QColor(0, 0, 0, 190))
        painter.setPen(QColor("#ffffff"))
        painter.drawText(box, Qt.AlignCenter, label)
        if not self._roi_edit:
            return
        for edge, c in self._roi_handles().items():
            sel = edge == self._roi_sel
            painter.setPen(QPen(QColor("#ffffff"), 2))
            painter.setBrush(ACCENT if sel else QColor(20, 22, 28, 230))
            painter.drawRoundedRect(QRectF(c.x() - HANDLE / 2, c.y() - HANDLE / 2, HANDLE, HANDLE), 5, 5)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#ffffff"))
            s = HANDLE * 0.28
            if edge in ("left", "right"):           # double arrow <->: this edge moves sideways
                pts = [(-s * 1.4, 0), (-s * 0.2, -s), (-s * 0.2, s)], [(s * 1.4, 0), (s * 0.2, -s), (s * 0.2, s)]
            else:
                pts = [(0, -s * 1.4), (-s, -s * 0.2), (s, -s * 0.2)], [(0, s * 1.4), (-s, s * 0.2), (s, s * 0.2)]
            for tri in pts:
                painter.drawPolygon(QPolygonF([QPointF(c.x() + a, c.y() + b) for a, b in tri]))
