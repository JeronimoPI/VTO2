"""Instellingen > Lens: manual lens correction per camera source, with named profiles per lens.

Every change is applied to the live image straight away (and to the next recording), so the
operator sees the barrel distortion straighten out while dragging a slider.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..core import lens

NONE = "Geen correctie"
STEPS = 2000          # slider resolution


def _hint(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setObjectName("Hint")
    return lab


class LensPage(QWidget):
    values_changed = Signal(object)       # coeffs dict, or None = off (live preview)
    state_changed = Signal(dict)          # {"active": name|"", "profiles": {...}} for this source
    grid_toggled = Signal(bool)

    def __init__(self, timing=None, parent=None):
        super().__init__(parent)
        self._timing = timing             # callable -> ms per frame (or None)
        self._state = {"active": "", "profiles": {}}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        title = QLabel("LENSCORRECTIE")
        title.setObjectName("SectionTitle")
        lay.addWidget(title)
        self.source_label = QLabel("Camera: \u2014")
        self.source_label.setObjectName("lens-source")
        lay.addWidget(self.source_label)
        row = QHBoxLayout()
        self.profile_combo = QComboBox()
        self.profile_combo.setObjectName("lens-profile")
        self.profile_combo.setMinimumWidth(220)
        self.profile_combo.activated.connect(lambda _i: self.select(self.profile_combo.currentText()))
        self.new_btn = QPushButton("Nieuw profiel\u2026")
        self.delete_btn = QPushButton("Verwijderen")
        self.reset_btn = QPushButton("Alles op 0")
        self.new_btn.clicked.connect(self._ask_new)
        self.delete_btn.clicked.connect(self.delete_profile)
        self.reset_btn.clicked.connect(lambda: self._set_values(lens.coeffs({}), emit=True))
        for w in (QLabel("Profiel (lens)"), self.profile_combo, self.new_btn, self.delete_btn, self.reset_btn):
            row.addWidget(w)
        row.addStretch(1)
        lay.addLayout(row)
        form = QFormLayout()
        self.sliders, self.spins = {}, {}
        for k in lens.KEYS:
            lo, hi, dec = lens.RANGES[k]
            sl = QSlider(Qt.Horizontal)
            sl.setObjectName(f"lens-{k}-slider")
            sl.setRange(-STEPS // 2, STEPS // 2)
            sp = QDoubleSpinBox()
            sp.setObjectName(f"lens-{k}")
            sp.setRange(lo, hi)
            sp.setDecimals(dec)
            sp.setSingleStep(10 ** -dec)
            sp.setFixedWidth(110)
            sl.valueChanged.connect(lambda v, k=k: self._from_slider(k, v))
            sp.valueChanged.connect(lambda _v, k=k: self._from_spin(k))
            r = QHBoxLayout()
            r.addWidget(sl, 1)
            r.addWidget(sp)
            form.addRow(lens.NAMES[k], r)
            self.sliders[k], self.spins[k] = sl, sp
        lay.addLayout(form)
        self.grid_check = QCheckBox("Raster tonen (rechte lijnen in beeld moeten langs het raster lopen)")
        self.grid_check.setObjectName("lens-grid")
        self.grid_check.toggled.connect(self.grid_toggled.emit)
        lay.addWidget(self.grid_check)
        self.timing_label = QLabel("")
        self.timing_label.setObjectName("lens-timing")
        lay.addWidget(self.timing_label)
        lay.addWidget(_hint(
            "K1 < 0 haalt tonvormige (barrel) vertekening weg, K1 > 0 kussenvormige. K2 en K3 werken vooral in de "
            "hoeken; P1 en P2 corrigeren een scheef geplaatste lens. Elke wijziging is meteen live te zien en geldt "
            "voor het live beeld en de opnames. Na een wijziging: zet de referentiepunten opnieuw."))
        lay.addStretch(1)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._show_timing)
        self._timer.start(1000)
        self._fill()

    # ---- state ------------------------------------------------------------------
    def set_source(self, label: str, state: dict) -> None:
        self.source_label.setText(f"Camera: {label}")
        profiles = {n: lens.coeffs(v) for n, v in (state or {}).get("profiles", {}).items()
                    if isinstance(n, str) and n.strip() and n != NONE}
        active = (state or {}).get("active", "")
        self._state = {"active": active if active in profiles else "", "profiles": profiles}
        self._fill()

    def state(self) -> dict:
        return {"active": self._state["active"], "profiles": {n: dict(v) for n, v in self._state["profiles"].items()}}

    def current(self):
        a = self._state["active"]
        return dict(self._state["profiles"][a]) if a else None

    def _fill(self) -> None:
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItems([NONE] + sorted(self._state["profiles"], key=str.lower))
        self.profile_combo.setCurrentText(self._state["active"] or NONE)
        self.profile_combo.blockSignals(False)
        on = bool(self._state["active"])
        for w in list(self.sliders.values()) + list(self.spins.values()) + [self.delete_btn, self.reset_btn]:
            w.setEnabled(on)
        self._set_values(self.current() or lens.coeffs({}), emit=False)

    def _changed(self) -> None:
        self.state_changed.emit(self.state())
        self.values_changed.emit(self.current())

    def select(self, name: str) -> None:
        self._state["active"] = "" if name == NONE or name not in self._state["profiles"] else name
        self._fill()
        self._changed()

    def new_profile(self, name: str) -> bool:
        name = (name or "").strip()
        if not name or name == NONE or name in self._state["profiles"]:
            return False
        self._state["profiles"][name] = self.current() or lens.coeffs({})   # start from what is shown
        self._state["active"] = name
        self._fill()
        self._changed()
        return True

    def delete_profile(self) -> None:
        if self._state["active"]:
            del self._state["profiles"][self._state["active"]]
            self._state["active"] = ""
            self._fill()
            self._changed()

    def _ask_new(self) -> None:
        name, ok = QInputDialog.getText(self, "Nieuw lensprofiel", "Naam (bv. de lens of zoomstand):")
        if ok:
            self.new_profile(name)

    # ---- values -----------------------------------------------------------------
    def _set_values(self, values: dict, emit: bool) -> None:
        for k in lens.KEYS:
            lo, hi, _d = lens.RANGES[k]
            for w in (self.sliders[k], self.spins[k]):
                w.blockSignals(True)
            self.spins[k].setValue(values[k])
            self.sliders[k].setValue(int(round(values[k] / hi * (STEPS // 2))))
            for w in (self.sliders[k], self.spins[k]):
                w.blockSignals(False)
        if emit and self._state["active"]:
            self._state["profiles"][self._state["active"]] = lens.coeffs(values)
            self._changed()

    def values(self) -> dict:
        return {k: self.spins[k].value() for k in lens.KEYS}

    def _from_slider(self, k: str, v: int) -> None:
        hi = lens.RANGES[k][1]
        self._set_values({**self.values(), k: v / (STEPS // 2) * hi}, emit=True)

    def _from_spin(self, k: str) -> None:
        self._set_values(self.values(), emit=True)

    def _show_timing(self) -> None:
        ms = self._timing() if self._timing else None
        if self._state["active"] and ms:
            self.timing_label.setText(f"Correctie kost {ms:.1f} ms per frame (\u00e9\u00e9n bewerking, samen met de rotatie).")
        else:
            self.timing_label.setText("")
