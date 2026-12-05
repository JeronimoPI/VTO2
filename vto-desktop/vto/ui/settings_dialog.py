"""The 'Instellingen' window: tab 'Netwerk & bron' and tab 'Shortcuts'.

The first tab groups two things the user configures before starting:
  * Network card  - which adapter to use for NDI discovery (default: automatic).
  * Source (feed) - capture device, RTSP stream, or NDI, with the NDI source list
                    and a 'Vernieuwen' (refresh) button.

The dialog only holds widgets and emits signals; MainWindow owns the NDI scan thread
and the capture lifecycle, reading values from here.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..system.network import list_network_adapters
from ..video.sources import DEFAULT_MODE, FORMATS, FRAME_RATES, MAX_FPS_CHOICES, RESOLUTIONS, clip_memory_gb
from . import shortcuts

MEASURE_LINE = {"color": "#00e0a4", "opacity": 1.0}


def measure_style(style) -> dict:
    s = {**MEASURE_LINE, **(style or {})}
    s["opacity"] = min(1.0, max(0.0, float(s["opacity"])))
    return s


def _paint_color_btn(btn, color: str) -> None:
    from PySide6.QtGui import QColor

    c = QColor(color)
    text = "#000000" if 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue() > 150 else "#ffffff"
    btn.setText(color.upper())
    btn.setStyleSheet(f"background:{color}; color:{text}; font-weight:700;")


INTERP_DEFAULTS = {"enabled": False, "factor": 2, "method": "flow", "accel": "auto", "cache_mb": 1024,
                   "radius": 8, "fragment_s": 0.5, "show_info": True}


def _shortcut_table(rows) -> QTableWidget:
    table = QTableWidget(len(rows), 3)
    table.setHorizontalHeaderLabels(["Toets / muis", "Functie", "Waar"])
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionMode(QAbstractItemView.NoSelection)
    table.setFocusPolicy(Qt.NoFocus)
    for r, (key, text, where) in enumerate(rows):
        for c, v in enumerate((key, text, where)):
            item = QTableWidgetItem(v)
            if c == 0:
                f = QFont(item.font())
                f.setBold(True)
                item.setFont(f)
            table.setItem(r, c, item)
    head = table.horizontalHeader()
    head.setSectionResizeMode(0, QHeaderView.ResizeToContents)
    head.setSectionResizeMode(1, QHeaderView.Stretch)
    head.setSectionResizeMode(2, QHeaderView.ResizeToContents)
    return table


class SettingsDialog(QDialog):
    refresh_ndi = Signal()
    source_changed = Signal()
    clip_changed = Signal(float, float)     # pre, post seconds
    max_fps_changed = Signal(int)
    theme_changed = Signal(str)
    null_line_changed = Signal(dict)
    measure_line_changed = Signal(dict)
    shortcuts_changed = Signal(dict)       # {action: key} that differ from the defaults
    interp_changed = Signal()
    _bench_done = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Instellingen")
        self.setMinimumWidth(780)                # all 5 tabs visible, no scroll arrows

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(16)
        self.tabs.addTab(page, "Netwerk && bron")
        self.tabs.addTab(self._recording_page(), "Opname")
        self.tabs.addTab(self._interp_page(), "Frame Interpolation")
        self.tabs.addTab(self._look_page(), "Weergave")
        self.tabs.addTab(self._shortcuts_page(), "Shortcuts")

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
        hint.setObjectName("Hint")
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

        self.cap_res = QComboBox()
        for w, h in RESOLUTIONS:
            self.cap_res.addItem(f"{w} \u00d7 {h}", f"{w}x{h}")
        self.cap_fps = QComboBox()
        for f in FRAME_RATES:
            self.cap_fps.addItem(f"{f} fps", f)
        self.cap_fmt = QComboBox()
        for code, label in FORMATS:
            self.cap_fmt.addItem(label, code)
        self.cap_mem = QLabel("")
        self.cap_mem.setWordWrap(True)
        self.cap_mem.setObjectName("Hint")
        self.cap_mem.setMinimumHeight(self.cap_mem.fontMetrics().lineSpacing() * 4 + 6)   # 3-4 lines, never overlapping
        for w in (self.cap_res, self.cap_fps, self.cap_fmt):
            w.currentIndexChanged.connect(self._on_mode_changed)
        src_form.addRow("Resolutie", self.cap_res)
        src_form.addRow("Beeldsnelheid", self.cap_fps)
        src_form.addRow("Formaat", self.cap_fmt)
        src_form.addRow("", self.cap_mem)
        self._src_form = src_form
        self._clip_seconds = 8.0
        self._pre_seconds = 3.0
        self.set_capture_mode(DEFAULT_MODE)

        self.rtsp_url = QLineEdit()
        self.rtsp_url.setPlaceholderText("rtsp://192.168.0.222:554/stream/main")
        self.rtsp_url.setToolTip("Het volledige adres zoals in VLC, met rtsp:// ervoor.\n"
                                 "Met login: rtsp://gebruiker:wachtwoord@192.168.0.222:554/pad")
        self.rtsp_url.editingFinished.connect(self._normalize_rtsp)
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

        self.ndi_ip = QLineEdit()
        self.ndi_ip.setPlaceholderText("optioneel, bv. 192.168.0.222")
        self.ndi_ip.setToolTip("Vul het IP-adres van de NDI-camera in als VTO ze niet vanzelf vindt.\n"
                               "VTO vraagt de camera dan rechtstreeks. Meerdere adressen: scheid met komma's.")
        self.ndi_ip.editingFinished.connect(self.source_changed.emit)
        src_form.addRow("NDI-camera IP", self.ndi_ip)

        self.mirror = QCheckBox("Beeld spiegelen (links \u2194 rechts)")
        self.mirror.setToolTip("Spiegelt het live beeld, de opname en de metingen. "
                               "Zet de referentie opnieuw na het wijzigen.")
        self.mirror.toggled.connect(lambda _c: self.source_changed.emit())
        src_form.addRow("Spiegelen", self.mirror)

        outer.addWidget(src_box)
        outer.addStretch(1)

        # ---- Close -----------------------------------------------------------
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.close_btn = QPushButton("Sluiten")
        self.close_btn.clicked.connect(self.accept)
        btn_row.addWidget(self.close_btn)
        root.addLayout(btn_row)

        self._on_type(self.source_type.currentIndex())

    # ---- capture mode ------------------------------------------------------
    def capture_mode(self) -> dict:
        w, h = (int(v) for v in self.cap_res.currentData().split("x"))
        return {"width": w, "height": h, "fps": self.cap_fps.currentData(), "fourcc": self.cap_fmt.currentData()}

    def set_capture_mode(self, mode: dict) -> None:
        mode = {**DEFAULT_MODE, **{k: mode[k] for k in DEFAULT_MODE if k in mode}}
        for combo, value in ((self.cap_res, f"{int(mode['width'])}x{int(mode['height'])}"),
                             (self.cap_fps, int(mode["fps"])), (self.cap_fmt, mode["fourcc"])):
            i = combo.findData(value)
            combo.blockSignals(True)
            combo.setCurrentIndex(max(0, i))
            combo.blockSignals(False)
        self._update_memory()

    # ---- Opname -------------------------------------------------------------------
    def _recording_page(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(12, 12, 12, 12)
        self.pre_spin, self.post_spin = QDoubleSpinBox(), QDoubleSpinBox()
        for sp, lo in ((self.pre_spin, 0.0), (self.post_spin, 1.0)):
            sp.setRange(lo, 5.0)
            sp.setSingleStep(0.5)
            sp.setDecimals(1)
            sp.setSuffix(" s")
            sp.valueChanged.connect(self._on_clip_spin)
        form.addRow("Vóór het drukken", self.pre_spin)
        form.addRow("Na het drukken", self.post_spin)
        hint = QLabel("De opname bevat dit stuk vóór en na het indrukken van de opnameknop.")
        hint.setWordWrap(True)
        hint.setObjectName("Hint")
        form.addRow("", hint)
        self.max_fps_combo = QComboBox()
        for f in MAX_FPS_CHOICES:
            self.max_fps_combo.addItem(f"{f} fps", f)
        self.max_fps_combo.setCurrentIndex(self.max_fps_combo.count() - 1)
        self.max_fps_combo.currentIndexChanged.connect(
            lambda _i: self.max_fps_changed.emit(int(self.max_fps_combo.currentData())))
        form.addRow("Maximale beeldsnelheid", self.max_fps_combo)
        fps_hint = QLabel("Lager = minder belasting, zodat een tragere pc vloeiend blijft. "
                          "Geldt voor elke bron; een camera wordt om maximaal deze snelheid gevraagd.")
        fps_hint.setWordWrap(True)
        fps_hint.setObjectName("Hint")
        form.addRow("", fps_hint)
        return page

    # ---- Weergave -----------------------------------------------------------------
    def _look_page(self) -> QWidget:
        from .style import THEME_CHOICES

        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(12, 12, 12, 12)
        self.theme_combo = QComboBox()
        for label, key in THEME_CHOICES:
            self.theme_combo.addItem(label, key)
        self.theme_combo.currentIndexChanged.connect(lambda _i: self.theme_changed.emit(self.theme()))
        form.addRow("Uitstraling", self.theme_combo)
        hint = QLabel("Donker voor binnen en in de avond, Licht voor fel daglicht. Geldt direct voor alle "
                      "vensters, ook het Volgorde-scherm. Het videobeeld zelf verandert niet.")
        hint.setWordWrap(True)
        hint.setObjectName("Hint")
        form.addRow("", hint)
        title = QLabel("NULLIJN")
        title.setObjectName("SectionTitle")
        form.addRow(title)
        self.nl_visible = QCheckBox("Nullijn tonen (beeld en opgeslagen clip)")
        self.nl_visible.setChecked(True)
        self.nl_color_btn = QPushButton()
        self.nl_color_btn.setToolTip("Kleur van de nullijn")
        self.nl_color_btn.clicked.connect(self._pick_null_color)
        self.nl_opacity = QSlider(Qt.Horizontal)
        self.nl_opacity.setRange(0, 100)
        self.nl_opacity.setValue(100)
        self.nl_opacity_label = QLabel("100 %")
        op_row = QHBoxLayout()
        op_row.addWidget(self.nl_opacity, 1)
        op_row.addWidget(self.nl_opacity_label)
        self._nl_color = "#ff2d2d"
        self._paint_null_color()
        self.nl_visible.toggled.connect(lambda _v: self._emit_null_line())
        self.nl_opacity.valueChanged.connect(lambda v: (self.nl_opacity_label.setText(f"{v} %"), self._emit_null_line()))
        form.addRow("", self.nl_visible)
        form.addRow("Kleur", self.nl_color_btn)
        form.addRow("Zichtbaarheid", op_row)
        nl_hint = QLabel("De nullijn is altijd 1 pixel dik. Meten en afkeuren werken ook als de lijn uit staat.")
        nl_hint.setWordWrap(True)
        nl_hint.setObjectName("Hint")
        form.addRow("", nl_hint)
        title = QLabel("MEETLIJN")
        title.setObjectName("SectionTitle")
        form.addRow(title)
        self.ml_color_btn = QPushButton()
        self.ml_color_btn.setToolTip("Kleur van de meetlijn (een overtreding blijft rood)")
        self.ml_color_btn.clicked.connect(self._pick_measure_color)
        self.ml_opacity = QSlider(Qt.Horizontal)
        self.ml_opacity.setRange(0, 100)
        self.ml_opacity.setValue(100)
        self.ml_opacity_label = QLabel("100 %")
        ml_row = QHBoxLayout()
        ml_row.addWidget(self.ml_opacity, 1)
        ml_row.addWidget(self.ml_opacity_label)
        self._ml_color = MEASURE_LINE["color"]
        _paint_color_btn(self.ml_color_btn, self._ml_color)
        self.ml_opacity.valueChanged.connect(
            lambda v: (self.ml_opacity_label.setText(f"{v} %"), self.measure_line_changed.emit(self.measure_line())))
        form.addRow("Kleur", self.ml_color_btn)
        form.addRow("Zichtbaarheid", ml_row)
        ml_hint = QLabel("De meetlijn loopt door het meetpunt, evenwijdig aan de nullijn, en is altijd 1 pixel dik. "
                         "Bij een overtreding is de lijn rood.")
        ml_hint.setWordWrap(True)
        ml_hint.setObjectName("Hint")
        form.addRow("", ml_hint)
        return page

    def _pick_measure_color(self) -> None:
        from PySide6.QtGui import QColor
        from PySide6.QtWidgets import QColorDialog

        c = QColorDialog.getColor(QColor(self._ml_color), self, "Kleur meetlijn")
        if c.isValid():
            self.set_measure_line({**self.measure_line(), "color": c.name()})
            self.measure_line_changed.emit(self.measure_line())

    def measure_line(self) -> dict:
        return {"color": self._ml_color, "opacity": self.ml_opacity.value() / 100.0}

    def set_measure_line(self, style: dict) -> None:
        st = measure_style(style)
        self.ml_opacity.blockSignals(True)
        self.ml_opacity.setValue(int(round(st["opacity"] * 100)))
        self.ml_opacity.blockSignals(False)
        self.ml_opacity_label.setText(f"{self.ml_opacity.value()} %")
        self._ml_color = st["color"]
        _paint_color_btn(self.ml_color_btn, self._ml_color)

    # ---- Shortcuts (every key can be changed by the operator) -------------------------
    def _shortcuts_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 12, 12, 12)
        lab = QLabel("TOETSENBORD  \u00b7  klik op een toets en druk de nieuwe toets(combinatie)")
        lab.setObjectName("SectionTitle")
        lay.addWidget(lab)
        self.keys_table = _shortcut_table([(QKeySequence(k).toString(QKeySequence.NativeText) or k, d, w)
                                           for k, _a, d, w in shortcuts.KEYS])
        self.keys_table.setObjectName("shortcuts-keys")
        self.keys_table.verticalHeader().setDefaultSectionSize(34)
        self.keys_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.keys_table.setColumnWidth(0, 190)
        self._key_edits = {}
        for r, (_k, action, _d, _w) in enumerate(shortcuts.KEYS):
            if not action:
                continue
            ed = QKeySequenceEdit()
            ed.setMaximumSequenceLength(1)
            ed.setClearButtonEnabled(True)
            ed.setObjectName(f"shortcut-{action}")
            ed.keySequenceChanged.connect(lambda _seq, a=action: self._on_key_edited(a))
            self.keys_table.setCellWidget(r, 0, ed)
            self._key_edits[action] = ed
        lay.addWidget(self.keys_table, len(shortcuts.KEYS))
        row = QHBoxLayout()
        self.keys_hint = QLabel("")
        self.keys_hint.setObjectName("Hint")
        self.keys_hint.setWordWrap(True)
        self.keys_reset_btn = QPushButton("Standaard herstellen")
        self.keys_reset_btn.setObjectName("shortcuts-reset")
        self.keys_reset_btn.clicked.connect(self._reset_keys)
        row.addWidget(self.keys_hint, 1)
        row.addWidget(self.keys_reset_btn)
        lay.addLayout(row)
        lab = QLabel("MUIS")
        lab.setObjectName("SectionTitle")
        lay.addWidget(lab)
        mouse = _shortcut_table(shortcuts.MOUSE)
        mouse.setObjectName("shortcuts-mouse")
        lay.addWidget(mouse, len(shortcuts.MOUSE))
        note = QLabel("Toetsen werken niet terwijl je in een tekstveld typt (bv. de atleetnaam). "
                      "Wis een toets met \u2715 om de functie zonder toets te laten.")
        note.setObjectName("Hint")
        note.setWordWrap(True)
        lay.addWidget(note)
        self._keys = dict(shortcuts.DEFAULTS)
        self.set_shortcuts({})
        return page

    def _show_key(self, action: str) -> None:
        key = self._keys.get(action, "")
        ed = self._key_edits[action]
        ed.blockSignals(True)
        ed.setKeySequence(QKeySequence(key))
        ed.blockSignals(False)
        r = [a for _k, a, _d, _w in shortcuts.KEYS].index(action)
        self.keys_table.item(r, 0).setText(QKeySequence(key).toString(QKeySequence.NativeText) if key else "\u2014")

    def set_shortcuts(self, custom: dict) -> None:
        self._keys = shortcuts.effective(custom)
        for action in self._key_edits:
            self._show_key(action)
        self._key_hint("")

    def shortcut_keys(self) -> dict:
        return dict(self._keys)

    def custom_shortcuts(self) -> dict:
        return {a: k for a, k in self._keys.items() if shortcuts.normal(k) != shortcuts.normal(shortcuts.DEFAULTS[a])}

    def _key_hint(self, text: str, warn: bool = False) -> None:
        self.keys_hint.setText(text)
        self.keys_hint.setProperty("warn", warn)
        self.keys_hint.style().unpolish(self.keys_hint)
        self.keys_hint.style().polish(self.keys_hint)

    def _on_key_edited(self, action: str) -> None:
        new = shortcuts.normal(self._key_edits[action].keySequence().toString())
        desc = {a: d for _k, a, d, _w in shortcuts.KEYS}
        taken = [a for a, k in self._keys.items() if a != action and k and shortcuts.normal(k) == new]
        if new and taken:
            self._show_key(action)                       # keep the old key
            native = QKeySequence(new).toString(QKeySequence.NativeText)
            self._key_hint(f"{native} wordt al gebruikt voor \u2018{desc[taken[0]]}\u2019. Kies een andere toets.", True)
            return
        self._keys[action] = new
        self._show_key(action)
        self._key_hint(f"\u2018{desc[action]}\u2019: " + (QKeySequence(new).toString(QKeySequence.NativeText)
                                                       if new else "geen toets") + " (opgeslagen)")
        self.shortcuts_changed.emit(self.custom_shortcuts())

    def _reset_keys(self) -> None:
        self.set_shortcuts({})
        self._key_hint("Alle toetsen terug naar de standaard.")
        self.shortcuts_changed.emit({})

    def _paint_null_color(self) -> None:
        _paint_color_btn(self.nl_color_btn, self._nl_color)

    def _pick_null_color(self) -> None:
        from PySide6.QtGui import QColor
        from PySide6.QtWidgets import QColorDialog

        c = QColorDialog.getColor(QColor(self._nl_color), self, "Kleur nullijn")
        if c.isValid():
            self.set_null_line({**self.null_line(), "color": c.name()})
            self._emit_null_line()

    def null_line(self) -> dict:
        return {"visible": self.nl_visible.isChecked(), "color": self._nl_color,
                "opacity": self.nl_opacity.value() / 100.0}

    def set_null_line(self, style: dict) -> None:
        from ..core.burn import null_style

        st = null_style(style)
        for wdg in (self.nl_visible, self.nl_opacity):
            wdg.blockSignals(True)
        self.nl_visible.setChecked(bool(st["visible"]))
        self.nl_opacity.setValue(int(round(st["opacity"] * 100)))
        self.nl_opacity_label.setText(f"{self.nl_opacity.value()} %")
        for wdg in (self.nl_visible, self.nl_opacity):
            wdg.blockSignals(False)
        self._nl_color = st["color"]
        self._paint_null_color()

    def _emit_null_line(self) -> None:
        self.null_line_changed.emit(self.null_line())

    def theme(self) -> str:
        return self.theme_combo.currentData()

    def set_theme(self, name: str) -> None:
        i = self.theme_combo.findData(name)
        self.theme_combo.blockSignals(True)
        self.theme_combo.setCurrentIndex(max(0, i))
        self.theme_combo.blockSignals(False)

    def max_fps(self) -> int:
        return int(self.max_fps_combo.currentData())

    def set_max_fps(self, fps: int) -> None:
        self.set_fps_ceiling(fps)
        i = self.max_fps_combo.findData(int(fps))
        self.max_fps_combo.blockSignals(True)
        self.max_fps_combo.setCurrentIndex(i if i >= 0 else self.max_fps_combo.count() - 1)
        self.max_fps_combo.blockSignals(False)

    def set_clip_durations(self, pre: float, post: float) -> None:
        for sp, v in ((self.pre_spin, pre), (self.post_spin, post)):
            sp.blockSignals(True)
            sp.setValue(round(float(v) * 2) / 2)
            sp.blockSignals(False)
        self.set_clip_seconds(self.pre_spin.value() + self.post_spin.value(), self.pre_spin.value())

    def _on_clip_spin(self, _v: float) -> None:
        for sp in (self.pre_spin, self.post_spin):
            v = round(sp.value() * 2) / 2
            if abs(v - sp.value()) > 1e-6:
                sp.blockSignals(True)
                sp.setValue(v)
                sp.blockSignals(False)
        self.set_clip_seconds(self.pre_spin.value() + self.post_spin.value(), self.pre_spin.value())
        self.clip_changed.emit(self.pre_spin.value(), self.post_spin.value())

    # ---- Frame Interpolation ---------------------------------------------------------
    def _interp_page(self) -> QWidget:
        from ..video.interp import rife_executable

        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(12, 12, 12, 12)
        self.fi_enabled = QCheckBox("Tussenbeelden gebruiken in de speler")
        self.fi_factor = QComboBox()
        for f in (2, 4, 8):
            self.fi_factor.addItem(f"{f}×", f)
        self.fi_method = QComboBox()
        self.fi_method.addItem("Ingebouwd (bewegingsschatting)", "flow")
        self.fi_method.addItem("AI (RIFE)", "rife")
        self.fi_accel = QComboBox()
        for label, key in (("Automatisch", "auto"), ("Videokaart", "gpu"), ("Alleen processor", "cpu")):
            self.fi_accel.addItem(label, key)
        exe = rife_executable()
        self.fi_gpu = QLabel("AI (RIFE): beschikbaar, gebruikt de videokaart via Vulkan/Metal." if exe else
                             "AI (RIFE) zit niet in deze versie; VTO gebruikt dan de ingebouwde methode.")
        self.fi_gpu.setWordWrap(True)
        self.fi_gpu.setObjectName("Hint")
        self.fi_cache = QSpinBox()
        self.fi_cache.setRange(128, 16384)
        self.fi_cache.setSingleStep(128)
        self.fi_cache.setSuffix(" MB")
        self.fi_radius = QSpinBox()
        self.fi_radius.setRange(1, 60)
        self.fi_radius.setSuffix(" originele beelden")
        self.fi_fragment = QDoubleSpinBox()
        self.fi_fragment.setRange(0.1, 3.0)
        self.fi_fragment.setSingleStep(0.1)
        self.fi_fragment.setSuffix(" s")
        self.fi_info = QCheckBox("Beeldinformatie tonen (fps, beeldnummer, tijd, ORIGINEEL/TUSSENBEELD)")
        self.fi_clear = QPushButton("Cache wissen")
        for w in (self.fi_enabled, self.fi_info):
            w.toggled.connect(lambda _c: self.interp_changed.emit())
        for w in (self.fi_factor, self.fi_method, self.fi_accel):
            w.currentIndexChanged.connect(lambda _i: self.interp_changed.emit())
        for w in (self.fi_cache, self.fi_radius, self.fi_fragment):
            w.valueChanged.connect(lambda _v: self.interp_changed.emit())
        form.addRow("", self.fi_enabled)
        form.addRow("Standaard", self.fi_factor)
        form.addRow("Methode", self.fi_method)
        form.addRow("Versnelling", self.fi_accel)
        form.addRow("", self.fi_gpu)
        form.addRow("Cachegrootte", self.fi_cache)
        form.addRow("Vooruit/achteruit", self.fi_radius)
        form.addRow("Fragment rond afzet", self.fi_fragment)
        form.addRow("", self.fi_info)
        form.addRow("", self.fi_clear)
        self.fi_bench = QPushButton("Snelheidstest")
        self.fi_bench.setToolTip("Meet hoe snel deze computer tussenbeelden maakt (1080p) en geeft advies")
        self.fi_bench.clicked.connect(self._run_bench)
        self.fi_bench_apply = QPushButton("Advies toepassen")
        self.fi_bench_apply.setVisible(False)
        self.fi_bench_apply.clicked.connect(self._apply_bench)
        row = QHBoxLayout()
        row.addWidget(self.fi_bench)
        row.addWidget(self.fi_bench_apply)
        row.addStretch(1)
        form.addRow("Deze computer", row)
        self.fi_bench_result = QLabel("")
        self.fi_bench_result.setWordWrap(True)
        form.addRow("", self.fi_bench_result)
        self._bench_done.connect(self._on_bench_done)
        self._bench_advice = None
        self.set_interp(INTERP_DEFAULTS)
        return page

    def _run_bench(self) -> None:
        import threading

        from ..video.interp import benchmark

        self.fi_bench.setEnabled(False)
        self.fi_bench_apply.setVisible(False)
        self.fi_bench_result.setText("Bezig met meten… (enkele seconden; met AI langer)")
        accel, mode = self.fi_accel.currentData(), self.capture_mode()
        size = (int(mode["width"]), int(mode["height"]))          # measure at the camera resolution
        threading.Thread(target=lambda: self._bench_done.emit(benchmark(size=size, gpu=accel)), daemon=True).start()

    def _on_bench_done(self, results: dict) -> None:
        from ..video.interp import recommend

        advice = recommend(results, float(self.capture_mode()["fps"]), self.fi_fragment.value())
        self._bench_advice = advice
        self.fi_bench.setEnabled(True)
        self.fi_bench_result.setText("\n".join(advice["rows"] + [advice["text"]]))
        self.fi_bench_apply.setVisible(advice["method"] is not None)
        lab = self.fi_bench_result
        lab.setMinimumHeight(lab.heightForWidth(max(300, lab.width())))
        self.resize(self.width(), max(self.height(), self.sizeHint().height()))

    def _apply_bench(self) -> None:
        a = self._bench_advice
        if not a or a["method"] is None:
            return
        self.set_interp({**self.interp(), "enabled": True, "method": a["method"], "factor": a["factor"]})
        self.interp_changed.emit()

    def set_interp(self, v: dict) -> None:
        v = {**INTERP_DEFAULTS, **(v or {})}
        widgets = (self.fi_enabled, self.fi_info, self.fi_factor, self.fi_method, self.fi_accel,
                   self.fi_cache, self.fi_radius, self.fi_fragment)
        for w in widgets:
            w.blockSignals(True)
        self.fi_enabled.setChecked(bool(v["enabled"]))
        self.fi_info.setChecked(bool(v["show_info"]))
        for combo, key in ((self.fi_factor, int(v["factor"])), (self.fi_method, v["method"]),
                           (self.fi_accel, v["accel"])):
            combo.setCurrentIndex(max(0, combo.findData(key)))
        self.fi_cache.setValue(int(v["cache_mb"]))
        self.fi_radius.setValue(int(v["radius"]))
        self.fi_fragment.setValue(float(v["fragment_s"]))
        for w in widgets:
            w.blockSignals(False)

    def interp(self) -> dict:
        return {"enabled": self.fi_enabled.isChecked(), "factor": self.fi_factor.currentData(),
                "method": self.fi_method.currentData(), "accel": self.fi_accel.currentData(),
                "cache_mb": self.fi_cache.value(), "radius": self.fi_radius.value(),
                "fragment_s": round(self.fi_fragment.value(), 2), "show_info": self.fi_info.isChecked()}

    def set_clip_seconds(self, seconds: float, pre_seconds: float = 3.0) -> None:
        self._clip_seconds = float(seconds)
        self._pre_seconds = float(pre_seconds)
        self._update_memory()

    def _on_mode_changed(self, *_args) -> None:
        self._update_memory()
        self.source_changed.emit()

    def set_fps_ceiling(self, fps: int) -> None:
        self._fps_ceiling = int(fps)
        self._update_memory()

    def _update_memory(self) -> None:
        m = dict(self.capture_mode())
        m["fps"] = min(int(m["fps"]), getattr(self, "_fps_ceiling", 120))
        gb = clip_memory_gb(m["width"], m["height"], m["fps"], self._clip_seconds)
        pre = clip_memory_gb(m["width"], m["height"], m["fps"], self._pre_seconds)
        warn = "  Let op: veel geheugen, gebruik bij voorkeur een computer met 16 GB of meer." if gb + pre > 4 else ""
        self.cap_mem.setText(f"Geheugen per opname ({self._clip_seconds:.0f} s): ca. {gb:.1f} GB, plus "
                             f"{pre:.1f} GB voorbuffer die altijd gevuld is (piek ca. {gb + pre:.1f} GB).{warn} "
                             "Het apparaat moet deze modus ondersteunen; de echte fps staat na Start bij de bron.")
        self.cap_mem.setProperty("warn", gb + pre > 4)
        self.cap_mem.style().unpolish(self.cap_mem)
        self.cap_mem.style().polish(self.cap_mem)

    def _on_type(self, idx: int) -> None:
        for w in (self.cap_res, self.cap_fps, self.cap_fmt, self.cap_mem):
            self._src_form.setRowVisible(w, idx == 0)
        self._src_form.setRowVisible(self.device_index, idx == 0)
        self._src_form.setRowVisible(self.rtsp_url, idx == 1)
        self._src_form.setRowVisible(self.ndi_row_label, idx == 2)
        self._src_form.setRowVisible(self.ndi_ip, idx == 2)
        self.source_changed.emit()

    def _normalize_rtsp(self) -> None:
        from ..video.streamcheck import normalize_stream_url

        fixed = normalize_stream_url(self.rtsp_url.text())
        if fixed != self.rtsp_url.text():
            self.rtsp_url.setText(fixed)
        self.source_changed.emit()

    def selected_adapter(self) -> str:
        return self.net_combo.currentData() or ""
