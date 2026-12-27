"""Main-window side of the recording ROI and image rotation (mixed into MainWindow).

Live coordinates = source pixels of the mirrored + rotated frame. The ROI and rotation are
remembered per camera source; a clip stores its geometry in <clip>.vto.json and its
reference points are translated to clip coordinates, so measuring uses the same physical
points as in the live image."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDoubleSpinBox, QHBoxLayout, QLabel, QPushButton, QWidget

from ..core import roi as roi_core
from ..core.reference import Reference


class RoiWindowMixin:
    # ---- UI -------------------------------------------------------------------------
    def _build_roi_bar(self) -> QWidget:
        bar = QWidget()
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(0, 0, 0, 0)
        title = QLabel("OPNAMEKADER")
        title.setObjectName("SectionTitle")
        self.roi_edit_btn = QPushButton("Kader aanpassen")
        self.roi_edit_btn.setCheckable(True)
        self.roi_edit_btn.setToolTip("Sleep een randgreep (alleen die rand) of binnen het kader (hele kader). "
                                     "Pijltjes: geselecteerde rand 1 px, met Shift 10 px.")
        self.roi_edit_btn.toggled.connect(self._on_roi_edit)
        self.roi_full_btn = QPushButton("Volledig beeld")
        self.roi_full_btn.clicked.connect(self._roi_full)
        self.roi_label = QLabel("Volledig beeld")
        self.roi_label.setObjectName("Hint")
        rot_title = QLabel("ROTATIE")
        rot_title.setObjectName("SectionTitle")
        self.rot_spin = QDoubleSpinBox()
        self.rot_spin.setRange(-180.0, 180.0)
        self.rot_spin.setSingleStep(0.1)
        self.rot_spin.setDecimals(1)
        self.rot_spin.setSuffix(" \u00b0")
        self.rot_spin.setToolTip("Draait het hele beeld (live, opname en meten), incl. nullijn en referentielijn.")
        self.rot_spin.valueChanged.connect(self._on_rotation_spin)
        self.rot_auto_btn = QPushButton("Nullijn verticaal")
        self.rot_auto_btn.setToolTip("Draait het beeld zo dat de nullijn (punt 1-2) precies verticaal (90\u00b0) staat.")
        self.rot_auto_btn.clicked.connect(self._rotate_null_vertical)
        self.rot_hint = QLabel("")
        self.rot_hint.setObjectName("Hint")
        self.rot_hint.setAccessibleName("rotation-suggestion")
        self.rot_hint.setVisible(False)
        for w in (title, self.roi_edit_btn, self.roi_full_btn, self.roi_label):
            lay.addWidget(w)
        lay.addStretch(1)
        for w in (self.rot_hint, rot_title, self.rot_spin, self.rot_auto_btn):
            lay.addWidget(w)
        self.video.roi_changed.connect(self._on_roi_changed)
        self._roi_size = None          # (w, h) of the live frame the ROI belongs to
        self._clip_roi = None          # ROI of the clip under review (None = full frame)
        return bar

    def _roi_arrow(self, horizontal: bool, delta: int) -> bool:
        """Arrow keys go to the selected ROI edge while editing (else: normal shortcuts)."""
        return (not self._review_mode) and self.video.nudge_roi(horizontal, delta)

    # ---- per source state ---------------------------------------------------------------
    def _roi_store(self) -> dict:
        return dict(self.config.get("roi_by_source", {}) or {})

    def _roi_key(self) -> str:
        return roi_core.source_key(self._current_source_spec())

    def _roi_state(self) -> dict:
        return self._roi_store().get(self._roi_key(), {})

    def _save_roi_state(self, **kw) -> None:
        store = self._roi_store()
        store[self._roi_key()] = {**store.get(self._roi_key(), {}), **kw}
        self.config.set("roi_by_source", store)
        self.config.save()

    def _apply_source_geometry(self) -> None:
        """New capture: this source's remembered rotation + ROI (ROI checked at the first frame)."""
        st = self._roi_state()
        self.rot_spin.blockSignals(True)
        self.rot_spin.setValue(float(st.get("rotation", 0.0)))
        self.rot_spin.blockSignals(False)
        self._roi_size = None
        self.lens_page.set_source(self._source_label_text(), self._lens_store().get(self._roi_key(), {}))
        if self.capture is not None:
            self.capture.set_rotation(self.rot_spin.value())
            self.capture.set_lens(self.lens_page.current())
            self.capture.set_roi(None)

    # ---- lens correction: one set of profiles per camera source --------------------------
    def _lens_store(self) -> dict:
        return dict(self.config.get("lens_by_source", {}) or {})

    def _save_lens_state(self, state: dict) -> None:
        store = self._lens_store()
        store[self._roi_key()] = state
        self.config.set("lens_by_source", store)
        self.config.save()

    def _on_lens_values(self, values) -> None:
        if self.capture is not None:
            self.capture.set_lens(values)          # live preview: next frame already corrected

    def _source_label_text(self) -> str:
        spec = self._current_source_spec()
        t = spec.get("type", "device")
        return {"device": f"Capture #{spec.get('index', 0)}", "ndi": f"NDI {spec.get('name', '')}",
                "rtsp": f"RTSP {spec.get('url', '')}"}.get(t, self._roi_key())

    def _check_roi_for_frame(self, w: int, h: int) -> None:
        """First frame / resolution change: (re)validate the remembered frame."""
        if self._roi_size == (w, h):
            return
        st = self._roi_state()
        roi = st.get("roi")
        msg = None
        if roi and st.get("size") and tuple(st["size"]) != (w, h):
            roi = roi_core.rescale(tuple(roi), tuple(st["size"]), (w, h))
            msg = f"Bronresolutie gewijzigd naar {w}\u00d7{h}: opnamekader aangepast ({roi_core.describe(roi)})."
        roi = roi_core.clamp(tuple(roi), w, h) if roi else roi_core.full(w, h)
        self._roi_size = (w, h)
        self._set_roi(roi, save=bool(st.get("roi")))
        if msg:
            self._set_status(msg)

    def _set_roi(self, roi, save: bool = True) -> None:
        if self._roi_size is None:
            return
        w, h = self._roi_size
        roi = roi_core.clamp(roi, w, h)
        full = roi_core.is_full(roi, w, h)
        self.video.set_roi(None if (full and not self.roi_edit_btn.isChecked()) or self._review_mode else roi)
        if self.capture is not None:
            self.capture.set_roi(None if full else roi)
        self._live_roi = roi
        self._update_roi_label()
        if save:
            self._save_roi_state(roi=list(roi), size=[w, h])

    def _update_roi_label(self) -> None:
        roi = getattr(self, "_live_roi", None)
        if roi is None:
            return
        w, h = self._roi_size or (0, 0)
        text = "Volledig beeld" if roi_core.is_full(roi, w, h) else roi_core.describe(roi)
        if not roi_core.is_full(roi, w, h) and (roi[2] % 2 or roi[3] % 2):
            text += f"  (clip {roi[2] - roi[2] % 2} \u00d7 {roi[3] - roi[3] % 2}: encoder vraagt even maten)"
        out = roi_core.outside(self.video.reference().points, roi) if not self._review_mode else []
        self.roi_label.setProperty("warn", bool(out))
        if out:
            text += "  \u2014  referentiepunt " + ", ".join(map(str, out)) + " valt buiten het kader"
        self.roi_label.setText(text)
        self.roi_label.style().unpolish(self.roi_label)
        self.roi_label.style().polish(self.roi_label)

    def _on_roi_changed(self, roi, final: bool) -> None:
        self._set_roi(roi, save=final)

    def _on_roi_edit(self, on: bool) -> None:
        if on and self._review_mode:
            self.mode_btn.setChecked(False)          # the frame is set on the live image
        self.video.set_roi_edit(on)
        if on:
            self.video.setFocus()
        if self._roi_size:
            self._set_roi(self._live_roi, save=False)

    def _roi_full(self) -> None:
        if self._roi_size:
            self._set_roi(roi_core.full(*self._roi_size))

    # ---- rotation ---------------------------------------------------------------------
    def _on_rotation_spin(self, deg: float) -> None:
        self._set_rotation(deg)

    def _set_rotation(self, deg: float) -> None:
        deg = roi_core.normal_angle(deg)
        old = float(self._roi_state().get("rotation", 0.0))
        if self._roi_size and abs(deg - old) > 1e-9:
            # the lines turn with the picture: same physical points
            ref = self.video.reference()
            ref.points = roi_core.rotate_points(ref.points, deg - old, *self._roi_size)
            self.video.set_reference(ref)
            self._persist_reference()
        if self.capture is not None:
            self.capture.set_rotation(deg)
        self._save_roi_state(rotation=deg)
        if abs(self.rot_spin.value() - deg) > 1e-9:
            self.rot_spin.blockSignals(True)
            self.rot_spin.setValue(deg)
            self.rot_spin.blockSignals(False)
        self._update_roi_label()
        self._update_rotation_hint()

    def _null_tilt(self) -> Optional[float]:
        """Extra rotation that makes the live null line (points 1-2) vertical; None without both points."""
        pts = self.video.reference().points
        if self._review_mode or 1 not in pts or 2 not in pts:
            return None
        return roi_core.angle_for_vertical(pts[1], pts[2])

    @staticmethod
    def _tilt_text(a: float) -> str:
        turn = "linksom" if a > 0 else "rechtsom"
        return f"Nullijn {abs(a):.1f}\u00b0 scheef \u2014 voorstel: draai {a:+.1f}\u00b0 ({turn})"

    def _update_rotation_hint(self) -> None:
        a = self._null_tilt()
        self.rot_hint.setVisible(a is not None)
        self.rot_auto_btn.setText("Nullijn verticaal" if a is None or abs(a) < 0.05 else f"Nullijn verticaal ({a:+.1f}\u00b0)")
        if a is None:
            return
        vertical = abs(a) < 0.05
        self.rot_hint.setText("Nullijn staat verticaal" if vertical else self._tilt_text(a))
        self.rot_hint.setProperty("warn", not vertical)
        self.rot_hint.style().unpolish(self.rot_hint)
        self.rot_hint.style().polish(self.rot_hint)

    def _on_reference_point_added(self, i: int) -> None:
        self._persist_reference()
        a = self._null_tilt()
        if i in (1, 2) and a is not None and abs(a) >= 0.05:
            self._set_status(self._tilt_text(a) + ". Klik 'Nullijn verticaal' om het beeld te draaien.")

    def _rotate_null_vertical(self) -> None:
        pts = self.video.reference().points
        if 1 not in pts or 2 not in pts:
            self._set_status("Zet eerst punt 1 en 2 (de nullijn).")
            return
        self._set_rotation(self.rot_spin.value() + roi_core.angle_for_vertical(pts[1], pts[2]))
        self._set_status(f"Beeld gedraaid: nullijn verticaal ({self.rot_spin.value():.1f}\u00b0).")

    # ---- clips ------------------------------------------------------------------------
    def _clip_reference(self, clip_path: str) -> Reference:
        """Live reference translated to this clip's pixels (cropped clips start at the ROI)."""
        meta = roi_core.read_meta(clip_path)
        self._clip_roi = tuple(meta["roi"]) if meta and meta.get("roi") else None
        if meta and meta.get("reference"):                  # set again for this jump only (clip pixels)
            return Reference.from_dict(meta["reference"])
        live = Reference.from_dict(self.config.get("reference"))
        live.points = roi_core.to_clip(live.points, self._clip_roi)
        return live

    # ---- reference of one jump (review sidebar) ---------------------------------------------
    def _begin_clip_reference(self) -> None:
        if not (self._review_mode and self._clip_path):
            return
        self._begin_set_reference()
        self._set_status("Referentie voor deze sprong: klik punt 1 t/m 4. De camera-referentie blijft ongewijzigd.")

    def _save_clip_reference(self) -> None:
        ref = self.video.reference()
        if not ref.is_complete():
            return
        roi_core.update_meta(self._clip_path, reference=ref.to_dict())
        self.video.remeasure()
        self._update_clip_ref_state()

    def _reset_clip_reference(self) -> None:
        if not (self._review_mode and self._clip_path):
            return
        roi_core.update_meta(self._clip_path, reference=None)
        self.video.set_reference(self._clip_reference(self._clip_path))
        self.video.remeasure()
        self._update_clip_ref_state()
        self._set_status("Deze sprong gebruikt weer de referentie van de camera.")

    def _update_clip_ref_state(self) -> None:
        meta = roi_core.read_meta(self._clip_path) if self._clip_path else None
        own = bool(meta and meta.get("reference"))
        self.ov_ref_state.setText("Eigen referentie" if own else "Camera-referentie")
        self.ov_ref_reset.setEnabled(own)

    def _reference_for_config(self) -> dict:
        ref = self.video.reference()
        if self._review_mode and self._clip_roi:
            d = ref.to_dict()
            ref2 = Reference.from_dict(d)
            ref2.points = roi_core.to_source(ref.points, self._clip_roi)
            return ref2.to_dict()
        return ref.to_dict()

    def _back_to_live_reference(self) -> None:
        self._update_rotation_hint()
        if self.video.mode() == "set_ref":
            self.video.set_mode("idle")                  # a half re-set jump reference is dropped
        self.video.set_reference(Reference.from_dict(self.config.get("reference")))
        self._clip_roi = None
        if self._roi_size:
            self._set_roi(self._live_roi, save=False)

    def _capture_roi(self) -> Optional[tuple]:
        roi = getattr(self.capture, "roi", None)
        return roi if isinstance(roi, tuple) else None

    def _recording_burner_points(self) -> dict:
        roi = self._capture_roi()
        return roi_core.to_clip(self.video.reference().points, roi)

    def _warn_reference_outside(self) -> None:
        roi = self._capture_roi()
        out = roi_core.outside(self.video.reference().points, roi) if roi else []
        if out:
            self._set_status("Let op: referentiepunt " + ", ".join(map(str, out)) + " valt buiten het opnamekader "
                             "\u2014 meten blijft werken, maar het punt staat niet in de clip.")
