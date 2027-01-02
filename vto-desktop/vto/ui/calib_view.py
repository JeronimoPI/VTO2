"""VideoView parts: the guided 10-point calibration and the original / corrected viewing modes.

Calibration points live in ORIGINAL camera pixels (the capture shows the untouched image while
calibrating), so the correction never moves its own reference. Viewing modes draw every
image-anchored overlay once on corrected pixels and warp that layer with the coordinate engine
onto the original image; fixed screen elements (labels, badges) are drawn afterwards, unwarped.
"""
from __future__ import annotations

import copy
import math
from typing import Optional

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap

from ..core import calib

LINE_COLORS = {"zero": QColor(235, 40, 40), "ref": QColor(40, 110, 255)}
LINE_PREFIX = {"zero": "N", "ref": "R"}
VIEW_MODES = ("corr_ov", "corr", "orig_ov", "orig", "side", "slider")


class CalibViewMixin:
    def _calib_init(self) -> None:
        self._calib = None
        self._undo, self._redo = [], []
        self._view_mode = "corr_ov"
        self._orig = None                  # (original frame, engine, roi of the shown frame)
        self._split = 0.5

    # ---- calibration state -----------------------------------------------------------------
    def calibrating(self) -> bool:
        return self._calib is not None

    def begin_calibration(self, zero: Optional[dict] = None, ref: Optional[dict] = None) -> None:
        self._calib = {"lines": {"zero": calib.LineCal(zero), "ref": calib.LineCal(ref)},
                       "active": "zero", "sel": None, "drag": False}
        self._undo, self._redo = [], []
        self.calib_select("zero", self._calib["lines"]["zero"].next_index() or 1)
        self._calib_emit()

    def end_calibration(self) -> None:
        self._calib = None
        self._mag_src = None
        self.update()

    def calib_lines(self):
        return self._calib["lines"] if self._calib else None

    def calib_active(self):
        return (self._calib["active"], self._calib["sel"]) if self._calib else (None, None)

    def calib_select(self, line: str, idx: Optional[int]) -> None:
        self._calib["active"], self._calib["sel"] = line, idx
        lc = self._calib["lines"][line]
        self._mag_src = lc.points.get(idx) if idx else None
        self._calib_emit()

    def _snapshot(self):
        return copy.deepcopy((self._calib["lines"], self._calib["active"], self._calib["sel"]))

    def _push_undo(self) -> None:
        self._undo.append(self._snapshot())
        del self._undo[:-200]
        self._redo.clear()

    def calib_undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self._snapshot())
        self._calib["lines"], self._calib["active"], self._calib["sel"] = self._undo.pop()
        self._calib_emit()
        return True

    def calib_redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self._snapshot())
        self._calib["lines"], self._calib["active"], self._calib["sel"] = self._redo.pop()
        self._calib_emit()
        return True

    def calib_place(self, p) -> None:
        """Click on the image: place the next hand point (1, then 5) of the active line."""
        line = self._calib["active"]
        lc = self._calib["lines"][line]
        idx = lc.next_index()
        if idx not in (1, 5):
            return
        self._push_undo()
        lc.place(idx, p)
        nxt = lc.next_index()
        self.calib_select(line, 5 if nxt == 5 else 3)       # after N1 -> N5, after N5 -> N3 (generated)

    def calib_move(self, idx: int, p, undo: bool = True) -> None:
        line = self._calib["active"]
        if undo:
            self._push_undo()
        self._calib["lines"][line].points[idx] = (float(p[0]), float(p[1]))
        self._mag_src = self._calib["lines"][line].points[idx]
        self._calib_emit()

    def calib_nudge(self, dx: float, dy: float) -> bool:
        if not self._calib or self._calib["sel"] is None:
            return False
        lc = self._calib["lines"][self._calib["active"]]
        p = lc.points.get(self._calib["sel"])
        if p is None:
            return False
        self.calib_move(self._calib["sel"], (p[0] + dx, p[1] + dy))
        return True

    def calib_confirm_centre(self) -> None:
        line = self._calib["active"]
        self._push_undo()
        self._calib["lines"][line].confirm_centre()
        self.calib_select(line, 2)

    def calib_reset_point(self) -> None:
        """Back to its generated position (3: middle of 1-5; 2/4: on the guide curve)."""
        lc = self._calib["lines"][self._calib["active"]]
        i = self._calib["sel"]
        if i is None or i not in lc.points:
            return
        self._push_undo()
        if i in (1, 5):
            lc.points.pop(i)
            for k in (2, 3, 4):
                lc.points.pop(k, None)
            lc.centre_done = False
            self.calib_select(self._calib["active"], lc.next_index())
            return
        if i == 3:
            a, b = lc.points[1], lc.points[5]
            lc.points[3] = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        else:
            lc.points[i] = calib.curve_point(lc.points, 0.25 if i == 2 else 0.75)
        self.calib_select(self._calib["active"], i)

    def calib_reset_line(self, line: Optional[str] = None) -> None:
        line = line or self._calib["active"]
        self._push_undo()
        self._calib["lines"][line] = calib.LineCal()
        self.calib_select(line, 1)

    def calib_reset_all(self) -> None:
        self._push_undo()
        self._calib["lines"] = {"zero": calib.LineCal(), "ref": calib.LineCal()}
        self.calib_select("zero", 1)

    def _calib_emit(self) -> None:
        self.calib_changed.emit()
        self.update()

    # ---- mouse -------------------------------------------------------------------------------
    def _calib_press(self, event) -> bool:
        if not self._calib or event.button() != Qt.LeftButton:
            return False
        pos = event.position()
        lc = self._calib["lines"][self._calib["active"]]
        near = [(math.dist((self._src_to_widget(p).x(), self._src_to_widget(p).y()), (pos.x(), pos.y())), i)
                for i, p in lc.points.items()]
        near = [n for n in near if n[0] <= 14]
        if near:
            idx = min(near)[1]
            self.calib_select(self._calib["active"], idx)
            self._calib["drag"] = True
            self._calib["drag_undo"] = True           # undo entry only once the point really moves
            return True
        src = self._widget_to_src(pos)
        if src is not None and lc.next_index() in (1, 5):
            self.calib_place(src)
        return True

    def _calib_drag(self, pos) -> bool:
        if not (self._calib and self._calib["drag"] and self._calib["sel"]):
            return False
        if self._calib.pop("drag_undo", False):
            self._push_undo()
        src = self._widget_to_src_raw(pos)                  # sub-pixel source coordinates
        w, h = self._src_w, self._src_h
        self.calib_move(self._calib["sel"], (min(max(src[0], 0.0), w - 1.0), min(max(src[1], 0.0), h - 1.0)),
                        undo=False)
        return True

    def _calib_release(self) -> bool:
        if self._calib and self._calib["drag"]:
            self._calib["drag"] = False
            return True
        return False

    # ---- painting ----------------------------------------------------------------------------
    def _paint_calib(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setFont(QFont("Barlow", 10, QFont.Bold))
        for name, lc in self._calib["lines"].items():
            active = name == self._calib["active"]
            col = QColor(LINE_COLORS[name])
            col.setAlpha(255 if active else 130)
            pts = lc.points
            if 1 in pts and 5 in pts:
                pen = QPen(col, 1, Qt.DashLine)
                pen.setCosmetic(True)
                painter.setPen(pen)
                painter.drawLine(self._src_to_widget(pts[1]), self._src_to_widget(pts[5]))   # straight chord
                guide = calib.guide_curve(pts)
                pen = QPen(col, 1.5)
                pen.setCosmetic(True)
                painter.setPen(pen)
                for a, b in zip(guide, guide[1:]):
                    painter.drawLine(self._src_to_widget(a), self._src_to_widget(b))
            for i, p in pts.items():
                c = self._src_to_widget(p)
                sel = active and i == self._calib["sel"]
                painter.setPen(QPen(QColor("#ffffff") if sel else col, 2 if sel else 1.5))
                painter.setBrush(Qt.NoBrush)
                r = 7.0 if sel else 5.0
                painter.drawEllipse(c, r, r)
                painter.drawLine(QPointF(c.x() - 2, c.y()), QPointF(c.x() + 2, c.y()))
                painter.drawLine(QPointF(c.x(), c.y() - 2), QPointF(c.x(), c.y() + 2))
                painter.setPen(col)
                painter.drawText(QPointF(c.x() + 9, c.y() - 8), f"{LINE_PREFIX[name]}{i}")

    # ---- viewing modes -----------------------------------------------------------------------
    def set_view_mode(self, mode: str) -> None:
        self._view_mode = mode if mode in VIEW_MODES else "corr_ov"
        self.update()

    def view_mode(self) -> str:
        return self._view_mode

    def set_original(self, frame: Optional[np.ndarray], engine=None, roi=None) -> None:
        """The untouched camera frame belonging to the shown frame (+ its engine, clip ROI)."""
        self._orig = (frame, engine, roi) if frame is not None and engine is not None else None
        if self._view_mode not in ("corr_ov", "corr"):
            self.update()

    def overlays_visible(self) -> bool:
        return self._view_mode != "corr" or self.calibrating()

    def _needs_composite(self) -> bool:
        return (not self.calibrating() and self._view_mode in ("orig_ov", "orig", "side", "slider")
                and self._orig is not None and self._frame is not None)

    def overlay_layer(self) -> np.ndarray:
        """All image-anchored overlays on corrected pixels of the shown frame: BGRA uint8."""
        h, w = self._frame.shape[:2]
        img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        saved = (self._scale, self._view_cx, self._view_cy, self._w, self._h, self._zoom)
        self._scale, self._zoom, self._w, self._h = 1.0, 1.0, w, h
        self._view_cx, self._view_cy = w / 2.0, h / 2.0
        p = QPainter(img)
        self._paint_lines(p, w, h)
        p.end()
        self._scale, self._view_cx, self._view_cy, self._w, self._h, self._zoom = saved
        ptr = img.constBits()
        return np.frombuffer(ptr, np.uint8, count=w * h * 4).reshape(h, w, 4).copy()

    def _tinted(self, frame, region_fn):
        """The side colour overlay (plank / sand) on any frame, region given on that frame."""
        if not self._overlay_side or self._reference.null_line() is None:
            return frame
        mask = region_fn()
        if mask is None:
            return frame
        a = self._overlay_alpha
        col = np.array(self._overlay_color, np.float32)
        out = frame.astype(np.float32)
        m = mask[..., None].astype(np.float32)
        return (out * (1 - a * m) + col * a * m).astype(np.uint8)

    def _side_mask_corr(self) -> Optional[np.ndarray]:
        from ..core import overlay as overlay_core

        h, w = self._frame.shape[:2]
        blank = np.zeros((h, w, 3), np.uint8)
        t = overlay_core.apply_overlay(blank, self._reference.null_line(), self._overlay_side, (255, 255, 255), 1.0,
                                       self._reference.front_positive, antialias=False)
        return (t.max(axis=2) > 127).astype(np.uint8)

    @staticmethod
    def _blend(frame: np.ndarray, layer: np.ndarray) -> np.ndarray:
        a = layer[..., 3:4].astype(np.float32) / 255.0
        return (frame.astype(np.float32) * (1 - a) + layer[..., :3].astype(np.float32)).clip(0, 255).astype(np.uint8)

    def composite_images(self):
        """(original with/without overlay, corrected on the original's canvas) as BGR arrays."""
        orig, engine, roi = self._orig
        with_ov = self._view_mode != "orig"
        corr = self._frame
        layer = self.overlay_layer() if with_ov else None
        a = orig
        if with_ov:
            side = self._side_mask_corr() if self._overlay_side and self._reference.null_line() is not None else None
            if side is not None:
                warped = engine.to_original_layer(side, roi)
                a = self._tinted(a, lambda: warped)
            a = self._blend(a, engine.to_original_layer(layer, roi))
        b = self._tinted(corr, self._side_mask_corr) if with_ov else corr
        if with_ov:
            b = self._blend(b, layer)
        if roi and (b.shape[0], b.shape[1]) != (orig.shape[0], orig.shape[1]):
            canvas = np.zeros_like(orig)
            x, y = int(roi[0]), int(roi[1])
            hh, ww = min(b.shape[0], canvas.shape[0] - y), min(b.shape[1], canvas.shape[1] - x)
            canvas[y:y + hh, x:x + ww] = b[:hh, :ww]
            b = canvas
        return a, b

    @staticmethod
    def _pix(frame: np.ndarray) -> QPixmap:
        rgb = np.ascontiguousarray(frame[:, :, ::-1])
        h, w = rgb.shape[:2]
        return QPixmap.fromImage(QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy())

    def _fit(self, w: int, h: int, box: QRectF) -> QRectF:
        s = min(box.width() / w, box.height() / h)
        return QRectF(box.x() + (box.width() - w * s) / 2, box.y() + (box.height() - h * s) / 2, w * s, h * s)

    def _paint_composite(self, painter: QPainter) -> None:
        """View-only modes: no measuring here (that is done on the corrected image)."""
        a, b = self.composite_images()
        W, H = self.width(), self.height()
        mode = self._view_mode
        if mode in ("orig_ov", "orig"):
            painter.drawPixmap(self._fit(a.shape[1], a.shape[0], QRectF(0, 0, W, H)), self._pix(a), QRectF(0, 0, a.shape[1], a.shape[0]))
            self._compare_label(painter, 10, "ORIGINEEL CAMERABEELD", QColor(120, 120, 120, 235))
        elif mode == "side":
            half = W / 2
            for img, x in ((a, 0.0), (b, half)):
                painter.drawPixmap(self._fit(img.shape[1], img.shape[0], QRectF(x, 0, half, H)), self._pix(img),
                                   QRectF(0, 0, img.shape[1], img.shape[0]))
            painter.setPen(QPen(QColor("#ffffff"), 2))
            painter.drawLine(QPointF(half, 0), QPointF(half, H))
            self._compare_label(painter, 10, "ORIGINEEL", QColor(120, 120, 120, 235))
            self._compare_label(painter, half + 10, "GECORRIGEERD", QColor(30, 160, 70, 235))
        else:
            target = self._fit(a.shape[1], a.shape[0], QRectF(0, 0, W, H))
            x = target.x() + self._split * target.width()
            painter.drawPixmap(target, self._pix(b), QRectF(0, 0, b.shape[1], b.shape[0]))
            painter.save()
            painter.setClipRect(QRectF(0, 0, x, H))
            painter.drawPixmap(target, self._pix(a), QRectF(0, 0, a.shape[1], a.shape[0]))
            painter.restore()
            painter.setPen(QPen(QColor("#ffffff"), 2))
            painter.drawLine(QPointF(x, 0), QPointF(x, H))
            self._compare_label(painter, max(10.0, x - 130), "ORIGINEEL", QColor(120, 120, 120, 235))
            self._compare_label(painter, x + 10, "GECORRIGEERD", QColor(30, 160, 70, 235))
        self._composite_target = QRectF(0, 0, W, H)

    def _composite_press(self, pos) -> bool:
        if not self._needs_composite():
            return False
        if self._view_mode == "slider":
            self._split = self._split_at(pos)
            self._split_drag = True
            self.update()
        return True

    def _composite_move(self, pos) -> bool:
        if getattr(self, "_split_drag", False):
            self._split = self._split_at(pos)
            self.update()
            return True
        return False

    def _split_at(self, pos) -> float:
        """Mouse x on the fitted image (letterbox aware), as the divider is drawn."""
        a = self._orig[0]
        t = self._fit(a.shape[1], a.shape[0], QRectF(0, 0, self.width(), self.height()))
        return max(0.0, min(1.0, (pos.x() - t.x()) / max(1.0, t.width())))

    def _composite_release(self) -> bool:
        if getattr(self, "_split_drag", False):
            self._split_drag = False
            return True
        return False
