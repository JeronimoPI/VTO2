"""Review transport: play/pause, frame stepping, slow-motion speed and a position slider.

Pure UI; MainWindow owns the playback timer and the loaded clip frames and reacts to
these signals (and to the Stream Deck jog wheel, which maps to step()).
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSlider,
    QVBoxLayout,
)


class ScrubSlider(QSlider):
    """Position slider: the wheel steps one frame, same direction as over the picture (down = next)."""
    stepped = Signal(int)

    def wheelEvent(self, event) -> None:
        d = event.angleDelta().y()
        if d:
            self.stepped.emit(1 if d < 0 else -1)
        event.accept()


class ReviewControls(QFrame):
    play_toggled = Signal(bool)
    step = Signal(int)            # -1 back, +1 forward
    speed_changed = Signal(float)  # 0.1 .. 1.0
    seek = Signal(int)             # absolute (virtual) frame index
    interp_changed = Signal(int)   # factor 1/2/4/8
    method_changed = Signal(str)   # "flow" | "rife"
    prepare_requested = Signal()
    compare_changed = Signal()     # mode or divider moved
    export_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 8, 14, 8)
        outer.setSpacing(6)

        title = QLabel("REVIEW")
        title.setObjectName("SectionTitle")
        transport = QHBoxLayout()
        transport.setSpacing(8)
        transport.addWidget(title)
        self.back_btn = QPushButton("\u25c0 Frame")
        self.back_btn.setProperty("testid", "review-step-back")
        self.play_btn = QPushButton("\u25b6 Play")
        self.play_btn.setCheckable(True)
        self.play_btn.setProperty("testid", "review-play")
        self.fwd_btn = QPushButton("Frame \u25b6")
        self.fwd_btn.setProperty("testid", "review-step-forward")
        self.back_btn.clicked.connect(lambda: self.step.emit(-1))
        self.fwd_btn.clicked.connect(lambda: self.step.emit(1))
        self.play_btn.toggled.connect(self._on_play)
        transport.addWidget(self.back_btn)
        transport.addWidget(self.play_btn)
        transport.addWidget(self.fwd_btn)
        transport.addStretch(1)

        self.interp_combo = QComboBox()
        self.interp_combo.setToolTip("Frame Interpolation: geschatte tussenbeelden (I = aan/uit)")
        for label, f in (("UIT \u2013 Native", 1), ("2\u00d7", 2), ("4\u00d7", 4), ("8\u00d7", 8)):
            self.interp_combo.addItem(label, f)
        self.interp_combo.currentIndexChanged.connect(lambda _i: self.interp_changed.emit(self.factor()))
        self.method_combo = QComboBox()
        self.method_combo.addItem("Ingebouwd", "flow")
        self.method_combo.addItem("AI (RIFE)", "rife")
        self.method_combo.currentIndexChanged.connect(lambda _i: self.method_changed.emit(self.method()))
        self.prepare_btn = QPushButton("Fragment voorbereiden")
        self.prepare_btn.setToolTip("Berekent vooraf alle tussenbeelden rond de huidige positie")
        self.prepare_btn.setVisible(False)
        self.prepare_btn.clicked.connect(self.prepare_requested.emit)
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(140)
        self.progress.setVisible(False)
        transport.addWidget(QLabel("Frame Interpolation"))
        transport.addWidget(self.interp_combo)
        transport.addWidget(self.method_combo)
        transport.addWidget(self.prepare_btn)
        transport.addWidget(self.progress)
        self.frame_label = QLabel("Frame 0 / 0")
        transport.addWidget(self.frame_label)
        outer.addLayout(transport)

        # Position scrubber.
        self.position = ScrubSlider(Qt.Horizontal)
        self.position.stepped.connect(self.step.emit)
        self.position.setMinimum(0)
        self.position.setMaximum(0)
        self.position.valueChanged.connect(self._on_slider_value)
        outer.addWidget(self.position)

        # Slow-motion speed.
        speed_row = QHBoxLayout()
        speed_title = QLabel("Slow-motion")
        speed_title.setObjectName("SectionTitle")
        self.speed_label = QLabel("0.50x")
        self.speed = QSlider(Qt.Horizontal)
        self.speed.setMinimum(10)   # 0.10x
        self.speed.setMaximum(100)  # 1.00x
        self.speed.setValue(50)
        self.speed.valueChanged.connect(self._on_speed)
        speed_row.addWidget(speed_title)
        speed_row.addWidget(self.speed, 1)
        speed_row.addWidget(self.speed_label)

        # Compare original vs in-between + slow-motion export (same row as slow-motion).
        cmp_row = speed_row
        cmp_title = QLabel("Vergelijken")
        cmp_title.setObjectName("SectionTitle")
        self.compare_combo = QComboBox()
        self.compare_combo.setToolTip("Origineel naast of over het tussenbeeld (alleen bij een tussenbeeld)")
        for label, key in (("Uit", ""), ("Naast elkaar", "side"), ("Schuif", "slider")):
            self.compare_combo.addItem(label, key)
        self.compare_split = QSlider(Qt.Horizontal)
        self.compare_split.setRange(0, 100)
        self.compare_split.setValue(50)
        self.compare_split.setToolTip("Links van de lijn: origineel, rechts: tussenbeeld")
        self.compare_split.setVisible(False)
        self.compare_combo.currentIndexChanged.connect(self._on_compare_mode)
        self.compare_split.valueChanged.connect(lambda _v: self.compare_changed.emit())
        self.export_btn = QPushButton("Slow-motion exporteren…")
        self.export_btn.setToolTip("Bewaar originelen + tussenbeelden als aparte slow-motion video met label")
        self.export_btn.clicked.connect(self.export_requested.emit)
        cmp_row.addWidget(cmp_title)
        cmp_row.addWidget(self.compare_combo)
        cmp_row.addWidget(self.compare_split, 1)
        cmp_row.addStretch(0)
        cmp_row.addWidget(self.export_btn)
        outer.addLayout(speed_row)

    # ---- signal plumbing -----------------------------------------------------
    def _on_play(self, checked: bool) -> None:
        self.play_btn.setText("\u2759\u2759 Pause" if checked else "\u25b6 Play")
        self.play_toggled.emit(checked)

    def _on_speed(self, v: int) -> None:
        speed = v / 100.0
        self.speed_label.setText(f"{speed:.2f}x")
        self.speed_changed.emit(speed)

    def _on_slider_value(self, v: int) -> None:
        # Programmatic updates block signals (set_current_frame), so every change that
        # arrives here comes from the user: drag, click, scroll wheel or arrow keys.
        self.seek.emit(v)

    def _on_compare_mode(self, _i: int) -> None:
        self.compare_split.setVisible(self.compare_mode() == "slider")
        self.compare_changed.emit()

    def compare_mode(self) -> str:
        return self.compare_combo.currentData() or ""

    def compare_split_value(self) -> float:
        return self.compare_split.value() / 100.0

    # ---- external ------------------------------------------------------------
    def set_total_frames(self, total: int) -> None:
        self.position.setMaximum(max(0, total - 1))
        self._update_label(self.position.value(), total)
        self._total = total

    def set_current_frame(self, idx: int) -> None:
        self.position.blockSignals(True)
        self.position.setValue(idx)
        self.position.blockSignals(False)
        self._update_label(idx, getattr(self, "_total", self.position.maximum() + 1))

    def factor(self) -> int:
        return int(self.interp_combo.currentData() or 1)

    def set_factor(self, f: int) -> None:
        self.interp_combo.setCurrentIndex(max(0, self.interp_combo.findData(int(f))))

    def method(self) -> str:
        return self.method_combo.currentData() or "flow"

    def set_method(self, m: str) -> None:
        self.method_combo.blockSignals(True)
        self.method_combo.setCurrentIndex(max(0, self.method_combo.findData(m)))
        self.method_combo.blockSignals(False)

    def speed_value(self) -> float:
        return self.speed.value() / 100.0

    def nudge_speed(self, delta: float) -> None:
        self.speed.setValue(self.speed.value() + int(round(delta * 100)))

    def set_playing(self, playing: bool) -> None:
        self.play_btn.blockSignals(True)
        self.play_btn.setChecked(playing)
        self.play_btn.setText("\u2759\u2759 Pause" if playing else "\u25b6 Play")
        self.play_btn.blockSignals(False)

    def _update_label(self, idx: int, total: int) -> None:
        self.frame_label.setText(f"Frame {idx + 1 if total else 0} / {total}")
