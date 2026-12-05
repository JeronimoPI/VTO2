"""'Slow-motion exporteren': originals + in-between frames as a separate video with a label."""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QMessageBox, QProgressBar, QPushButton, QVBoxLayout)

from ..video.interp import Interpolator, Timeline
from ..video.slowmo import ExportCancelled, export_slowmo, slowdown


class SlowmoDialog(QDialog):
    _progress = Signal(int, int)
    _done = Signal(str, str)        # path, error

    def __init__(self, parent, frames, fps: float, clip_path: str, center_original: int, factor: int,
                 method: str, interp_settings: dict):
        super().__init__(parent)
        self.setWindowTitle("Slow-motion exporteren")
        self.setMinimumWidth(560)
        self.frames, self.fps, self.clip_path = frames, fps, clip_path
        self.center, self.method, self.fi = center_original, method, interp_settings
        self._cancel = False
        self.written = None
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.factor = QComboBox()
        for f in (2, 4, 8):
            self.factor.addItem(f"{f}\u00d7", f)
        self.factor.setCurrentIndex(max(0, self.factor.findData(factor if factor > 1 else 2)))
        self.part = QComboBox()
        self.part.addItem(f"Rond huidige positie (\u00b1{interp_settings['fragment_s']:g} s)", "fragment")
        self.part.addItem("Hele clip", "all")
        self.out_fps = QComboBox()
        for f in (30, 60):
            self.out_fps.addItem(f"{f} beelden/s", f)
        self.label = QCheckBox("Label in beeld (ORIGINEEL / TUSSENBEELD, nummer, tijd)")
        self.label.setChecked(True)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet("color:#8a90a0;")
        form.addRow("Tussenbeelden", self.factor)
        form.addRow("Deel", self.part)
        form.addRow("Afspelen", self.out_fps)
        form.addRow("", self.label)
        lay.addLayout(form)
        lay.addWidget(self.summary)
        self.bar = QProgressBar()
        self.bar.setVisible(False)
        lay.addWidget(self.bar)
        row = QHBoxLayout()
        row.addStretch(1)
        self.cancel_btn = QPushButton("Annuleren")
        self.save_btn = QPushButton("Opslaan\u2026")
        self.save_btn.setObjectName("Primary")
        row.addWidget(self.cancel_btn)
        row.addWidget(self.save_btn)
        lay.addLayout(row)
        for c in (self.factor, self.part, self.out_fps):
            c.currentIndexChanged.connect(self._update_summary)
        self.save_btn.clicked.connect(self._save)
        self.cancel_btn.clicked.connect(self._on_cancel)
        self._progress.connect(lambda n, t: (self.bar.setRange(0, t), self.bar.setValue(n)))
        self._done.connect(self._on_done)
        self._update_summary()

    def timeline(self) -> Timeline:
        return Timeline(len(self.frames), self.fps, int(self.factor.currentData()))

    def frame_range(self):
        tl = self.timeline()
        if self.part.currentData() == "all":
            return tl, 0, tl.count - 1
        r = max(1, round(self.fi["fragment_s"] * tl.fps))
        lo, hi = max(0, self.center - r), min(tl.n - 1, self.center + r)
        return tl, tl.from_original(lo), tl.from_original(hi)

    def _update_summary(self, *_a) -> None:
        tl, a, b = self.frame_range()
        n, out = b - a + 1, int(self.out_fps.currentData())
        new = n - (tl.split(b)[0] - tl.split(a)[0] + 1)
        self.summary.setText(f"{n} beelden waarvan {new} geschat; de video duurt {n / out:.1f} s "
                             f"({slowdown(tl, out):.0f}\u00d7 langzamer dan echt). De originele clip blijft ongewijzigd.")

    def default_path(self) -> str:
        base = os.path.splitext(self.clip_path or "clip")[0]
        return f"{base}_slowmo_{int(self.factor.currentData())}x.mp4"

    def _save(self) -> None:
        path, _f = QFileDialog.getSaveFileName(self, "Slow-motion opslaan", self.default_path(), "Video (*.mp4 *.avi)")
        if path:
            self.start(path)

    def start(self, path: str) -> None:
        tl, a, b = self.frame_range()
        self._cancel = False
        self.save_btn.setEnabled(False)
        self.bar.setVisible(True)
        interp = Interpolator(self.frames, tl, method=self.method, gpu=self.fi["accel"], cache_mb=256, radius=1)

        def run():
            try:
                out = export_slowmo(interp.compute, tl, path, a, b, float(self.out_fps.currentData()),
                                    self.label.isChecked(), progress=self._progress.emit,
                                    cancelled=lambda: self._cancel)
                self._done.emit(out, "")
            except ExportCancelled:
                self._done.emit("", "")
            except Exception as exc:  # noqa: BLE001
                self._done.emit("", str(exc) or type(exc).__name__)
            finally:
                interp.close()

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def _on_cancel(self) -> None:
        if self.bar.isVisible() and not self.save_btn.isEnabled():
            self._cancel = True
        else:
            self.reject()

    def _on_done(self, path: str, error: str) -> None:
        self.save_btn.setEnabled(True)
        self.bar.setVisible(False)
        if error:
            QMessageBox.warning(self, "Exporteren mislukt", error)
            return
        if not path:
            self.summary.setText("Exporteren geannuleerd.")
            return
        self.written = path
        self.accept()
