"""Review transport: play/pause, frame stepping, slow-motion speed and a position slider.

Pure UI; MainWindow owns the playback timer and the loaded clip frames and reacts to
these signals (and to the Stream Deck jog wheel, which maps to step()).
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
)


class ReviewControls(QFrame):
    play_toggled = Signal(bool)
    step = Signal(int)            # -1 back, +1 forward
    speed_changed = Signal(float)  # 0.1 .. 1.0
    seek = Signal(int)             # absolute frame index

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 10, 14, 12)
        outer.setSpacing(8)

        title = QLabel("REVIEW")
        title.setObjectName("SectionTitle")
        outer.addWidget(title)

        transport = QHBoxLayout()
        transport.setSpacing(8)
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

        self.frame_label = QLabel("Frame 0 / 0")
        transport.addWidget(self.frame_label)
        outer.addLayout(transport)

        # Position scrubber.
        self.position = QSlider(Qt.Horizontal)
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
