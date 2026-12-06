"""Instellingen > Weergave: one block per line (nullijn, referentielijn, meetlijn), the general
drawing options and the magnifier."""
from __future__ import annotations

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
)

from ..core import lines

HINTS = {
    "null": "Meten en afkeuren werken ook als de lijn uit staat.",
    "reference": "De 20 cm-lijn tussen referentiepunt 3 en 4.",
    "measure": "Loopt door het meetpunt, evenwijdig aan de nullijn. Bij een overtreding altijd rood.",
}


def paint_color_btn(btn, color: str) -> None:
    c = QColor(color)
    text = "#000000" if 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue() > 150 else "#ffffff"
    btn.setText(color.upper())
    btn.setStyleSheet(f"background:{color}; color:{text}; font-weight:700;")


def _hint(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setObjectName("Hint")
    return lab


class LineStyleBox:
    """Rows for one line, added to a form. changed(style) fires on every edit."""

    def __init__(self, kind: str, form: QFormLayout, on_change):
        self.kind = kind
        self._on_change = on_change
        title = QLabel(lines.TITLES[kind])
        title.setObjectName("SectionTitle")
        form.addRow(title)
        self.visible = QCheckBox("Tonen")
        self.visible.setObjectName(f"{kind}-visible")
        self.color_btn = QPushButton()
        self.color_btn.setObjectName(f"{kind}-color")
        self.color_btn.clicked.connect(self._pick)
        self.width = QDoubleSpinBox()
        self.width.setObjectName(f"{kind}-width")
        self.width.setRange(lines.MIN_WIDTH, lines.MAX_WIDTH)
        self.width.setSingleStep(0.5)
        self.width.setDecimals(1)
        self.width.setSuffix(" px")
        self.style = QComboBox()
        self.style.setObjectName(f"{kind}-style")
        for key in lines.STYLES:
            self.style.addItem(lines.STYLE_NAMES[key], key)
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setObjectName(f"{kind}-opacity")
        self.opacity.setRange(0, 100)
        self.opacity_label = QLabel("100 %")
        op = QHBoxLayout()
        op.addWidget(self.opacity, 1)
        op.addWidget(self.opacity_label)
        form.addRow("", self.visible)
        form.addRow("Kleur", self.color_btn)
        form.addRow("Lijndikte", self.width)
        form.addRow("Lijnstijl", self.style)
        form.addRow("Zichtbaarheid", op)
        form.addRow("", _hint(HINTS[kind]))
        self._color = lines.LINE_DEFAULTS[kind]["color"]
        self.set(lines.LINE_DEFAULTS[kind])
        self.visible.toggled.connect(lambda _v: self._emit())
        self.width.valueChanged.connect(lambda _v: self._emit())
        self.style.currentIndexChanged.connect(lambda _i: self._emit())
        self.opacity.valueChanged.connect(lambda v: (self.opacity_label.setText(f"{v} %"), self._emit()))

    def _pick(self) -> None:
        c = QColorDialog.getColor(QColor(self._color), self.color_btn.window(), "Kleur " + lines.TITLES[self.kind].lower())
        if c.isValid():
            self._color = c.name()
            paint_color_btn(self.color_btn, self._color)
            self._emit()

    def _emit(self) -> None:
        self._on_change(self.kind, self.get())

    def get(self) -> dict:
        return {"visible": self.visible.isChecked(), "color": self._color, "width": round(self.width.value(), 1),
                "style": self.style.currentData(), "opacity": self.opacity.value() / 100.0}

    def set(self, style: dict) -> None:
        st = lines.line_style(self.kind, style)
        widgets = (self.visible, self.width, self.style, self.opacity)
        for w in widgets:
            w.blockSignals(True)
        self.visible.setChecked(st["visible"])
        self.width.setValue(st["width"])
        self.style.setCurrentIndex(max(0, self.style.findData(st["style"])))
        self.opacity.setValue(int(round(st["opacity"] * 100)))
        for w in widgets:
            w.blockSignals(False)
        self.opacity_label.setText(f"{self.opacity.value()} %")
        self._color = st["color"]
        paint_color_btn(self.color_btn, self._color)


class LookSettings(QObject):
    """Lines, drawing options and magnifier (inside the Weergave tab)."""

    line_style_changed = Signal(str, dict)   # kind, style
    render_changed = Signal(dict)
    magnifier_changed = Signal(dict)

    def __init__(self, form: QFormLayout, parent=None):
        super().__init__(parent)
        title = QLabel("LIJNEN \u00b7 ALGEMEEN")
        title.setObjectName("SectionTitle")
        form.addRow(title)
        self.antialias = QCheckBox("Anti-aliasing (gladde schuine lijnen en tekst)")
        self.subpixel = QCheckBox("Subpixel rendering (lijnen op kommagetallen in plaats van hele pixels)")
        self.zoom_mode = QComboBox()
        self.zoom_mode.addItem("Vast (zelfde dikte bij elke zoom)", False)
        self.zoom_mode.addItem("Schaalbaar (dikker bij inzoomen)", True)
        self.hw_accel = QCheckBox("Hardwareversnelling (geldt na herstart)")
        self.hw_note = _hint("")
        for w, name in ((self.antialias, "antialias"), (self.subpixel, "subpixel"), (self.hw_accel, "hw-accel")):
            w.setObjectName(f"render-{name}")
            form.addRow("", w)
        self.zoom_mode.setObjectName("render-zoom")
        form.addRow("Lijndikte bij zoom", self.zoom_mode)
        form.addRow("", self.hw_note)
        form.addRow("", _hint("Alleen het tekenen verandert: meetwaarden, kalibratie en het videobeeld zelf niet."))
        self.boxes = {k: LineStyleBox(k, form, self.line_style_changed.emit) for k in lines.KINDS}
        title = QLabel("VERGROOTGLAS")
        title.setObjectName("SectionTitle")
        form.addRow(title)
        self.mag_on = QCheckBox("Vergrootglas bij de muis (en bij Alt + pijltjes)")
        self.mag_on.setObjectName("magnifier-on")
        self.mag_factor = QComboBox()
        self.mag_factor.setObjectName("magnifier-factor")
        for f in (2, 4, 8):
            self.mag_factor.addItem(f"{f}\u00d7", f)
        form.addRow("", self.mag_on)
        form.addRow("Vergroting", self.mag_factor)
        form.addRow("", _hint("Alleen op het scherm; nooit in opnames, foto's of exports."))
        self.set_render(lines.RENDER_DEFAULTS, True)
        self.set_magnifier({})
        for w in (self.antialias, self.subpixel, self.hw_accel):
            w.toggled.connect(lambda _v: self.render_changed.emit(self.render()))
        self.zoom_mode.currentIndexChanged.connect(lambda _i: self.render_changed.emit(self.render()))
        self.mag_on.toggled.connect(lambda _v: self.magnifier_changed.emit(self.magnifier()))
        self.mag_factor.currentIndexChanged.connect(lambda _i: self.magnifier_changed.emit(self.magnifier()))

    def render(self) -> dict:
        return {"antialias": self.antialias.isChecked(), "subpixel": self.subpixel.isChecked(),
                "scale_with_zoom": bool(self.zoom_mode.currentData()), "hw_accel": self.hw_accel.isChecked()}

    def set_render(self, opts: dict, hw_active: bool, hw_supported: bool = True) -> None:
        o = lines.render_opts(opts)
        widgets = (self.antialias, self.subpixel, self.zoom_mode, self.hw_accel)
        for w in widgets:
            w.blockSignals(True)
        self.antialias.setChecked(o["antialias"])
        self.subpixel.setChecked(o["subpixel"])
        self.zoom_mode.setCurrentIndex(1 if o["scale_with_zoom"] else 0)
        self.hw_accel.setChecked(o["hw_accel"])
        for w in widgets:
            w.blockSignals(False)
        self.set_hw_status(o["hw_accel"], hw_active, hw_supported)

    def set_hw_status(self, wanted: bool, active: bool, supported: bool) -> None:
        if not supported:
            text = "Niet ondersteund op deze computer: VTO tekent normaal (zonder hardwareversnelling)."
        elif active:
            text = "Actief: het beeld wordt via de grafische kaart getekend."
        else:
            text = "Uit: VTO tekent normaal." if not wanted else "Wordt actief na herstart van VTO."
        self.hw_note.setText(text)
        self.hw_note.setProperty("warn", not supported)
        self.hw_note.style().unpolish(self.hw_note)
        self.hw_note.style().polish(self.hw_note)

    def magnifier(self) -> dict:
        return {"enabled": self.mag_on.isChecked(), "factor": int(self.mag_factor.currentData())}

    def set_magnifier(self, mag: dict) -> None:
        m = {"enabled": True, "factor": 4, **(mag or {})}
        for w in (self.mag_on, self.mag_factor):
            w.blockSignals(True)
        self.mag_on.setChecked(bool(m["enabled"]))
        self.mag_factor.setCurrentIndex(max(0, self.mag_factor.findData(int(m["factor"]))))
        for w in (self.mag_on, self.mag_factor):
            w.blockSignals(False)
