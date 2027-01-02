"""MainWindow part: 10-point calibration per camera, the shared coordinate engine, atomic apply,
per-clip calibration (historical replay), viewing modes and explicit re-analysis."""
from __future__ import annotations

import datetime
import os
from typing import Optional

from PySide6.QtWidgets import QMessageBox

from ..core import calib, coords
from ..core import roi as roi_core
from ..core.coords import CoordEngine
from ..core.reference import Reference

VIEW_LABELS = [("corr_ov", "Gecorrigeerd + overlay"), ("corr", "Gecorrigeerd zonder overlay"),
               ("orig_ov", "Origineel + overlay"), ("orig", "Origineel zonder overlay"),
               ("side", "Naast elkaar"), ("slider", "Voor / na (schuif)")]


class CalibWindowMixin:
    def _calib_setup(self) -> None:
        from .calib_panel import CalibPage

        self._engine_cache = None
        self._pending_engine = None
        self._clip_engine = None
        self._clip_camera = None                       # (path, frames) of the untouched clip
        self.calib_page = CalibPage()
        self.calib_page.start_requested.connect(self._start_calibration)
        self.calib_page.remove_requested.connect(self._remove_calibration)
        self.settings.add_page(self.calib_page, "Kalibratie")
        self._calib_panel = None
        if self.config.get("lens_by_source") and not self.config.get("lens_replaced_notice"):
            self.config.set("lens_replaced_notice", True)      # 0.4.x manual profiles are no longer used
            self.config.save()
            self._lens_notice = ("De handmatige lenscorrectie (K1\u2013P2) is vervangen door de kalibratie. "
                                 "Kalibreer elke camera opnieuw via Reference \u25be \u2192 Set / Recall.")
            from PySide6.QtCore import QTimer

            QTimer.singleShot(1500, lambda: self._set_status(self._lens_notice))

    @property
    def calib_panel(self):
        if self._calib_panel is None:                   # the view exists only after the UI is built
            from .calib_panel import CalibPanel

            self._calib_panel = CalibPanel(self.video, lambda: self._roi_size or (0, 0),
                                           lambda: self._current_calibration(), self)
            self._calib_panel.applied.connect(self._on_calibration_done)
            self._calib_panel.cancelled.connect(self._end_calibration_view)
        return self._calib_panel

    # ---- storage (per camera source) -------------------------------------------------------
    def _calib_store(self) -> dict:
        return dict(self.config.get("calibration_by_source", {}) or {})

    def _current_calibration(self) -> Optional[dict]:
        cal = self._calib_store().get(self._roi_key())
        if cal and self._roi_size and tuple(cal.get("size", ())) != tuple(self._roi_size):
            return None                                  # other resolution: not valid for this image
        return cal if calib.usable(cal) else None

    def _live_engine(self) -> CoordEngine:
        """The one coordinate engine of the live image (calibration + rotation + size)."""
        w, h = self._roi_size or (0, 0)
        cal = self._current_calibration()
        key = (w, h, self.rot_spin.value(), (cal or {}).get("version"), (cal or {}).get("k1"), (cal or {}).get("k2"))
        if self._engine_cache is None or self._engine_cache[0] != key:
            self._engine_cache = (key, CoordEngine.from_calibration(cal, w, h, self.rot_spin.value()))
        return self._engine_cache[1]

    # ---- apply (atomic: image and overlays switch on the same frame) -------------------------
    def _sync_calibration(self) -> None:
        """Source opened / resolution known: hand this camera's engine to the capture."""
        if self.capture is not None and self._roi_size:
            self.capture.set_calibration(self._live_engine())
        self._refresh_calib_page()

    def _apply_calibration(self, cal: dict, old: Optional[CoordEngine]) -> None:
        engine = self._live_engine()
        ref = Reference.from_dict(self.config.get("reference"))
        ref.points = coords.reference_points(cal, engine) if cal else ref.points
        roi = getattr(self, "_live_roi", None)
        new_roi = old.remap_roi(roi, engine) if (old is not None and roi and self._roi_size
                                                 and not roi_core.is_full(roi, *self._roi_size)) else None
        commit = (engine.version, ref, new_roi)
        if self.capture is not None and self.capture.isRunning():
            self._pending_engine = commit                 # waits for calibration_applied
            self.capture.set_calibration(engine)
        else:
            self._commit_calibration(commit)

    def _on_calibration_applied(self, version: int) -> None:
        pending = self._pending_engine
        if pending is not None and pending[0] == version:     # an older version's signal keeps waiting
            self._pending_engine = None
            self._commit_calibration(pending)

    def _commit_calibration(self, commit) -> None:
        _v, ref, new_roi = commit
        self.video.set_reference(ref)
        self.config.set("reference", ref.to_dict())
        self._save_hss_reference()
        self.config.save()
        if new_roi:
            self._set_roi(new_roi)
        self.video.clear_measurement()
        self._update_rotation_hint()
        self._refresh_calib_page()
        self.video.set_view_mode("corr_ov")
        self.view_combo.setCurrentIndex(0)

    # ---- guided calibration ------------------------------------------------------------------
    def _start_calibration(self) -> None:
        if self.capture is None or not self._roi_size or self._review_mode:
            self._begin_set_reference()               # no live camera: classic 4 points (no lens model)
            self._set_status("Geen live camera: 4 referentiepunten zetten. Start de camera voor de "
                             "10-punts kalibratie met lenscorrectie.")
            return
        self.settings.hide()
        self.measure_btn.setChecked(False)
        self.capture.view_original = True                  # points go on the untouched image
        self._mag_before = dict(self.video._mag)
        self.video.set_magnifier(True, max(3, int(self._mag_before.get("factor", 3))))
        cal = self._calib_store().get(self._roi_key())
        same = cal and tuple(cal.get("size", ())) == tuple(self._roi_size)
        self.calib_panel.start((cal or {}).get("zero") if same else None, (cal or {}).get("ref") if same else None)
        self.calib_panel.show()
        self.calib_panel.raise_()

    def _end_calibration_view(self) -> None:
        if self.capture is not None:
            self.capture.view_original = False
        if getattr(self, "_mag_before", None):
            self.video.set_magnifier(**self._mag_before)

    def _on_calibration_done(self, res: dict) -> None:
        self._end_calibration_view()
        old = self._live_engine()
        store = self._calib_store()
        counters = dict(self.config.get("calibration_versions", {}) or {})
        last = max(int(counters.get(self._roi_key(), 0)), int((store.get(self._roi_key()) or {}).get("version", 0)))
        counters[self._roi_key()] = last + 1                  # never reused, also after a removal
        self.config.set("calibration_versions", counters)
        res = {**res, "version": last + 1,
               "created": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}
        store[self._roi_key()] = res
        self.config.set("calibration_by_source", store)
        self.config.save()
        self._apply_calibration(res, old)
        self._set_status(f"Kalibratie v{res['version']} toegepast: {res['kind']}, RMS {res['rms_before']:.2f} \u2192 "
                         f"{res['rms_after']:.2f} px. Hele beeld, opnames en overlays gebruiken deze versie.")

    def _remove_calibration(self) -> None:
        old = self._live_engine()
        store = self._calib_store()
        if store.pop(self._roi_key(), None) is None:
            return
        self.config.set("calibration_by_source", store)
        self.config.save()
        ref = Reference.from_dict(self.config.get("reference"))
        self._engine_cache = None
        engine = self._live_engine()
        ref.points = {i: engine.point_o2c(old.point_c2o(p)) for i, p in ref.points.items()}   # same physical points
        self.config.set("reference", ref.to_dict())
        self._apply_calibration(None, old)

    def _refresh_calib_page(self) -> None:
        ref = Reference.from_dict(self.config.get("reference"))
        ok = ref.plane_map() is not None
        s = ref.scale_cm_per_px() if ok else None
        self.calib_page.show_state(self._source_label_text(), self._calib_store().get(self._roi_key()), ok,
                                   s * 10.0 if s else None,
                                   self.capture.lens_ms if self.capture is not None and self.capture.lens else None)

    # ---- recording and replay ----------------------------------------------------------------
    def _recording_calibration_meta(self) -> dict:
        """Stored with every clip: replay never depends on a later calibration."""
        e = self._live_engine()
        if self.capture is not None and hasattr(self.capture, "_engine"):
            # the model the capture really applies (a new one may still be pending until its frame)
            used = self.capture._engine
            e = used if used is not None else CoordEngine(e.w, e.h, 0.0, 0.0, e.rotation, 0)
        return {**e.describe(), "reference": self.video.reference().to_dict()}

    def _clip_calibration(self, clip: str):
        meta = roi_core.read_meta(clip) or {}
        return meta.get("calibration"), meta

    def _load_clip_calibration(self, clip: str) -> None:
        cal, _meta = self._clip_calibration(clip)
        self._clip_engine = CoordEngine.from_description(cal)
        self._clip_camera = None
        self.video.set_original(None)

    def _clip_camera_frames(self):
        if not self._clip_path:
            return None
        if self._clip_camera is None or self._clip_camera[0] != self._clip_path:
            _cal, meta = self._clip_calibration(self._clip_path)
            rel = meta.get("camera_original")
            frames = None
            if rel:
                from ..video.recorder import load_clip_frames

                path = os.path.join(os.path.dirname(os.path.abspath(self._clip_path)), rel)
                if os.path.isfile(path):
                    frames = load_clip_frames(path)[0]
            self._clip_camera = (self._clip_path, frames)
        return self._clip_camera[1]

    def _update_original_view(self) -> None:
        """Give the view the untouched frame for the original / comparison modes."""
        mode = self.video.view_mode()
        need = mode not in ("corr_ov", "corr")
        if self.capture is not None:
            self.capture.keep_original = need and not self._review_mode
        if not need:
            self.video.set_original(None)
            return
        if self._review_mode:
            cam = self._clip_camera_frames()
            _cal, meta = self._clip_calibration(self._clip_path) if self._clip_path else (None, {})
            if cam and self._clip_engine is not None:
                i = min(self._clip_index, len(cam) - 1)
                roi = tuple(meta["roi"]) if meta.get("roi") else None
                self.video.set_original(cam[i], self._clip_engine, roi)
            else:
                self.video.set_original(None)
                self._set_status("Voor deze opname is geen origineel camerabeeld bewaard.")
        elif self.capture is not None and self.capture.last_original is not None:
            self.video.set_original(self.capture.last_original, self._live_engine(), None)

    def _on_view_mode(self, i: int) -> None:
        self.video.set_view_mode(VIEW_LABELS[i][0])
        self._update_original_view()

    # ---- explicit re-analysis of an old clip ---------------------------------------------------
    def _reanalyse_clip(self) -> None:
        if not (self._review_mode and self._clip_path):
            return
        cal, meta = self._clip_calibration(self._clip_path)
        cam = self._clip_camera_frames()
        old = CoordEngine.from_description(cal)
        if not cam or old is None:
            QMessageBox.information(self, "Heranalyse", "Voor deze opname is geen origineel camerabeeld bewaard.")
            return
        h, w = cam[0].shape[:2]
        cur = self._current_calibration()
        new = CoordEngine.from_calibration(cur, w, h, old.rotation)
        if QMessageBox.question(self, "Heranalyse met de huidige kalibratie",
                                f"Deze sprong is opgenomen met kalibratie v{old.version}. Opnieuw berekenen met "
                                f"v{new.version}? Het origineel blijft bewaard; de oude interpretatie wordt vervangen "
                                f"en als heranalyse gemarkeerd.") != QMessageBox.Yes:
            return
        from ..video.capture import CorrectedFrames
        from ..video.recorder import find_raw, write_clip

        roi = tuple(meta["roi"]) if meta.get("roi") else (0, 0, w, h)
        new_roi = old.remap_roi(roi, new)
        frames = CorrectedFrames(cam, new, new.rotation, new_roi)
        target = find_raw(self._clip_path) or self._clip_path
        written = write_clip(frames, target, meta.get("fps", 30.0))
        ref = Reference.from_dict((cal or {}).get("reference"))
        if ref.points:
            pts = old.from_roi(list(ref.points.values()), roi)
            pts = new.to_roi(new.orig_to_corr(old.corr_to_orig(pts)), new_roi)
            ref.points = {k: (float(p[0]), float(p[1])) for k, p in zip(ref.points.keys(), pts)}
        roi_core.update_meta(self._clip_path, roi=list(new_roi), clip_size=[frames.w, frames.h],
                             calibration={**new.describe(), "reference": ref.to_dict(),
                                          "reanalysis": {"from_version": old.version,
                                                         "at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}},
                             reference=None)
        self._set_status(f"Heranalyse klaar ({os.path.basename(written)}): kalibratie v{old.version} \u2192 v{new.version}.")
        self._load_clip(self._clip_path)
