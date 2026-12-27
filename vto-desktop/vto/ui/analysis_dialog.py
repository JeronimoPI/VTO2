"""'Meetinstellingen' window: foul alert and the automatic-measure method."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
)

from ..analysis.gemini import DEFAULT_MODEL

METHOD_DIFF = "diff"
METHOD_AI = "ai"


class AnalysisDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Meetinstellingen")
        self.setMinimumWidth(620)
        outer = QVBoxLayout(self)
        outer.setSizeConstraint(QLayout.SetMinimumSize)
        outer.setContentsMargins(18, 18, 18, 18)
        outer.setSpacing(16)

        foul_box = QGroupBox("Overtreding")
        foul_lay = QVBoxLayout(foul_box)
        self.foul_check = QCheckBox("Overtreding melden")
        self.foul_check.setToolTip("Meting rood met 'OVERTREDING' als het punt voorbij de nullijn in het zand ligt.")
        foul_lay.addWidget(self.foul_check)
        self.auto_verdict = QCheckBox("Automatisch Geldig / Overtreding aanduiden")
        self.auto_verdict.setChecked(True)
        self.auto_verdict.setToolTip("Uit: VTO meet niet zelf en zet geen oordeel; de jury meet en beslist met de hand.")
        foul_lay.addWidget(self.auto_verdict)
        outer.addWidget(foul_box)

        auto_box = QGroupBox("Automatisch meten")
        auto_v = QVBoxLayout(auto_box)
        form = QFormLayout()
        auto_v.addLayout(form)
        self.method = QComboBox()
        self.method.addItem("Vergelijken met leeg beeld (offline, gratis)", METHOD_DIFF)
        self.method.addItem("AI-beeldherkenning (Gemini, internet nodig)", METHOD_AI)
        self.method.currentIndexChanged.connect(self._on_method)
        form.addRow("Methode", self.method)

        sens_row = QHBoxLayout()
        self.threshold = QSlider(Qt.Horizontal)
        self.threshold.setRange(10, 90)
        self.threshold_label = QLabel()
        self.threshold.valueChanged.connect(lambda v: self.threshold_label.setText(str(v)))
        sens_row.addWidget(self.threshold, 1)
        sens_row.addWidget(self.threshold_label)
        self.threshold_row_label = QLabel("Drempel")
        form.addRow(self.threshold_row_label, sens_row)

        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.Password)
        self.api_key.setPlaceholderText("Gemini API-sleutel (aistudio.google.com)")
        self.api_key_label = QLabel("API-sleutel")
        form.addRow(self.api_key_label, self.api_key)
        self.model = QLineEdit(DEFAULT_MODEL)
        self.model_label = QLabel("Model")
        form.addRow(self.model_label, self.model)

        self.auto_after = QCheckBox("Na elke opname naar het afzetframe springen (voet komt los)")
        form.addRow("", self.auto_after)
        self.shadow = QCheckBox("Schaduwreductie (schaduwen van juryleden negeren)")
        self.shadow.setToolTip("Pixels die alleen donkerder worden met dezelfde kleur tellen niet als schoen.\n"
                               "Let op: een grijze schoen op een lichte plank kan dan wegvallen; zet het dan uit.")
        self.shadow.setChecked(True)
        self.shadow.toggled.connect(lambda _c: self._update_preview())
        form.addRow("", self.shadow)

        self.hint = QLabel()
        self.hint.setObjectName("Hint")
        auto_v.addWidget(self.hint)

        self.preview = QLabel("Voorbeeld verschijnt hier zodra er beeld,\neen leeg beeld en een referentie is.")
        self.preview.setFixedSize(560, 220)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setObjectName("Preview")
        self.preview_label = QLabel("Wat VTO als schoen ziet (live)")
        auto_v.addWidget(self.preview_label)
        auto_v.addWidget(self.preview)
        outer.addWidget(auto_box)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton("Sluiten")
        close_btn.setObjectName("dialog-close")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        outer.addLayout(btn_row)
        self._provider = None
        self._detector = None
        self._detector_key = None
        self._timer = QTimer(self)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self._update_preview)
        self._on_method(0)

    # ---- live sensitivity preview -------------------------------------------
    def set_preview_provider(self, fn) -> None:
        """fn() -> (frame, empty_frame, reference) or None."""
        self._provider = fn

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.layout().activate()
        self.adjustSize()
        self._timer.start()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def _update_preview(self) -> None:
        if self._provider is None or self.selected_method() != METHOD_DIFF:
            return
        data = self._provider()
        if not data:
            self.preview.setText("Nog geen voorbeeld: start de bron of open een clip, zet de 4 punten,\n"
                                 "en zorg voor een leeg beeld (knop 'Leeg beeld' of een opname).")
            return
        frame, empty, ref = data
        try:
            from ..core.autodetect import TipDetector

            key = (frame.shape, tuple(sorted(ref.points.items())))
            if key != self._detector_key:
                self._detector = TipDetector(frame.shape, ref)
                self._detector_key = key
            det = self._detector
            mask = det.mask(frame, empty, self.threshold.value(), self.shadow.isChecked())
            tip = det.tip(frame, empty, self.threshold.value(), self.shadow.isChecked())
        except ValueError as exc:
            self.preview.setText(str(exc))
            return
        crop = frame[det.y0:det.y1, det.x0:det.x1].copy()
        crop[mask.astype(bool)] = (0.4 * crop[mask.astype(bool)] + 0.6 * np.array([60, 60, 255])).astype(np.uint8)
        rgb = np.ascontiguousarray(crop[:, :, ::-1])
        h, w = rgb.shape[:2]
        img = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
        if tip is not None:
            from PySide6.QtGui import QColor, QPainter, QPen

            (tx, ty), _f = tip
            p = QPainter(img)
            p.setPen(QPen(QColor("#00e0a4"), 2))
            p.drawLine(int(tx - det.x0) - 8, int(ty - det.y0), int(tx - det.x0) + 8, int(ty - det.y0))
            p.drawLine(int(tx - det.x0), int(ty - det.y0) - 8, int(tx - det.x0), int(ty - det.y0) + 8)
            p.end()
        pix = QPixmap.fromImage(img).scaled(self.preview.width(), self.preview.height(),
                                            Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.preview.setPixmap(pix)

    def _on_method(self, _idx: int) -> None:
        ai = self.selected_method() == METHOD_AI
        for w in (self.api_key, self.api_key_label, self.model, self.model_label):
            w.setVisible(ai)
        self.threshold.setVisible(not ai)
        self.threshold_label.setVisible(not ai)
        self.threshold_row_label.setVisible(not ai)
        self.preview.setVisible(not ai)
        self.preview_label.setVisible(not ai)
        self.adjustSize()
        self.hint.setText(
            "Het beeld rond de plank wordt naar Google Gemini gestuurd.\n"
            "Elke meting kost een klein bedrag op je eigen Google-account.\n"
            "De sleutel wordt alleen op deze computer bewaard."
            if ai else
            "Vergelijkt het frame met een leeg beeld (standaard het eerste frame van de opname).\n"
            "Rood = pixels die VTO als schoen/atleet ziet, groen kruis = gevonden teen.\n"
            "Hogere drempel = minder gevoelig voor schaduw en ruis."
        )

    def selected_method(self) -> str:
        return self.method.currentData() or METHOD_DIFF

    def load(self, cfg: dict) -> None:
        self.method.setCurrentIndex(max(0, self.method.findData(cfg.get("method", METHOD_DIFF))))
        self.threshold.setValue(int(cfg.get("threshold", 35)))
        self.threshold_label.setText(str(self.threshold.value()))
        self.api_key.setText(cfg.get("gemini_key", ""))
        self.model.setText(cfg.get("gemini_model", DEFAULT_MODEL) or DEFAULT_MODEL)
        self.auto_after.setChecked(bool(cfg.get("auto_after_record", True)))
        self.auto_verdict.setChecked(bool(cfg.get("auto_verdict", True)))
        self.shadow.setChecked(bool(cfg.get("shadow_reduction", True)))

    def values(self) -> dict:
        return {
            "method": self.selected_method(),
            "threshold": self.threshold.value(),
            "gemini_key": self.api_key.text().strip(),
            "gemini_model": self.model.text().strip() or DEFAULT_MODEL,
            "auto_after_record": self.auto_after.isChecked(),
            "auto_verdict": self.auto_verdict.isChecked(),
            "shadow_reduction": self.shadow.isChecked(),
        }
