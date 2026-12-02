"""'Wedstrijd' window: optional Atletiek.nu link to load the athletes of a group.

Country -> competition -> discipline -> group -> athletes. When the link is off, the
main screen shows a free name / bib field instead.
"""
from __future__ import annotations

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from ..integrations import atletieknu


class _Worker(QThread):
    done = Signal(object, str)

    def __init__(self, fn, *args, parent=None):
        super().__init__(parent)
        self._fn, self._args = fn, args

    def run(self) -> None:
        try:
            self.done.emit(self._fn(*self._args), "")
        except Exception as exc:  # noqa: BLE001
            self.done.emit(None, str(exc))


class CompetitionDialog(QDialog):
    athletes_loaded = Signal(dict)  # full 'atletieknu' config section
    link_toggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Wedstrijd")
        self.setMinimumWidth(560)
        self._worker = None
        self._competition = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        outer.setSpacing(14)

        self.enable = QCheckBox("Koppeling met Atletiek.nu gebruiken")
        self.enable.setToolTip("Uit: je typt zelf naam of borstnummer op het hoofdscherm.")
        self.enable.toggled.connect(self._on_enable)
        outer.addWidget(self.enable)

        self.box = QGroupBox("Atletiek.nu")
        form = QFormLayout(self.box)
        self.country = QComboBox()
        for label, code in atletieknu.COUNTRIES:
            self.country.addItem(label, code)
        form.addRow("Land", self.country)

        search_row = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Naam of plaats van de wedstrijd (leeg = alle)")
        self.query.returnPressed.connect(self._search)
        self.search_btn = QPushButton("Zoeken")
        self.search_btn.clicked.connect(self._search)
        search_row.addWidget(self.query, 1)
        search_row.addWidget(self.search_btn)
        form.addRow("Wedstrijd", search_row)

        self.comp_list = QListWidget()
        self.comp_list.setMinimumHeight(160)
        self.comp_list.itemClicked.connect(self._on_competition)
        form.addRow("", self.comp_list)

        self.discipline = QComboBox()
        form.addRow("Onderdeel", self.discipline)
        self.group = QComboBox()
        form.addRow("Groep", self.group)

        self.load_btn = QPushButton("Atleten laden")
        self.load_btn.clicked.connect(self._load_athletes)
        form.addRow("", self.load_btn)
        outer.addWidget(self.box)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color:#8a90a0;")
        outer.addWidget(self.status)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton("Sluiten")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        outer.addLayout(btn_row)
        self._on_enable(False)

    # ---- state ---------------------------------------------------------------
    def load(self, cfg: dict) -> None:
        self.enable.setChecked(bool(cfg.get("enabled")))
        i = self.country.findData(cfg.get("country", "BE"))
        self.country.setCurrentIndex(max(0, i))
        comp = cfg.get("competition") or {}
        if comp:
            self.status.setText(
                f"Geladen: {comp.get('name', '')} · {(cfg.get('discipline') or {}).get('name', '')} · "
                f"{(cfg.get('group') or {}).get('name', '')} — {len(cfg.get('athletes') or [])} atleten")

    def _on_enable(self, on: bool) -> None:
        self.box.setEnabled(on)
        self.link_toggled.emit(on)

    def _busy(self, on: bool, msg: str = "") -> None:
        for w in (self.search_btn, self.load_btn, self.comp_list):
            w.setEnabled(not on)
        if msg:
            self.status.setText(msg)

    def _run(self, fn, args, slot, msg) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self._busy(True, msg)
        self._worker = _Worker(fn, *args, parent=self)
        self._worker.done.connect(slot)
        self._worker.start()

    # ---- steps ---------------------------------------------------------------
    def _search(self) -> None:
        self._run(atletieknu.search_competitions,
                  (self.country.currentData(), self.query.text().strip()),
                  self._on_competitions, "Wedstrijden zoeken…")

    def _on_competitions(self, comps, error: str) -> None:
        self._busy(False)
        self.comp_list.clear()
        if error:
            self.status.setText(error)
            return
        for c in comps or []:
            item = QListWidgetItem(f"{c['date']}  ·  {c['name']}  ·  {c['place']}")
            item.setData(256, c)
            self.comp_list.addItem(item)
        self.status.setText(f"{len(comps or [])} wedstrijden gevonden. Kies er een.")

    def _on_competition(self, item: QListWidgetItem) -> None:
        self._competition = item.data(256)
        self._run(atletieknu.competition_filters, (self._competition["id"],),
                  self._on_filters, "Onderdelen en groepen laden…")

    def _on_filters(self, filters, error: str) -> None:
        self._busy(False)
        self.discipline.clear()
        self.group.clear()
        if error:
            self.status.setText(error)
            return
        jumps = [d for d in filters["disciplines"]
                 if any(k in d["name"].lower() for k in ("ver", "hink", "drie", "long", "triple"))]
        for d in jumps + [d for d in filters["disciplines"] if d not in jumps]:
            self.discipline.addItem(f"{d['name']} ({d['count']})", d)
        for g in filters["groups"]:
            self.group.addItem(f"{g['name']} ({g['count']})", g)
        self.status.setText("Kies onderdeel en groep, en klik op 'Atleten laden'.")

    def _load_athletes(self) -> None:
        d, g = self.discipline.currentData(), self.group.currentData()
        if not self._competition or not d:
            self.status.setText("Kies eerst een wedstrijd en een onderdeel.")
            return
        self._run(atletieknu.athletes, (self._competition["id"], d["id"], (g or {}).get("id", "0")),
                  self._on_athletes, "Atleten laden…")

    def _on_athletes(self, athletes, error: str) -> None:
        self._busy(False)
        if error:
            self.status.setText(error)
            return
        d, g = self.discipline.currentData(), self.group.currentData() or {}
        section = {
            "enabled": True,
            "country": self.country.currentData(),
            "competition": {"id": self._competition["id"], "name": self._competition["name"]},
            "discipline": {"id": d["id"], "name": d["name"]},
            "group": {"id": g.get("id", "0"), "name": g.get("name", "")},
            "athletes": athletes or [],
        }
        self.status.setText(f"{len(athletes or [])} atleten geladen voor {d['name']} · {g.get('name', '')}.")
        self.athletes_loaded.emit(section)
