"""Cam Control bar: camera controls above the image, collapsed by default (click ▼).

Emits normalised integer values; MainWindow forwards them to a camera controller. The
exact ranges map to common VISCA tables and can be tuned per camera model.
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt


class _LabeledSlider(QWidget):
    changed = Signal(int)

    def __init__(self, label: str, lo: int, hi: int, value: int, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        top = QLabel(label)
        top.setObjectName("SectionTitle")
        self.value_label = QLabel(str(value))
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setMinimum(lo)
        self.slider.setMaximum(hi)
        self.slider.setValue(value)
        self.slider.setFixedWidth(120)
        self.slider.valueChanged.connect(self._on_change)
        row = QHBoxLayout()
        row.addWidget(top)
        row.addStretch(1)
        row.addWidget(self.value_label)
        lay.addLayout(row)
        lay.addWidget(self.slider)

    def _on_change(self, v: int) -> None:
        self.value_label.setText(str(v))
        self.changed.emit(v)


class ZowieCamBar(QFrame):
    connect_requested = Signal(str, int, str)  # host, port, protocol
    discover_requested = Signal()
    shutter_changed = Signal(int)
    gain_changed = Signal(int)
    exposure_changed = Signal(int)
    white_balance_changed = Signal(int)
    gamma_changed = Signal(int)
    noise_reduction_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 6, 14, 6)
        outer.setSpacing(6)

        self.toggle_btn = QToolButton()
        self.toggle_btn.setObjectName("CollapseHeader")
        self.toggle_btn.setCheckable(True)
        self.toggle_btn.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.toggle_btn.setToolTip("Camerabediening openen of sluiten.")
        self.toggle_btn.toggled.connect(self.set_expanded)
        outer.addWidget(self.toggle_btn, 0, Qt.AlignLeft)

        self.content = QWidget()
        lay = QHBoxLayout(self.content)
        lay.setContentsMargins(0, 0, 0, 4)
        lay.setSpacing(16)
        outer.addWidget(self.content)

        self.host_edit = QLineEdit()
        self.host_edit.setPlaceholderText("Camera IP (e.g. 192.168.1.50)")
        self.host_edit.setFixedWidth(170)
        self.host_edit.setToolTip("Local address of the ZowieCam (VISCA-over-IP).")
        lay.addWidget(self.host_edit)

        self.find_btn = QPushButton("Zoeken")
        self.find_btn.setToolTip("ZowieCam/PTZ-camera's op het netwerk zoeken.")
        self.find_btn.clicked.connect(self.discover_requested.emit)
        lay.addWidget(self.find_btn)

        self.protocol = QComboBox()
        self.protocol.addItems(["visca-udp", "visca-tcp", "http"])
        self.protocol.setFixedWidth(110)
        lay.addWidget(self.protocol)

        self.connect_btn = QPushButton("Connect")
        self.connect_btn.setProperty("testid", "camera-connect")
        self.connect_btn.clicked.connect(self._on_connect)
        lay.addWidget(self.connect_btn)

        self.shutter = _LabeledSlider("Shutter", 0, 21, 10)
        self.gain = _LabeledSlider("Gain", 0, 30, 8)
        self.exposure = _LabeledSlider("Exposure", 0, 21, 10)
        self.gamma = _LabeledSlider("Gamma", 0, 9, 4)
        self.noise = _LabeledSlider("Noise Red.", 0, 5, 2)
        for w in (self.shutter, self.gain, self.exposure, self.gamma, self.noise):
            lay.addWidget(w)

        wb_wrap = QWidget()
        wb_lay = QVBoxLayout(wb_wrap)
        wb_lay.setContentsMargins(0, 0, 0, 0)
        wb_lay.setSpacing(2)
        wb_title = QLabel("White Balance")
        wb_title.setObjectName("SectionTitle")
        self.white_balance = QComboBox()
        self.white_balance.addItems(["Auto", "Indoor", "Outdoor", "One-Push", "Manual"])
        self.white_balance.setFixedWidth(120)
        wb_lay.addWidget(wb_title)
        wb_lay.addWidget(self.white_balance)
        lay.addWidget(wb_wrap)
        lay.addStretch(1)

        self.shutter.changed.connect(self.shutter_changed)
        self.gain.changed.connect(self.gain_changed)
        self.exposure.changed.connect(self.exposure_changed)
        self.gamma.changed.connect(self.gamma_changed)
        self.noise.changed.connect(self.noise_reduction_changed)
        self._wb_map = [0, 1, 2, 3, 5]
        self.white_balance.currentIndexChanged.connect(
            lambda i: self.white_balance_changed.emit(self._wb_map[i])
        )
        self.set_expanded(False)

    def set_expanded(self, on: bool) -> None:
        self.content.setVisible(on)
        self.toggle_btn.blockSignals(True)
        self.toggle_btn.setChecked(on)
        self.toggle_btn.blockSignals(False)
        self._paint_header()

    LINK = {  # state: (button text, tooltip, header suffix)
        "idle": ("Connect", "Niet verbonden. Klik om met de camera te verbinden.", ""),
        "wait": ("Verbinden\u2026", "Wacht op antwoord van de camera\u2026", "  \u00b7  verbinden\u2026"),
        "ok": ("Verbonden", "Verbonden: de camera antwoordt. Klik om opnieuw te verbinden.", "  \u00b7  verbonden"),
        "lost": ("Geen antwoord", "De verbinding is weggevallen: de camera antwoordt niet meer. "
                 "VTO blijft het proberen; klik om opnieuw te verbinden.", "  \u00b7  weggevallen"),
    }

    def set_link_state(self, state: str) -> None:
        self._link = state
        text, tip, _suffix = self.LINK[state]
        self.connect_btn.setText(text)
        self.connect_btn.setToolTip(tip)
        self.connect_btn.setProperty("camstate", state)
        self.connect_btn.style().unpolish(self.connect_btn)
        self.connect_btn.style().polish(self.connect_btn)
        self._paint_header()

    def link_state(self) -> str:
        return getattr(self, "_link", "idle")

    def _paint_header(self) -> None:
        arrow = "\u25b2" if self.toggle_btn.isChecked() else "\u25bc"
        self.toggle_btn.setText(arrow + "   CAM CONTROL" + self.LINK[self.link_state()][2].upper())

    def is_expanded(self) -> bool:
        return self.toggle_btn.isChecked()

    def _on_connect(self) -> None:
        self.connect_requested.emit(
            self.host_edit.text().strip(),
            52381 if self.protocol.currentText() != "visca-tcp" else 5678,
            self.protocol.currentText(),
        )

    def set_host(self, host: str, protocol: str = "visca-udp") -> None:
        self.host_edit.setText(host or "")
        idx = max(0, self.protocol.findText(protocol))
        self.protocol.setCurrentIndex(idx)

    def set_searching(self, on: bool) -> None:
        self.find_btn.setEnabled(not on)
        self.find_btn.setText("Zoeken…" if on else "Zoeken")

    def show_discovered(self, cameras: list) -> None:
        """Let the user pick one of the found cameras; fills the address and connects."""
        self.set_expanded(True)
        menu = QMenu(self)
        for cam in cameras:
            act = menu.addAction(f"{cam['name']}  —  {cam['ip']}  ({cam['via']})")
            act.triggered.connect(lambda _=False, ip=cam["ip"]: self._pick(ip))
        menu.exec(self.find_btn.mapToGlobal(self.find_btn.rect().bottomLeft()))

    def _pick(self, ip: str) -> None:
        self.host_edit.setText(ip)
        self._on_connect()
