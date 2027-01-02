"""The central video widget.

Paints the current BGR frame scaled-to-fit, with the semi-transparent half-plane overlay
composited onto the pixels, then draws (in widget space) the four reference points, the red
null line, the 20 cm scale line, and the live measurement. Handles mouse interaction for
two modes: capturing reference points and measuring distance to the null line.

Reference points are always stored in *source pixel* coordinates so they stay correct when
the widget is resized or the clip is reviewed at a different display size.
"""
from __future__ import annotations

import math

from typing import Optional

import numpy as np
from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from ..core import geometry, lines, overlay as overlay_core
from ..core.reference import Reference
from .calib_view import CalibViewMixin
from .roi_overlay import RoiMixin

MODE_IDLE = "idle"
MODE_SET_REF = "set_ref"
MODE_MEASURE = "measure"


class _ViewCore(RoiMixin, CalibViewMixin):
    """Everything of the video view; VideoView (normal) and GLVideoView (hardware) only differ in
    how Qt gets the pixels on screen."""

    reference_point_added = Signal(int)   # index just captured
    reference_point_moved = Signal(int)   # Alt + arrows fine-tune of a placed point
    reference_complete = Signal()
    measured = Signal(float, bool)        # distance in cm, foul (sand side)
    status = Signal(str)
    roi_changed = Signal(object, bool)   # (x, y, w, h), final (mouse released / key)
    calib_changed = Signal()              # calibration points / selection changed
    step_requested = Signal(int)          # wheel (no modifier): -1 back / +1 forward

    MIN_ZOOM = 1.0
    MAX_ZOOM = 8.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(640, 360)
        self.setMouseTracking(True)
        self._frame: Optional[np.ndarray] = None
        self._reference = Reference()
        self._mode = MODE_IDLE
        self._roi_init()
        self._calib_init()

        self._overlay_side: Optional[str] = None
        self._overlay_color = (0, 128, 255)  # BGR
        self._overlay_alpha = 0.35

        self._measure_point: Optional[tuple] = None
        self._measure_cm: Optional[float] = None
        self._measure_foul = False
        self._measure_auto = False
        self._foul_alert = True
        self._hide_hud = False

        # Mapping from source pixels to widget coordinates, set every paint.
        self._scale = 1.0
        self._base_scale = 1.0
        self._src_w = 0
        self._src_h = 0
        self._w = 1
        self._h = 1

        # View transform (pure viewing aid; never changes stored data).
        self._zoom = 1.0
        self._view_cx: Optional[float] = None  # source point shown at widget centre
        self._view_cy: Optional[float] = None

        # Transient interaction state.
        self._panning = False
        self._pan_last = None
        self._rubber_start = None   # widget-space QPointF for Ctrl+drag zoom
        self._rubber_now = None

        self._line_styles = {k: lines.line_style(k) for k in lines.KINDS}
        self._render = lines.render_opts()
        self._mag = {"enabled": True, "factor": 4}
        self._mag_pos: Optional[QPointF] = None      # mouse position (widget)
        self._mag_src = None                         # keyboard: lens follows this source point
        self._ref_sel: Optional[int] = None          # reference point that Alt + arrows move
        self._mag_keepout: Optional[QRectF] = None   # e.g. the Overlay menu
        self._pix_cache = None

    # ---- external API --------------------------------------------------------
    def set_rec_badge(self, text: Optional[str]) -> None:
        """Red 'REC' badge while recording (None hides it). Not part of snapshots."""
        self._rec_badge = text
        self.update()

    def set_frame_info(self, lines: Optional[list], estimated: bool = False) -> None:
        """Info bar for interpolated review: green ORIGINEEL / orange TUSSENBEELD (geschat).
        Drawn on top of the frame (and into snapshots), never into the frame itself."""
        self._frame_info = (lines, estimated) if lines else None
        self.update()

    def set_compare(self, mode: Optional[str], other: Optional[np.ndarray] = None,
                    split: float = 0.5, label: str = "") -> None:
        """Viewing aid: 'side' = original next to the in-between frame, 'slider' = original left
        of a divider over the same image. Never in snapshots; measuring uses the main frame."""
        self._compare = (mode, other, max(0.0, min(1.0, split)), label) if mode and other is not None else None
        self.update()

    def compare_mode(self) -> Optional[str]:
        c = getattr(self, "_compare", None)
        return c[0] if c else None

    def set_line_styles(self, styles: dict, opts: Optional[dict] = None) -> None:
        """styles = {'null'|'reference'|'measure': {...}}; opts = anti-aliasing etc. (view only)."""
        for k, st in (styles or {}).items():
            self._line_styles[k] = lines.line_style(k, st)
        if opts is not None:
            self._render = lines.render_opts(opts)
        self.update()

    def line_style(self, kind: str) -> dict:
        return dict(self._line_styles[kind])

    def set_measure_line_style(self, style: dict) -> None:
        self.set_line_styles({"measure": {**self._line_styles["measure"], **style}})

    def set_magnifier(self, enabled: bool, factor: int) -> None:
        self._mag = {"enabled": bool(enabled), "factor": int(factor)}
        self.update()

    def set_grid(self, on: bool) -> None:
        """Straight reference grid over the screen (lens correction aid; never in photos/recordings)."""
        self._grid = bool(on)
        self.update()

    def _draw_grid(self, painter: QPainter) -> None:
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, False)
        pen = QPen(QColor(0, 200, 255, 110), 1)
        pen.setCosmetic(True)
        painter.setPen(pen)
        x0, y0, cw, ch = self._view_crop() or (0, 0, self._src_w, self._src_h)
        r = QRectF(self._src_to_widget((x0, y0)), self._src_to_widget((x0 + cw, y0 + ch)))
        painter.setClipRect(r.intersected(QRectF(self.rect())))
        n = 12                                            # over the picture only
        for i in range(1, n):
            x = r.left() + r.width() * i / n
            y = r.top() + r.height() * i / n
            painter.drawLine(QLineF(x, r.top(), x, r.bottom()))
            painter.drawLine(QLineF(r.left(), y, r.right(), y))
        painter.restore()

    def set_mag_keepout(self, rect: Optional[QRectF]) -> None:
        self._mag_keepout = rect
        self.update()

    def leaveEvent(self, event) -> None:
        self._mag_pos = None
        self._mag_src = None
        self.update()

    def nudge_measure(self, dx: int, dy: int) -> bool:
        """Move the measuring point by whole source pixels and measure again."""
        if self._measure_point is None or self._frame is None:
            return False
        h, w = self._frame.shape[:2]
        x = min(max(0.0, self._measure_point[0] + dx), w - 1.0)
        y = min(max(0.0, self._measure_point[1] + dy), h - 1.0)
        self._measure_auto = False
        self._mag_src = (x, y)
        self._do_measure((x, y))
        return True

    def set_null_line_style(self, style: dict) -> None:
        self.set_line_styles({"null": {**self._line_styles["null"], **style}})

    def set_frame(self, frame: np.ndarray) -> None:
        self._frame = frame
        self.update()

    def current_frame(self) -> Optional[np.ndarray]:
        return self._frame

    def set_measure_point(self, src: tuple, auto: bool = False) -> None:
        """Place the measuring point (e.g. an automatic suggestion)."""
        self._ref_sel = None
        self._measure_auto = auto
        self._do_measure(src)

    def clear_frame(self) -> None:
        self._frame = None
        self.update()

    def set_reference(self, ref: Reference) -> None:
        self._reference = ref
        self._ref_sel = None
        self.update()

    def selected_reference_point(self) -> Optional[int]:
        return self._ref_sel if self._ref_sel in self._reference.points else None

    def select_reference_point(self, idx: Optional[int]) -> None:
        self._ref_sel = idx if idx in self._reference.points else None
        self.update()

    def nudge_reference(self, dx: int, dy: int) -> bool:
        """Move the selected reference point by whole source pixels (the measurement follows)."""
        idx = self.selected_reference_point()
        if idx is None or self._frame is None:
            return False
        h, w = self._frame.shape[:2]
        x, y = self._reference.points[idx]
        p = (min(max(0.0, x + dx), w - 1.0), min(max(0.0, y + dy), h - 1.0))
        partner = {1: 2, 2: 1, 3: 4, 4: 3}[idx]
        if partner in self._reference.points and math.dist(self._reference.points[partner], p) < 1:
            return True                                    # would fall on its partner: keep it
        self._reference.set_point(idx, p)
        self._mag_src = p
        if self._measure_point is not None:
            self._do_measure(self._measure_point)          # same point, new null line / scale
        self.reference_point_moved.emit(idx)
        self.status.emit(f"Punt {idx}: x {p[0]:.0f}  y {p[1]:.0f}  (Alt + pijltjes = 1 pixel)")
        self.update()
        return True

    def reference(self) -> Reference:
        return self._reference

    def set_mode(self, mode: str) -> None:
        self._mode = mode
        if mode == MODE_MEASURE:
            self.status.emit("Meten: elke klik is een nieuwe meting tot de nullijn. Esc verwijdert de meting.")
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
        self._ref_sel = None
        self._measure_point = None
        self._measure_cm = None
        self._measure_foul = False
        self._measure_auto = False
        self.update()

    def has_measurement(self) -> bool:
        return self._measure_point is not None

    def set_foul_alert(self, on: bool) -> None:
        self._foul_alert = bool(on)
        self.update()

    def snapshot_view(self) -> QImage:
        """Exactly what is on screen (zoom, lines, measurement, overlay), without HUD hints."""
        self._hide_hud = True
        saved, self._compare = getattr(self, "_compare", None), None
        try:
            return self.grab().toImage()
        finally:
            self._hide_hud = False
            self._compare = saved
            self.update()

    def snapshot_full(self) -> Optional[QImage]:
        """The full frame at source resolution with lines, measurement and overlay."""
        if self._frame is None:
            return None
        saved = (self._zoom, self._view_cx, self._view_cy)
        cmp_saved, self._compare = getattr(self, "_compare", None), None
        h, w = self._frame.shape[:2]
        crop_before = self._view_crop()
        self._zoom, self._view_cx, self._view_cy = 1.0, None, None
        self._no_crop = True                     # the whole frame, also when live shows only the ROI
        img = QImage(w, h, QImage.Format_RGB888)
        painter = QPainter(img)
        try:
            self._paint_content(painter, w, h)
        finally:
            painter.end()
            self._no_crop = False
            self._last_crop = crop_before        # live view keeps its own window, zoom and pan
        self._zoom, self._view_cx, self._view_cy = saved
        self._compare = cmp_saved
        self.update()
        return img

    def begin_set_reference(self) -> None:
        self._reference.clear()
        self.set_mode(MODE_SET_REF)

    def reset_view(self) -> None:
        """Back to full-fit (zoom 1x, centred). Pure viewing reset."""
        self._zoom = 1.0
        self._view_cx = None
        self._view_cy = None
        self.update()

    # ---- coordinate mapping --------------------------------------------------
    def _recompute_mapping(self, w: int, h: int) -> None:
        if self._frame is None:
            return
        src_h, src_w = self._frame.shape[:2]
        if src_w == 0 or src_h == 0:
            return
        crop = self._view_crop()
        # Reset the view if the source dimensions or the shown window (recording frame) changed.
        if src_w != self._src_w or src_h != self._src_h or crop != getattr(self, "_last_crop", None):
            self._view_cx = None
            self._view_cy = None
            self._last_crop = crop
        self._src_w, self._src_h = src_w, src_h
        self._w, self._h = w, h
        cx, cy, cw, ch = crop or (0, 0, src_w, src_h)
        if self._view_cx is None or self._view_cy is None:
            self._view_cx = cx + cw / 2.0
            self._view_cy = cy + ch / 2.0
        self._base_scale = min(w / cw, h / ch)
        self._scale = self._base_scale * self._zoom
        self._clamp_view()

    def _view_crop(self):
        if self.calibrating():
            return None                           # calibrating: the whole original image
        """Live with a recording frame (and not adjusting it): show only what will be recorded."""
        roi = getattr(self, "_roi", None)
        if not roi or getattr(self, "_roi_edit", False) or self._frame is None or getattr(self, "_no_crop", False):
            return None
        h, w = self._frame.shape[:2]
        return None if tuple(roi) == (0, 0, w, h) else tuple(roi)

    def _clamp_view(self) -> None:
        if self._src_w and self._src_h:
            x, y, w, h = self._view_crop() or (0, 0, self._src_w, self._src_h)
            self._view_cx = max(float(x), min(self._view_cx, float(x + w)))
            self._view_cy = max(float(y), min(self._view_cy, float(y + h)))

    def _src_to_widget(self, p) -> QPointF:
        return QPointF(
            self._w / 2.0 + (p[0] - self._view_cx) * self._scale,
            self._h / 2.0 + (p[1] - self._view_cy) * self._scale,
        )

    def _widget_to_src_raw(self, pos) -> tuple:
        if self._scale == 0:
            return (0.0, 0.0)
        x = self._view_cx + (pos.x() - self._w / 2.0) / self._scale
        y = self._view_cy + (pos.y() - self._h / 2.0) / self._scale
        return (x, y)

    def _widget_to_src(self, pos) -> Optional[tuple]:
        x, y = self._widget_to_src_raw(pos)
        cx, cy, cw, ch = self._view_crop() or (0, 0, self._src_w, self._src_h)
        if cx <= x <= cx + cw and cy <= y <= cy + ch:
            return (x, y)
        return None

    # ---- painting ------------------------------------------------------------
    def paintEvent(self, _event) -> None:
        self._render_view(QPainter(self))

    def _render_view(self, painter: QPainter) -> None:
        painter.fillRect(self.rect(), QColor("#000000"))
        if self._frame is None:
            painter.setPen(QColor("#5a5f6a"))
            painter.setFont(QFont("Barlow", 16))
            painter.drawText(self.rect(), Qt.AlignCenter,
                             "No video\nSelect a source and press Start")
            painter.end()
            return

        cmp = getattr(self, "_compare", None)
        if self._needs_composite():
            self._paint_composite(painter)
            if getattr(self, "_rec_badge", None):
                self._draw_rec_badge(painter)
            painter.end()
            return
        if cmp and cmp[0] == "side":
            self._paint_side(painter, cmp)
        else:
            self._paint_content(painter, self.width(), self.height())
        if not self._hide_hud:
            if getattr(self, "_grid", False) and self._frame is not None:
                self._draw_grid(painter)
            if not (cmp and cmp[0] == "side"):
                self._draw_magnifier(painter)
            self._draw_zoom_badge(painter)
            self._draw_rubber_band(painter)
        if getattr(self, "_rec_badge", None):
            self._draw_rec_badge(painter)
        painter.end()

    def _to_pixmap(self, frame: np.ndarray) -> QPixmap:
        null_line = self._reference.null_line()
        if self._overlay_side and null_line is not None:
            frame = overlay_core.apply_overlay(frame, null_line, self._overlay_side, self._overlay_color,
                                               self._overlay_alpha, self._reference.front_positive,
                                               antialias=self._render["antialias"])
        rgb = np.ascontiguousarray(frame[:, :, ::-1])
        h, w = rgb.shape[:2]
        return QPixmap.fromImage(QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy())

    def _compare_label(self, painter: QPainter, x: float, text: str, color: QColor) -> None:
        painter.setFont(QFont("Barlow", 11, QFont.Bold))
        w = painter.fontMetrics().horizontalAdvance(text) + 16
        rect = QRectF(x, self.height() - 34, w, 24)
        painter.fillRect(rect, color)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(rect, Qt.AlignCenter, text)

    def _paint_side(self, painter: QPainter, cmp) -> None:
        """Left: the shown (estimated) frame, interactive. Right: the original, same zoom/pan."""
        half = self.width() // 2
        self._paint_content(painter, half, self.height())   # info bar stays in the left half
        painter.save()
        painter.setClipRect(QRectF(half, 0, self.width() - half, self.height()))
        painter.translate(half, 0)
        tl = self._src_to_widget((0, 0))
        other = cmp[1]
        painter.drawPixmap(QRectF(tl.x(), tl.y(), other.shape[1] * self._scale, other.shape[0] * self._scale),
                           self._to_pixmap(other), QRectF(0, 0, other.shape[1], other.shape[0]))
        self._draw_reference(painter, self._reference.null_line())
        painter.restore()
        painter.setPen(QPen(QColor("#ffffff"), 2))
        painter.drawLine(QPointF(half, 0), QPointF(half, self.height()))
        self._compare_label(painter, 10, "TUSSENBEELD (geschat)", QColor(255, 140, 0, 235))
        self._compare_label(painter, half + 10, cmp[3] or "ORIGINEEL", QColor(30, 160, 70, 235))

    def _paint_slider(self, painter: QPainter, target: QRectF) -> None:
        _mode, other, split, label = self._compare
        x = target.x() + split * target.width()
        painter.save()
        painter.setClipRect(QRectF(0, 0, max(0.0, x), self.height()))
        painter.drawPixmap(target, self._to_pixmap(other), QRectF(0, 0, other.shape[1], other.shape[0]))
        painter.restore()
        painter.setPen(QPen(QColor("#ffffff"), 2))
        painter.drawLine(QPointF(x, 0), QPointF(x, self.height()))
        if not self._hide_hud:
            self._compare_label(painter, max(10.0, x - 190), label or "ORIGINEEL", QColor(30, 160, 70, 235))
            self._compare_label(painter, x + 10, "TUSSENBEELD", QColor(255, 140, 0, 235))

    def _draw_rec_badge(self, painter: QPainter) -> None:
        painter.setFont(QFont("Barlow", 16, QFont.Bold))
        text = self._rec_badge
        w = painter.fontMetrics().horizontalAdvance(text) + 24
        rect = QRectF(self.width() - w - 14, 12, w, 34)
        painter.fillRect(rect, QColor(200, 20, 30, 220))
        painter.setPen(QColor("#ffffff"))
        painter.drawText(rect, Qt.AlignCenter, text)

    def _draw_frame_info(self, painter: QPainter, width: int) -> None:
        lines, estimated = self._frame_info
        tag = "TUSSENBEELD (geschat)" if estimated else "ORIGINEEL"
        color = QColor(255, 140, 0, 235) if estimated else QColor(30, 160, 70, 235)
        info = "   ".join(lines)
        for size in (12, 11, 10, 9, 8):         # shrink to fit (e.g. half width when comparing)
            painter.setFont(QFont("Barlow", size, QFont.Bold))
            fm = painter.fontMetrics()
            tag_w = fm.horizontalAdvance(tag) + 20
            if tag_w + fm.horizontalAdvance(info) + 30 <= width - 20:
                break
        bar = QRectF(10, 10, min(width - 20, tag_w + fm.horizontalAdvance(info) + 30), 28)
        painter.fillRect(bar, QColor(0, 0, 0, 170))
        painter.fillRect(QRectF(bar.x(), bar.y(), tag_w, bar.height()), color)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(QRectF(bar.x(), bar.y(), tag_w, bar.height()), Qt.AlignCenter, tag)
        painter.drawText(QRectF(bar.x() + tag_w + 10, bar.y(), bar.width() - tag_w - 10, bar.height()),
                         Qt.AlignVCenter | Qt.AlignLeft, info)

    def _paint_content(self, painter: QPainter, width: int, height: int) -> None:
        self._recompute_mapping(width, height)
        crop = self._view_crop()
        if crop is not None:                      # nothing outside the recording frame
            x, y, w, h = crop
            painter.setClipRect(QRectF(self._src_to_widget((x, y)), self._src_to_widget((x + w, y + h))))

        null_line = self._reference.null_line()
        display = self._frame
        if self._overlay_side and null_line is not None and self.overlays_visible() and not self.calibrating():
            display = overlay_core.apply_overlay(
                self._frame, null_line, self._overlay_side,
                self._overlay_color, self._overlay_alpha,
                self._reference.front_positive, antialias=self._render["antialias"],
            )

        rgb = np.ascontiguousarray(display[:, :, ::-1])  # BGR -> RGB
        h, w = rgb.shape[:2]
        image = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888)
        pix = QPixmap.fromImage(image)
        tl = self._src_to_widget((0, 0))
        target = QRectF(tl.x(), tl.y(), w * self._scale, h * self._scale)
        painter.drawPixmap(target, pix, QRectF(0, 0, w, h))
        self._pix_cache = (pix, target, width, height)
        cmp = getattr(self, "_compare", None)
        if cmp and cmp[0] == "slider" and cmp[1].shape[:2] == (h, w):
            self._paint_slider(painter, target)
        if self.calibrating():
            self._paint_calib(painter)
        elif self.overlays_visible():
            self._paint_lines(painter, width, height)
        if crop is not None:
            painter.setClipping(False)
        if getattr(self, "_frame_info", None):
            self._draw_frame_info(painter, width)

    def _paint_lines(self, painter: QPainter, width: int, height: int) -> None:
        """Everything drawn over the picture; smooth unless anti-aliasing is switched off."""
        aa = self._render["antialias"]
        painter.setRenderHint(QPainter.Antialiasing, aa)
        painter.setRenderHint(QPainter.TextAntialiasing, aa)
        self._paint_roi(painter, width, height)      # live: recording frame under the lines
        self._draw_reference(painter, self._reference.null_line())
        self._draw_measurement(painter)

    # ---- magnifier (screen only: never in snapshots, recordings or exports) ---------------
    MAG_RADIUS = 80

    def _mag_centre(self) -> Optional[QPointF]:
        if self._mag_src is not None:
            return self._src_to_widget(self._mag_src)
        return self._mag_pos

    def _mag_lens(self, c: QPointF) -> QRectF:
        """Up-right of the point; flips at the image edge and away from the keep-out area."""
        r, off = self.MAG_RADIUS, self.MAG_RADIUS + 24
        W, H = self.width(), self.height()
        cands = [(c.x() + off, c.y() - off), (c.x() - off, c.y() - off),
                 (c.x() + off, c.y() + off), (c.x() - off, c.y() + off)]

        def fits(x, y):
            rect = QRectF(x - r, y - r, 2 * r, 2 * r)
            inside = rect.left() >= 0 and rect.top() >= 0 and rect.right() <= W and rect.bottom() <= H
            free = self._mag_keepout is None or not rect.intersects(self._mag_keepout)
            return inside and free

        x, y = next(((x, y) for x, y in cands if fits(x, y)), cands[0])
        k = self._mag_keepout
        if k is not None and QRectF(x - r, y - r, 2 * r, 2 * r).intersects(k):
            x = k.right() + r + 4                                  # step aside for the menu
        x, y = min(max(x, r), W - r), min(max(y, r), H - r)
        return QRectF(x - r, y - r, 2 * r, 2 * r)

    def _mag_label(self, f: float) -> str:
        """Zoom factor, plus what is being placed: the next reference point or the recording frame."""
        text = f"{int(f)}\u00d7"
        sel = self.selected_reference_point()
        if sel is not None and self._mag_src == self._reference.points[sel]:
            return text + f"  \u00b7  punt {sel}"
        if self._mode == MODE_SET_REF and self._reference.next_unset_index() is not None:
            return text + f"  \u00b7  punt {self._reference.next_unset_index()}"
        if getattr(self, "_roi_edit", False) and self._roi:
            return text + "  \u00b7  kader"
        return text

    def _draw_magnifier(self, painter: QPainter) -> None:
        c = self._mag_centre()
        if not self._mag["enabled"] or c is None or self._frame is None or self._pix_cache is None:
            return
        pix, target, width, height = self._pix_cache
        lens = self._mag_lens(c)
        f = float(self._mag["factor"])
        ring = QPainterPath()
        ring.addEllipse(lens)
        painter.save()
        painter.setClipPath(ring)
        painter.fillRect(lens, QColor("#000000"))
        painter.translate(lens.center())
        painter.scale(f, f)
        painter.translate(-c.x(), -c.y())
        painter.drawPixmap(target, pix, QRectF(0, 0, pix.width(), pix.height()))   # nearest: real pixels
        self._paint_lines(painter, width, height)
        painter.restore()
        painter.save()
        painter.setClipPath(ring)
        painter.setRenderHint(QPainter.Antialiasing, self._render["antialias"])
        cross = QPen(QColor(255, 255, 255, 220), 1)
        cross.setCosmetic(True)
        painter.setPen(cross)
        m = lens.center()
        painter.drawLine(QLineF(lens.left(), m.y(), lens.right(), m.y()))
        painter.drawLine(QLineF(m.x(), lens.top(), m.x(), lens.bottom()))
        painter.restore()
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(QPen(QColor("#d7dbe2"), 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(lens)
        painter.setPen(QColor("#d7dbe2"))
        painter.setFont(QFont("Barlow", 9, QFont.Bold))
        painter.drawText(QRectF(lens.left(), lens.bottom() - 22, lens.width(), 16), Qt.AlignCenter, self._mag_label(f))
        painter.restore()

    def _draw_zoom_badge(self, painter: QPainter) -> None:
        if self._zoom <= 1.001:
            return
        painter.setPen(QColor("#d7dbe2"))
        painter.setFont(QFont("Barlow", 12, QFont.Bold))
        painter.drawText(QPointF(14, 26), f"{self._zoom:.1f}×  (dubbelklik = reset)")

    def _draw_rubber_band(self, painter: QPainter) -> None:
        if self._rubber_start is None or self._rubber_now is None:
            return
        rect = QRectF(self._rubber_start, self._rubber_now).normalized()
        painter.setPen(QPen(QColor("#00e0a4"), 1, Qt.DashLine))
        painter.setBrush(QColor(0, 224, 164, 40))
        painter.drawRect(rect)

    def _draw_reference(self, painter: QPainter, null_line) -> None:
        pts = self._reference.points
        # Null line, drawn fully across the image.
        if null_line is not None:
            seg = geometry.clip_segment_to_rect(null_line, self._src_w, self._src_h)
            if seg:
                self._stroke(painter, "null", seg)
        # 20 cm reference line between points 3 and 4.
        if 3 in pts and 4 in pts:
            self._stroke(painter, "reference", (pts[3], pts[4]))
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
            if idx == self._ref_sel:                       # selected for Alt + arrows
                sel = QPen(QColor("#00c8ff"), 1.5)
                sel.setCosmetic(True)
                painter.setPen(sel)
                painter.setBrush(Qt.NoBrush)
                painter.drawEllipse(wp, 11, 11)

    def _stroke(self, painter: QPainter, kind: str, seg, color: Optional[str] = None) -> None:
        """One styled line (source coordinates). Fixed width = screen pixels at every zoom;
        sub-pixel off = ends snapped to pixel centres."""
        st = self._line_styles[kind]
        if not st["visible"] or st["opacity"] <= 0:
            return
        col = QColor(color or st["color"])
        col.setAlphaF(float(st["opacity"]))
        width = st["width"] * (self._zoom if self._render["scale_with_zoom"] else 1.0)
        pen = QPen(col, width)
        pen.setCosmetic(True)
        pen.setCapStyle(Qt.FlatCap)
        pen.setStyle({"dash": Qt.DashLine, "dot": Qt.DotLine}.get(st["style"], Qt.SolidLine))
        a, b = self._src_to_widget(seg[0]), self._src_to_widget(seg[1])
        if not self._render["subpixel"]:
            a = QPointF(math.floor(a.x()) + 0.5, math.floor(a.y()) + 0.5)
            b = QPointF(math.floor(b.x()) + 0.5, math.floor(b.y()) + 0.5)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, self._render["antialias"])
        painter.setPen(pen)
        painter.drawLine(QLineF(a, b))
        painter.restore()

    def measure_line(self):
        if self._measure_point is None:
            return None
        v = self._reference.signed_cm(self._measure_point)
        iso = self._reference.iso_line(v) if v is not None else None
        normal = iso or self._reference.null_line()
        if normal is None:
            return None
        a, b, _ = normal
        px, py = self._measure_point
        return (a, b, -(a * px + b * py))        # exactly through the measured point

    def remeasure(self) -> None:
        """Measure the same point again (after the reference changed)."""
        if self._measure_point is not None:
            self._do_measure(self._measure_point)

    def _draw_measurement(self, painter: QPainter) -> None:
        if self._measure_point is None or self._measure_cm is None:
            return
        wp = self._src_to_widget(self._measure_point)
        foul = self._foul_alert and self._measure_foul
        st = self._line_styles["measure"]
        color = QColor(lines.FOUL_COLOR) if foul else QColor(st["color"])
        # Other side of the null line = negative, also when the foul alert is off.
        neg = f"\u2212{self._measure_cm:.1f} cm" if self._measure_foul else f"{self._measure_cm:.1f} cm"
        text = f"OVERTREDING  {neg}" if foul else neg
        if self._measure_auto and not self._hide_hud:
            text += "  (voorstel)"
        # Straight line of every ground point at the measured distance (perspective of the 4 points),
        # across the image; without a valid plane: parallel to the null line through the point.
        line = self.measure_line()
        if line is not None:
            seg = geometry.clip_segment_to_rect(line, self._src_w, self._src_h)
            if seg:
                self._stroke(painter, "measure", seg, lines.FOUL_COLOR if foul else None)
        font = QFont("Barlow", 15 if foul else 13, QFont.Bold)
        painter.setFont(font)
        pos = QPointF(wp.x() + 10, wp.y() + 4)
        if foul:
            box = painter.fontMetrics().boundingRect(text)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 0, 0, 170))
            painter.drawRoundedRect(QRectF(pos.x() - 6, pos.y() - box.height(), box.width() + 12,
                                           box.height() + 8), 4, 4)
        painter.setPen(color)
        painter.drawText(pos, text)

    # ---- interaction ---------------------------------------------------------
    def _ctrl(self, event) -> bool:
        return bool(event.modifiers() & Qt.ControlModifier)

    def mousePressEvent(self, event) -> None:
        if self._frame is None:
            return
        if self.compare_mode() == "side" and event.position().x() > self._w:
            return                              # right half = original, view only
        if self._composite_press(event.position()) or self._calib_press(event):
            return
        if event.button() == Qt.LeftButton and not self._ctrl(event) and self._roi_press(event.position()):
            return
        # Ctrl + drag = rubber-band zoom (works in any mode).
        if event.button() == Qt.LeftButton and self._ctrl(event):
            self._rubber_start = event.position()
            self._rubber_now = event.position()
            self.update()
            return

        if self._mode == MODE_SET_REF:
            src = self._widget_to_src(event.position())
            if src is None:
                return
            idx = self._reference.next_unset_index()
            if idx is None:
                return
            partner = {2: 1, 4: 3}.get(idx)
            if partner in self._reference.points and math.dist(self._reference.points[partner], src) < 4:
                self.status.emit(f"Punt {idx} ligt op punt {partner}: klik verder weg op de lijn.")
                return
            self._reference.set_point(idx, src)
            self._ref_sel = idx                            # Alt + arrows fine-tune this point
            self.reference_point_added.emit(idx)
            nxt = self._reference.next_unset_index()
            if nxt is None:
                self._mode = MODE_IDLE
                self.reference_complete.emit()
                self.status.emit("Reference set. Null line and 20 cm scale are active.")
            else:
                self._emit_ref_prompt(nxt)
            self.update()
            return

        # Alt + click on a reference point selects it for fine-tuning with Alt + arrows.
        if event.button() == Qt.LeftButton and event.modifiers() & Qt.AltModifier:
            near = [(math.dist((self._src_to_widget(p).x(), self._src_to_widget(p).y()),
                               (event.position().x(), event.position().y())), i)
                    for i, p in self._reference.points.items()]
            near = [n for n in near if n[0] <= 12]
            if near:
                idx = min(near)[1]
                self.select_reference_point(idx)
                self.status.emit(f"Punt {idx} gekozen: verschuif met Alt + pijltjes (1 pixel).")
                return

        # Shift + click moves the measuring point (guards against accidental clicks).
        if event.button() == Qt.LeftButton and event.modifiers() & Qt.ShiftModifier:
            src = self._widget_to_src(event.position())
            if src is not None:
                self._measure_auto = False
                self._do_measure(src)
            return

        if self._mode == MODE_MEASURE and event.button() == Qt.LeftButton:
            # Every click is a new measurement; Esc removes it.
            src = self._widget_to_src(event.position())
            if src is not None:
                self._ref_sel = None
                self._measure_auto = False
                self._do_measure(src)
            return

        # Idle + zoomed in: left-drag pans the view.
        if event.button() == Qt.LeftButton and self._zoom > 1.001:
            self._panning = True
            self._pan_last = event.position()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:
        self._mag_pos = event.position()
        self._mag_src = None
        if self._mag["enabled"]:
            self.update()
        if self._calib_drag(event.position()) or self._composite_move(event.position()):
            return
        if self._roi_move(event.position()):
            return
        if self._rubber_start is not None:
            self._rubber_now = event.position()
            self.update()
            return
        if self._panning and self._pan_last is not None:
            dx = event.position().x() - self._pan_last.x()
            dy = event.position().y() - self._pan_last.y()
            self._pan_last = event.position()
            if self._scale:
                self._view_cx -= dx / self._scale
                self._view_cy -= dy / self._scale
                self._clamp_view()
                self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._calib_release() or self._composite_release() or self._roi_release():
            return
        if self._rubber_start is not None and self._rubber_now is not None:
            self._apply_rubber_zoom()
            self._rubber_start = None
            self._rubber_now = None
            self.update()
        if self._panning:
            self._panning = False
            self._pan_last = None
            self.unsetCursor()

    def mouseDoubleClickEvent(self, event) -> None:
        if self._frame is not None:
            self.reset_view()

    def _apply_rubber_zoom(self) -> None:
        rect = QRectF(self._rubber_start, self._rubber_now).normalized()
        if rect.width() < 8 or rect.height() < 8:
            return
        p1 = self._widget_to_src_raw(rect.topLeft())
        p2 = self._widget_to_src_raw(rect.bottomRight())
        region_w = abs(p2[0] - p1[0])
        region_h = abs(p2[1] - p1[1])
        if region_w < 1 or region_h < 1:
            return
        new_scale = min(self._w / region_w, self._h / region_h)
        zoom = new_scale / self._base_scale if self._base_scale else 1.0
        self._zoom = max(self.MIN_ZOOM, min(zoom, self.MAX_ZOOM))
        self._view_cx = (p1[0] + p2[0]) / 2.0
        self._view_cy = (p1[1] + p2[1]) / 2.0
        self._clamp_view()

    def wheelEvent(self, event) -> None:
        if self._frame is None:
            return
        delta = event.angleDelta().y()
        if delta == 0:
            return
        if self._ctrl(event):
            factor = 1.2 if delta > 0 else (1.0 / 1.2)
            pos = event.position()
            if self.compare_mode() == "side" and pos.x() > self._w:
                pos = QPointF(pos.x() - self._w, pos.y())    # same point on the original half
            self._zoom_at(pos, factor)
        else:
            # No modifier: step one frame (review mode reacts; live ignores).
            self.step_requested.emit(1 if delta < 0 else -1)

    def _zoom_at(self, widget_pos, factor: float) -> None:
        src = self._widget_to_src_raw(widget_pos)
        new_zoom = max(self.MIN_ZOOM, min(self._zoom * factor, self.MAX_ZOOM))
        if abs(new_zoom - self._zoom) < 1e-6:
            return
        self._zoom = new_zoom
        if new_zoom <= self.MIN_ZOOM + 1e-6:
            self.reset_view()
            return
        new_scale = self._base_scale * new_zoom
        # Keep the source point under the cursor fixed.
        self._view_cx = src[0] - (widget_pos.x() - self._w / 2.0) / new_scale
        self._view_cy = src[1] - (widget_pos.y() - self._h / 2.0) / new_scale
        self._scale = new_scale
        self._clamp_view()
        self.update()

    def _do_measure(self, src: tuple) -> None:
        line = self._reference.null_line()
        scale = self._reference.scale_cm_per_px()
        if line is None or scale is None:
            self.status.emit("Set the full 4-point reference before measuring.")
            return
        signed = self._reference.signed_cm(src)
        if signed is None:
            self.status.emit(self._reference.problem() or "Dit punt ligt buiten het meetbare vlak.")
            return
        cm = abs(signed)                             # perspective-correct; sign via foul flag
        self._measure_point = src
        self._measure_cm = cm
        self._measure_foul = self._reference.is_foul(src)
        self.measured.emit(cm, self._measure_foul)
        self.update()

    def _emit_ref_prompt(self, idx: Optional[int]) -> None:
        prompts = {
            1: "Reference 1/4: click the FIRST (outer) end of the null / take-off line.",
            2: "Reference 2/4: click the SECOND (outer) end of the null line.",
            3: "Reference 3/4: click the board line (20 cm in front) straight OPPOSITE point 1.",
            4: "Reference 4/4: click the board line straight OPPOSITE point 2.",
        }
        if idx in prompts:
            self.status.emit(prompts[idx])


class VideoView(_ViewCore, QWidget):
    """Normal (software) drawing."""


_GL_SUPPORT = None


def gl_supported() -> bool:
    """True when this computer can draw the view with OpenGL (checked once)."""
    global _GL_SUPPORT
    if _GL_SUPPORT is None:
        from PySide6.QtGui import QGuiApplication, QOpenGLContext

        ok = QGuiApplication.platformName() not in ("offscreen", "minimal")
        if ok:
            ctx = QOpenGLContext()
            ok = bool(ctx.create() and ctx.isValid())
        _GL_SUPPORT = ok
    return _GL_SUPPORT


def make_video_view(hw_accel: bool, parent=None):
    """(view, accelerated). Falls back to normal drawing when OpenGL is not available."""
    if hw_accel and gl_supported():
        try:
            from PySide6.QtOpenGLWidgets import QOpenGLWidget

            class GLVideoView(_ViewCore, QOpenGLWidget):
                paintEvent = QOpenGLWidget.paintEvent

                def paintGL(self) -> None:
                    self._render_view(QPainter(self))

            return GLVideoView(parent), True
        except Exception:  # noqa: BLE001 - any OpenGL trouble: draw normally
            pass
    return VideoView(parent), False
