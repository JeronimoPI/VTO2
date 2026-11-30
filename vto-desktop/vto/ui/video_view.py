"""The central video widget.

Paints the current BGR frame scaled-to-fit, with the semi-transparent half-plane overlay
composited onto the pixels, then draws (in widget space) the four reference points, the red
null line, the 20 cm scale line, and the live measurement. Handles mouse interaction for
two modes: capturing reference points and measuring distance to the null line.

Reference points are always stored in *source pixel* coordinates so they stay correct when
the widget is resized or the clip is reviewed at a different display size.
"""
from __future__ import annotations

from typing import Optional

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from ..core import geometry, overlay as overlay_core
from ..core.reference import Reference

MODE_IDLE = "idle"
MODE_SET_REF = "set_ref"
MODE_MEASURE = "measure"


class VideoView(QWidget):
    reference_point_added = Signal(int)   # index just captured
    reference_complete = Signal()
    measured = Signal(float)              # distance in cm
    status = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(640, 360)
        self.setMouseTracking(True)
        self._frame: Optional[np.ndarray] = None
        self._reference = Reference()
        self._mode = MODE_IDLE

        self._overlay_side: Optional[str] = None
        self._overlay_color = (0, 128, 255)  # BGR
        self._overlay_alpha = 0.35

        self._measure_point: Optional[tuple] = None
        self._measure_cm: Optional[float] = None

        # Mapping from source pixels to widget coordinates, set every paint.
        self._scale = 1.0
        self._off_x = 0.0
        self._off_y = 0.0
        self._src_w = 0
        self._src_h = 0

    # ---- external API --------------------------------------------------------
    def set_frame(self, frame: np.ndarray) -> None:
        self._frame = frame
        self.update()

    def clear_frame(self) -> None:
        self._frame = None
        self.update()

    def set_reference(self, ref: Reference) -> None:
        self._reference = ref
        self.update()

    def reference(self) -> Reference:
        return self._reference

    def set_mode(self, mode: str) -> None:
        self._mode = mode
        if mode == MODE_MEASURE:
            self.status.emit("Measure: click a point to read its distance to the null line.")
        elif mode == MODE_SET_REF:
            nxt = self._reference.next_unset_index()
            self._emit_ref_prompt(nxt)
        self.update()

    def mode(self) -> str:
        return self._mode

    def set_overlay(self, side: Optional[str], color_bgr, alpha: float) -> None:
        self._overlay_side = side
        self._overlay_color = tuple(color_bgr)
        self._overlay_alpha = float(alpha)
        self.update()

    def clear_measurement(self) -> None:
        self._measure_point = None
        self._measure_cm = None
        self.update()

    def begin_set_reference(self) -> None:
        self._reference.clear()
        self.set_mode(MODE_SET_REF)

    # ---- coordinate mapping --------------------------------------------------
    def _recompute_mapping(self, w: int, h: int) -> None:
        if self._frame is None:
            return
        self._src_h, self._src_w = self._frame.shape[:2]
        if self._src_w == 0 or self._src_h == 0:
            return
        self._scale = min(w / self._src_w, h / self._src_h)
        disp_w = self._src_w * self._scale
        disp_h = self._src_h * self._scale
        self._off_x = (w - disp_w) / 2.0
        self._off_y = (h - disp_h) / 2.0

    def _src_to_widget(self, p) -> QPointF:
        return QPointF(self._off_x + p[0] * self._scale, self._off_y + p[1] * self._scale)

    def _widget_to_src(self, pos) -> Optional[tuple]:
        if self._scale == 0:
            return None
        x = (pos.x() - self._off_x) / self._scale
        y = (pos.y() - self._off_y) / self._scale
        if 0 <= x <= self._src_w and 0 <= y <= self._src_h:
            return (x, y)
        return None

    # ---- painting ------------------------------------------------------------
    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#000000"))
        if self._frame is None:
            painter.setPen(QColor("#5a5f6a"))
            painter.setFont(QFont("Barlow", 16))
            painter.drawText(self.rect(), Qt.AlignCenter,
                             "No video\nSelect a source and press Start")
            painter.end()
            return

        self._recompute_mapping(self.width(), self.height())

        null_line = self._reference.null_line()
        display = self._frame
        if self._overlay_side and null_line is not None:
            display = overlay_core.apply_overlay(
                self._frame, null_line, self._overlay_side,
                self._overlay_color, self._overlay_alpha,
                self._reference.front_positive,
            )

        rgb = np.ascontiguousarray(display[:, :, ::-1])  # BGR -> RGB
        h, w = rgb.shape[:2]
        image = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888)
        pix = QPixmap.fromImage(image)
        target = QRectF(self._off_x, self._off_y, w * self._scale, h * self._scale)
        painter.drawPixmap(target, pix, QRectF(0, 0, w, h))

        painter.setRenderHint(QPainter.Antialiasing, True)
        self._draw_reference(painter, null_line)
        self._draw_measurement(painter)
        painter.end()

    def _draw_reference(self, painter: QPainter, null_line) -> None:
        pts = self._reference.points
        # Null line (red), drawn fully across the image.
        if null_line is not None:
            seg = geometry.clip_segment_to_rect(null_line, self._src_w, self._src_h)
            if seg:
                painter.setPen(QPen(QColor("#ff2d2d"), 3))
                painter.drawLine(self._src_to_widget(seg[0]), self._src_to_widget(seg[1]))
        # 20 cm scale line (dashed accent).
        if 3 in pts and 4 in pts:
            pen = QPen(QColor("#ff6b35"), 2, Qt.DashLine)
            painter.setPen(pen)
            painter.drawLine(self._src_to_widget(pts[3]), self._src_to_widget(pts[4]))
        # Point markers with numbers.
        for idx in (1, 2, 3, 4):
            if idx not in pts:
                continue
            c = QColor("#ff2d2d") if idx in (1, 2) else QColor("#ff6b35")
            wp = self._src_to_widget(pts[idx])
            painter.setPen(QPen(QColor("#ffffff"), 2))
            painter.setBrush(c)
            painter.drawEllipse(wp, 6, 6)
            painter.drawText(QPointF(wp.x() + 9, wp.y() - 9), str(idx))

    def _draw_measurement(self, painter: QPainter) -> None:
        if self._measure_point is None or self._measure_cm is None:
            return
        wp = self._src_to_widget(self._measure_point)
        painter.setPen(QPen(QColor("#00e0a4"), 2))
        painter.setBrush(QColor("#00e0a4"))
        painter.drawEllipse(wp, 5, 5)
        painter.setFont(QFont("Barlow", 13, QFont.Bold))
        painter.drawText(QPointF(wp.x() + 10, wp.y() + 4), f"{self._measure_cm:.1f} cm")

    # ---- interaction ---------------------------------------------------------
    def mousePressEvent(self, event) -> None:
        if self._frame is None:
            return
        src = self._widget_to_src(event.position())
        if src is None:
            return
        if self._mode == MODE_SET_REF:
            idx = self._reference.next_unset_index()
            if idx is None:
                return
            self._reference.set_point(idx, src)
            self.reference_point_added.emit(idx)
            nxt = self._reference.next_unset_index()
            if nxt is None:
                self._mode = MODE_IDLE
                self.reference_complete.emit()
                self.status.emit("Reference set. Null line and 20 cm scale are active.")
            else:
                self._emit_ref_prompt(nxt)
            self.update()
        elif self._mode == MODE_MEASURE:
            self._do_measure(src)

    def _do_measure(self, src: tuple) -> None:
        line = self._reference.null_line()
        scale = self._reference.scale_cm_per_px()
        if line is None or scale is None:
            self.status.emit("Set the full 4-point reference before measuring.")
            return
        cm = geometry.distance_cm_to_line(line, src, scale)
        self._measure_point = src
        self._measure_cm = cm
        self.measured.emit(cm)
        self.update()

    def _emit_ref_prompt(self, idx: Optional[int]) -> None:
        prompts = {
            1: "Reference 1/4: click the FIRST end of the null (take-off) line.",
            2: "Reference 2/4: click the SECOND end of the null line.",
            3: "Reference 3/4: click the FIRST end of the 20 cm reference.",
            4: "Reference 4/4: click the SECOND end of the 20 cm reference.",
        }
        if idx in prompts:
            self.status.emit(prompts[idx])
