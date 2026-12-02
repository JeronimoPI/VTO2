"""The 'Network & source' settings window.

Groups two things the user configures before starting:
  * Network card  - which adapter to use for NDI discovery (default: automatic).
  * Source (feed) - capture device, RTSP stream, or NDI, with the NDI source list
                    and a 'Vernieuwen' (refresh) button.

The dialog only holds widgets and emits signals; MainWindow owns the NDI scan thread
and the capture lifecycle, reading values from here.
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from ..system.network import list_network_adapters


class SettingsDialog(QDialog):
    refresh_ndi = Signal()
    source_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Netwerk & bron")
        self.setMinimumWidth(520)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        outer.setSpacing(16)

        # ---- Network ---------------------------------------------------------
        net_box = QGroupBox("Netwerk")
        net_form = QFormLayout(net_box)
        self.net_combo = QComboBox()
        for label, value in list_network_adapters():
            self.net_combo.addItem(label, value)
        self.net_combo.currentIndexChanged.connect(lambda _i: self.source_changed.emit())
        net_form.addRow("Netwerkkaart", self.net_combo)
        hint = QLabel("NDI zoekt en ontvangt alleen via deze kaart. Een wijziging vraagt om\n"
                      "een herstart van VTO. ZowieCam-zoeken gebruikt ook deze kaart.")
        hint.setStyleSheet("color:#8a90a0;")
        net_form.addRow("", hint)
        outer.addWidget(net_box)

        # ---- Source ----------------------------------------------------------
        src_box = QGroupBox("Bron (feed)")
        src_form = QFormLayout(src_box)

        self.source_type = QComboBox()
        self.source_type.addItems(["Capture Device", "RTSP Stream", "NDI (HX)"])
        self.source_type.currentIndexChanged.connect(self._on_type)
        src_form.addRow("Type", self.source_type)

        self.device_index = QSpinBox()
        self.device_index.setRange(0, 15)
        self.device_index.setPrefix("Camera #")
        src_form.addRow("Capture-apparaat", self.device_index)

        self.rtsp_url = QLineEdit()
        self.rtsp_url.setPlaceholderText("rtsp://user:pass@host:554/stream")
        src_form.addRow("RTSP-adres", self.rtsp_url)

        ndi_row = QHBoxLayout()
        self.ndi_combo = QComboBox()
        self.ndi_combo.setMinimumWidth(280)
        self.ndi_refresh = QPushButton("Vernieuwen")
        self.ndi_refresh.setToolTip("Opnieuw op het gekozen netwerk naar NDI-bronnen zoeken.")
        self.ndi_refresh.clicked.connect(self.refresh_ndi.emit)
        ndi_row.addWidget(self.ndi_combo, 1)
        ndi_row.addWidget(self.ndi_refresh)
        self.ndi_row_label = QLabel("NDI-bron")
        src_form.addRow(self.ndi_row_label, ndi_row)

        outer.addWidget(src_box)

        # ---- Close -----------------------------------------------------------
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.close_btn = QPushButton("Sluiten")
        self.close_btn.clicked.connect(self.accept)
        btn_row.addWidget(self.close_btn)
        outer.addLayout(btn_row)

        self._on_type(self.source_type.currentIndex())

    def _on_type(self, idx: int) -> None:
        self.device_index.setVisible(idx == 0)
        self.rtsp_url.setVisible(idx == 1)
        self.ndi_combo.setVisible(idx == 2)
        self.ndi_refresh.setVisible(idx == 2)
        self.ndi_row_label.setVisible(idx == 2)
        self.source_changed.emit()

    def selected_adapter(self) -> str:
        return self.net_combo.currentData() or ""
