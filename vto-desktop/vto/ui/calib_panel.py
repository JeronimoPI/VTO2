"""Guided calibration panel (floating, next to the live image) and the Kalibratie settings tab."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QWidget)

from ..core import calib

STEPS = [("zero", "ends"), ("zero", "centre"), ("zero", "mid"), ("ref", "ends"), ("ref", "centre"),
         ("ref", "mid"), ("result", "")]
NAMES = {"zero": "Nullijn", "ref": "Referentielijn"}
P = {"zero": "N", "ref": "R"}
TEXT = {
    "ends": "Klik {p}1 op het ene uiteinde van de {n}, daarna {p}5 op het andere uiteinde. "
            "Sleep een punt om het te verplaatsen.",
    "centre": "{p}3 staat op de rechte lijn {p}1\u2013{p}5. Sleep {p}3 naar de echte {n} in het beeld "
              "(de gebogen hulplijn volgt). Klik dan 'Volgende'.",
    "mid": "{p}2 en {p}4 zijn op de hulplijn gezet. Zet ze elk precies op de {n} "
           "(kies het punt hieronder; Alt + pijltjes = fijn). Klik 'Volgende' om de {n} te bevestigen.",
    "result": "Beide lijnen bevestigd. De lenscorrectie is berekend uit alle tien punten samen.",
}


def quality_lines(res: dict, mm_per_px: Optional[float]) -> list:
    """Readable quality report; millimetres only with a validated measuring geometry."""
    def px(v):
        return f"{v:.2f} px" + (f" (\u2248 {v * mm_per_px:.1f} mm)" if mm_per_px else "")
    return [
        f"Nullijn afwijking: {px(res['zero_before'])} \u2192 {px(res['zero_after'])}",
        f"Referentielijn afwijking: {px(res['ref_before'])} \u2192 {px(res['ref_after'])}",
        f"Gecombineerd RMS: {px(res['rms_after'])}   maximum: {px(res['max_after'])}",
        f"Vervorming: {res['kind']}   K1 = {res['k1']:+.4f}   K2 = {res['k2']:+.4f}",
        f"Betrouwbaarheid: {res['confidence']} (\u03c3 K1 = {res['sigma_k1']:.4f})",
        f"Gevalideerd gebied: {res['region_pct']:.0f} % van het beeld (rond de tien punten)",
        f"Optische kalibratie: {res['status']}" + ("" if not res.get("reasons") else " \u2013 " + "; ".join(res["reasons"])),
        "Let op: een kleine afwijking op deze tien punten bewijst nog niet de meetnauwkeurigheid overal.",
    ]


class CalibPanel(QDialog):
    applied = Signal(dict)         # {"zero": {...}, "ref": {...}, **solve result}
    cancelled = Signal()

    def __init__(self, view, size_fn, prior_fn=None, parent=None):
        super().__init__(parent, Qt.Tool)
        self.setWindowTitle("Kalibratie: nullijn en referentielijn")
        self.setObjectName("calib-panel")
        self.view, self._size, self._prior = view, size_fn, prior_fn or (lambda: None)
        self.step = 0
        self.result = None
        lay = QVBoxLayout(self)
        self.title = QLabel()
        self.title.setObjectName("SectionTitle")
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setMinimumWidth(360)
        lay.addWidget(self.title)
        lay.addWidget(self.info)
        row = QHBoxLayout()
        row.addWidget(QLabel("Punt:"))
        self.point = QComboBox()
        self.point.setObjectName("calib-point")
        self.point.activated.connect(self._pick_point)
        row.addWidget(self.point, 1)
        self.step_px = QComboBox()
        self.step_px.addItems(["1 px", "0,25 px"])
        self.step_px.setToolTip("Stap van Alt + pijltjes")
        row.addWidget(self.step_px)
        lay.addLayout(row)
        g = QGridLayout()
        self.buttons = {}
        for i, (key, text) in enumerate([("undo", "Ongedaan maken"), ("redo", "Opnieuw"), ("reset_point", "Punt herstellen"),
                                         ("reset_line", "Lijn herstellen"), ("reset_all", "Alles herstellen"),
                                         ("prev", "\u25c0 Vorige stap"), ("next", "Volgende \u25b6"),
                                         ("cancel", "Annuleren"), ("apply", "Toepassen")]):
            b = QPushButton(text)
            b.setObjectName(f"calib-{key}")
            b.clicked.connect(getattr(self, f"_on_{key}"))
            g.addWidget(b, i // 3, i % 3)
            self.buttons[key] = b
        self.buttons["apply"].setObjectName("Primary")
        lay.addLayout(g)
        self.quality = QLabel()
        self.quality.setObjectName("calib-quality")
        self.quality.setWordWrap(True)
        lay.addWidget(self.quality)
        view.calib_changed.connect(self.refresh)

    # ---- state ---------------------------------------------------------------------------
    def start(self, zero=None, ref=None) -> None:
        self.view.begin_calibration(zero, ref)
        lines = self.view.calib_lines()
        self.step = 0
        if lines["zero"].complete():
            self.step = 6 if lines["ref"].complete() else 3           # re-edit: all points already there
        self._goto(self.step)

    def _goto(self, step: int) -> None:
        self.step = max(0, min(len(STEPS) - 1, step))
        line, part = STEPS[self.step]
        if line in ("zero", "ref"):
            lc = self.view.calib_lines()[line]
            sel = {"ends": lc.next_index() if lc.next_index() in (1, 5) else 1, "centre": 3, "mid": 2}[part]
            self.view.calib_select(line, sel)
        if line == "result":
            self._compute()
        self.refresh()

    def _compute(self) -> None:
        lines = self.view.calib_lines()
        w, h = self._size()
        self.result = calib.solve(lines["zero"].points, lines["ref"].points, w, h, self._prior())
        self.result.update(zero=lines["zero"].to_dict(), ref=lines["ref"].to_dict())

    def refresh(self) -> None:
        if not self.view.calibrating():
            return
        line, part = STEPS[self.step]
        lines = self.view.calib_lines()
        if line == "result":
            self._compute()                      # points edited on the result step: always current
            self.title.setText("Stap 7 van 7 \u2013 Resultaat")
            self.info.setText(TEXT["result"])
        else:
            self.title.setText(f"Stap {self.step + 1} van 7 \u2013 {NAMES[line]} ({P[line]}1\u2013{P[line]}5)")
            self.info.setText(TEXT[part].format(p=P[line], n=NAMES[line].lower()))
        act, sel = self.view.calib_active()
        self.point.clear()
        for name in ("zero", "ref"):
            for i in sorted(lines[name].points):
                self.point.addItem(f"{P[name]}{i}", (name, i))
        j = self.point.findData((act, sel))
        self.point.setCurrentIndex(max(0, j))
        lc = lines[line] if line != "result" else None
        self.buttons["next"].setEnabled(lc is not None and (part != "ends" or (1 in lc.points and 5 in lc.points)))
        self.buttons["prev"].setEnabled(self.step > 0)
        self.buttons["undo"].setEnabled(bool(self.view._undo))
        self.buttons["redo"].setEnabled(bool(self.view._redo))
        ok = line == "result" and self.result is not None and calib.usable(self.result)
        self.buttons["apply"].setEnabled(ok)
        if line == "result" and self.result:
            txt = quality_lines(self.result, None)
            if not calib.usable(self.result):
                txt.append("Onvoldoende voor een betrouwbare correctie: zet de punten verder uit elkaar over "
                           "het hele beeld, of gebruik een geavanceerde optische kalibratie / bestaand profiel.")
            self.quality.setText("\n".join(txt))
        else:
            self.quality.setText("")
        self.adjustSize()

    # ---- buttons ---------------------------------------------------------------------------
    def _pick_point(self, i: int) -> None:
        data = self.point.itemData(i)
        if data:
            self.view.calib_select(*data)

    def nudge(self, dx: int, dy: int) -> bool:
        f = 1.0 if self.step_px.currentIndex() == 0 else 0.25
        return self.view.calib_nudge(dx * f, dy * f)

    def _on_undo(self):
        self.view.calib_undo()

    def _on_redo(self):
        self.view.calib_redo()

    def _on_reset_point(self):
        self.view.calib_reset_point()

    def _on_reset_line(self):
        self.view.calib_reset_line()
        self._goto(0 if self.view.calib_active()[0] == "zero" else 3)

    def _on_reset_all(self):
        self.view.calib_reset_all()
        self.result = None
        self._goto(0)

    def _on_prev(self):
        self._goto(self.step - 1)

    def _on_next(self):
        line, part = STEPS[self.step]
        if part == "centre":
            self.view.calib_confirm_centre()
        self._goto(self.step + 1)

    def _on_cancel(self):
        self.view.end_calibration()
        self.hide()
        self.cancelled.emit()

    def _on_apply(self):
        self._compute()
        if self.result and calib.usable(self.result):
            res = dict(self.result)
            self.view.end_calibration()
            self.hide()
            self.applied.emit(res)

    def closeEvent(self, event) -> None:
        if self.view.calibrating():
            self._on_cancel()
        super().closeEvent(event)


class CalibPage(QWidget):
    """Instellingen > Kalibratie: status of this camera's calibration and its quality."""
    start_requested = Signal()
    remove_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        hint = QLabel("De lenscorrectie wordt berekend uit 5 punten op de nullijn en 5 op de referentielijn "
                      "(beide recht in werkelijkheid). Ze geldt voor het hele beeld: live, opnames, overlays, "
                      "meten en automatische detectie. Per camera bewaard.")
        hint.setWordWrap(True)
        hint.setObjectName("Hint")
        lay.addWidget(hint)
        self.source = QLabel()
        self.source.setObjectName("Readout")
        lay.addWidget(self.source)
        self.status = QLabel()
        self.status.setObjectName("calib-status")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        row = QHBoxLayout()
        self.start_btn = QPushButton("Kalibratie starten")
        self.start_btn.setObjectName("calib-start")
        self.start_btn.clicked.connect(self.start_requested.emit)
        self.remove_btn = QPushButton("Kalibratie verwijderen")
        self.remove_btn.setObjectName("calib-remove")
        self.remove_btn.clicked.connect(self.remove_requested.emit)
        row.addWidget(self.start_btn)
        row.addWidget(self.remove_btn)
        row.addStretch(1)
        lay.addLayout(row)
        self.timing = QLabel()
        self.timing.setObjectName("Hint")
        lay.addWidget(self.timing)
        lay.addStretch(1)

    def show_state(self, source: str, cal: Optional[dict], perspective_ok: bool, mm_per_px: Optional[float],
                   ms: Optional[float] = None) -> None:
        self.source.setText(source)
        self.remove_btn.setEnabled(bool(cal))
        lines = [f"Perspectief (4 buitenste punten): {'gevalideerd' if perspective_ok else 'niet gevalideerd'}"]
        if cal:
            lines = [f"Kalibratieversie {cal.get('version', '?')} van {cal.get('created', '?')}"] + \
                quality_lines(cal, mm_per_px if perspective_ok else None) + lines
        else:
            lines = ["Geen optische kalibratie: het beeld wordt niet gecorrigeerd."] + lines
        self.status.setText("\n".join(lines))
        self.timing.setText(f"Correctie kost nu {ms:.1f} ms per getoond beeld." if ms else "")
