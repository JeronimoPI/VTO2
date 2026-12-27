"""Hink-stap-sprong: up to 4 cameras (one per take-off board), picked at SOURCE.

Each slot remembers its video source and its own 4 reference points; ROI, rotation and lens
correction already follow the source. The picker is only shown for an HSS discipline.
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGridLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from ..core import roi as roi_core
from ..core.reference import Reference

SLOTS = 4
HSS_WORDS = ("hss", "hinkstap", "hink-stap", "hink stap", "driesprong", "triple", "dreisprung", "triple saut")


def is_hss(discipline: str) -> bool:
    n = (discipline or "").lower()
    return any(w in n for w in HSS_WORDS)


def describe_source(src: dict) -> str:
    t = (src or {}).get("type")
    if t == "device":
        return f"Capture #{src.get('index', 0)}"
    if t == "rtsp":
        return f"RTSP: {src.get('url') or '?'}"
    if t == "ndi":
        return f"NDI: {src.get('ndi_name') or '?'}"
    return "Geen bron"


def slot_spec(src: dict) -> dict:
    """The capture spec (as _current_source_spec builds it) for a stored source, for its key."""
    t = src.get("type", "device")
    if t == "device":
        return {"type": "device", "index": src.get("index", 0)}
    if t == "rtsp":
        return {"type": "rtsp", "url": src.get("url", "")}
    return {"type": "ndi", "name": src.get("ndi_name", "")}


class HssPage(QWidget):
    """Settings tab: assign the current source to camera 1-4 and name each camera."""
    assign_requested = Signal(int)
    clear_requested = Signal(int)
    name_changed = Signal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(12)
        hint = QLabel("Bij hink-stap-sprong kies je bij SOURCE een van deze camera's. Kies eerst bij Bron de "
                      "camera, klik dan 'Huidige bron toewijzen'. Elke camera onthoudt zijn eigen "
                      "referentiepunten, opnamekader, rotatie en lenscorrectie.")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        self.names, self.sources, self.assign_btns, self.clear_btns = [], [], [], []
        for i in range(SLOTS):
            name = QLineEdit()
            name.setPlaceholderText(f"Camera {i + 1}")
            name.setObjectName(f"hss-name-{i + 1}")
            name.editingFinished.connect(lambda i=i: self.name_changed.emit(i, self.names[i].text().strip()))
            src = QLabel("Geen bron")
            src.setObjectName("Hint")
            assign = QPushButton("Huidige bron toewijzen")
            assign.setObjectName(f"hss-assign-{i + 1}")
            assign.clicked.connect(lambda _c=False, i=i: self.assign_requested.emit(i))
            clear = QPushButton("Wissen")
            clear.setObjectName(f"hss-clear-{i + 1}")
            clear.clicked.connect(lambda _c=False, i=i: self.clear_requested.emit(i))
            grid.addWidget(QLabel(f"Camera {i + 1}"), i, 0)
            grid.addWidget(name, i, 1)
            grid.addWidget(src, i, 2)
            grid.addWidget(assign, i, 3)
            grid.addWidget(clear, i, 4)
            self.names.append(name)
            self.sources.append(src)
            self.assign_btns.append(assign)
            self.clear_btns.append(clear)
        grid.setColumnStretch(2, 1)
        lay.addLayout(grid)
        lay.addStretch(1)

    def set_slots(self, slots: list) -> None:
        for i, slot in enumerate(slots[:SLOTS]):
            self.names[i].setText(slot.get("name", ""))
            has = bool(slot.get("source"))
            self.sources[i].setText(describe_source(slot.get("source")) if has else "Geen bron")
            self.clear_btns[i].setEnabled(has)


class HssWindowMixin:
    """MainWindow part: slots in config 'hss_cameras', active slot in 'hss_active'."""

    def _hss_slots(self) -> list:
        slots = [dict(s) for s in (self.config.get("hss_cameras") or []) if isinstance(s, dict)][:SLOTS]
        return slots + [{} for _ in range(SLOTS - len(slots))]

    def _save_hss_slots(self, slots: list) -> None:
        self.config.set("hss_cameras", slots)
        self.config.save()
        self.hss_page.set_slots(slots)
        self._refresh_hss_combo()

    def _hss_label(self, i: int, slot: dict) -> str:
        return f"{i + 1}. {slot.get('name') or f'Camera {i + 1}'}"

    def _is_hss(self) -> bool:
        cfg = self.config.get("atletieknu", {}) or {}
        return bool(cfg.get("enabled")) and is_hss((cfg.get("discipline") or {}).get("name", ""))

    def _hss_assign(self, i: int) -> None:
        slots = self._hss_slots()
        slots[i] = {**slots[i], "source": self._source_config(),
                    "reference": Reference.from_dict(self.config.get("reference")).to_dict()}
        self.config.set("hss_active", i)
        self._save_hss_slots(slots)
        self._set_status(f"{self._hss_label(i, slots[i])}: {describe_source(slots[i]['source'])} toegewezen.")

    def _hss_clear(self, i: int) -> None:
        slots = self._hss_slots()
        slots[i] = {"name": slots[i].get("name", "")}
        if self.config.get("hss_active") == i:
            self.config.set("hss_active", None)
        self._save_hss_slots(slots)

    def _hss_rename(self, i: int, name: str) -> None:
        slots = self._hss_slots()
        slots[i] = {**slots[i], "name": name}
        self._save_hss_slots(slots)

    def _refresh_hss_combo(self) -> None:
        combo = self.hss_combo
        combo.blockSignals(True)
        combo.clear()
        for i, slot in enumerate(self._hss_slots()):
            if slot.get("source"):
                combo.addItem(self._hss_label(i, slot), i)
        active = self.config.get("hss_active")
        j = combo.findData(active) if active is not None else -1
        if j < 0:
            combo.insertItem(0, "Kies camera…", None)
            j = 0
        combo.setCurrentIndex(j)
        combo.blockSignals(False)
        combo.setVisible(self._is_hss() and any(s.get("source") for s in self._hss_slots()))

    def _on_hss_picked(self, idx: int) -> None:
        i = self.hss_combo.itemData(idx)
        if i is not None:
            self._select_hss_camera(int(i))

    def _active_hss_slot(self):
        """Index of the active camera when its source is the one in use (HSS only), else None."""
        i = self.config.get("hss_active")
        if i is None or not self._is_hss():
            return None
        src = self._hss_slots()[int(i)].get("source")
        if not src or roi_core.source_key(slot_spec(src)) != self._roi_key():
            return None
        return int(i)

    def _save_hss_reference(self) -> None:
        i = self._active_hss_slot()
        if i is None:
            return
        slots = self._hss_slots()
        slots[i]["reference"] = self.config.get("reference")
        self.config.set("hss_cameras", slots)

    def _select_hss_camera(self, i: int) -> None:
        slot = self._hss_slots()[i]
        if not slot.get("source"):
            return
        if self._review_mode:
            self.mode_btn.setChecked(False)
        running = self.capture is not None
        if running:
            self._stop_capture()
        self.config.set("hss_active", i)
        self.config.set("source", {**self.config.get("source", {}), **slot["source"]})
        self._apply_source_config(slot["source"])
        ref = Reference.from_dict(slot.get("reference"))
        self.config.set("reference", ref.to_dict())
        self.config.save()
        self.video.set_reference(ref)
        self.video.clear_measurement()
        self._update_active_source_label()
        self._update_rotation_hint()
        self.lens_page.set_source(self._source_label_text(), self._lens_store().get(self._roi_key(), {}))
        self._refresh_hss_combo()
        if running:
            self._toggle_capture()
        self._set_status(f"{self._hss_label(i, slot)} gekozen ({describe_source(slot['source'])}).")
