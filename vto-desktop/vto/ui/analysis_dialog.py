"""'Meetinstellingen' window: foul alert and the automatic-measure method."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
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
        self.setMinimumWidth(520)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        outer.setSpacing(16)

        foul_box = QGroupBox("Overtreding")
        foul_lay = QVBoxLayout(foul_box)
        self.foul_check = QCheckBox("Overtreding melden")
        self.foul_check.setToolTip("Meting rood met 'OVERTREDING' als het punt voorbij de nullijn in het zand ligt.")
        foul_lay.addWidget(self.foul_check)
        outer.addWidget(foul_box)

        auto_box = QGroupBox("Automatisch meten")
        form = QFormLayout(auto_box)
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

        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color:#8a90a0;")
        form.addRow("", self.hint)
        outer.addWidget(auto_box)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton("Sluiten")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        outer.addLayout(btn_row)
        self._on_method(0)

    def _on_method(self, _idx: int) -> None:
        ai = self.selected_method() == METHOD_AI
        for w in (self.api_key, self.api_key_label, self.model, self.model_label):
            w.setVisible(ai)
        self.threshold.setVisible(not ai)
        self.threshold_label.setVisible(not ai)
        self.threshold_row_label.setVisible(not ai)
        self.hint.setText(
            "Het beeld rond de plank wordt naar Google Gemini gestuurd. Elke meting kost een "
            "klein bedrag op je eigen Google-account. De sleutel wordt alleen op deze computer bewaard."
            if ai else
            "Vergelijkt het frame met een leeg beeld (standaard het eerste frame van de opname). "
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

    def values(self) -> dict:
        return {
            "method": self.selected_method(),
            "threshold": self.threshold.value(),
            "gemini_key": self.api_key.text().strip(),
            "gemini_model": self.model.text().strip() or DEFAULT_MODEL,
        }
