"""'Wedstrijd' window: optional Atletiek.nu link to load the athletes of an event.

Country -> competition -> event from the time schedule (start time + event name) ->
athletes of that start list. Competitions without a published schedule fall back to
discipline + group. When the link is off, the main screen shows a free name / bib field.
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
    QWidget,
)

from ..integrations import atletieknu

ROLE = 256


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


def schedule_label(row: dict, with_date: bool) -> str:
    parts = [f"{row['date']}  {row['time']}" if with_date else row["time"], row["name"]]
    if row.get("group"):
        parts.append(row["group"])
    return "  ·  ".join(parts)


def filter_schedule(rows: list, query: str, jumps_only: bool) -> list:
    """Match each word of the query against start time, event name and group."""
    words = query.lower().split()
    out = []
    for r in rows:
        if jumps_only and not atletieknu.is_jump(r["name"]):
            continue
        hay = f"{r['time']} {r['name']} {r.get('group', '')} {r.get('date', '')}".lower()
        if all(w in hay for w in words):
            out.append(r)
    return out


class CompetitionDialog(QDialog):
    athletes_loaded = Signal(dict)  # full 'atletieknu' config section
    refresh_requested = Signal()    # "Startlijst vernieuwen" (handled by the main window)
    link_toggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Wedstrijd")
        self.setMinimumWidth(620)
        self._worker = None
        self._competition = None
        self._schedule: list = []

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
        self.comp_list.setMinimumHeight(130)
        self.comp_list.itemClicked.connect(self._on_competition)
        form.addRow("", self.comp_list)

        filter_row = QHBoxLayout()
        self.schedule_filter = QLineEdit()
        self.schedule_filter.setPlaceholderText("Zoek op startuur of proef, bv. 14:30 of verspringen")
        self.schedule_filter.textChanged.connect(self._fill_schedule)
        self.jumps_only = QCheckBox("Alleen springnummers")
        self.jumps_only.setChecked(True)
        self.jumps_only.toggled.connect(self._fill_schedule)
        filter_row.addWidget(self.schedule_filter, 1)
        filter_row.addWidget(self.jumps_only)
        form.addRow("Tijdschema", filter_row)

        self.schedule_list = QListWidget()
        self.schedule_list.setMinimumHeight(170)
        self.schedule_list.itemDoubleClicked.connect(lambda _i: self._load_athletes())
        form.addRow("", self.schedule_list)

        # Fallback for competitions without a published time schedule.
        self.fallback = QWidget()
        fb = QFormLayout(self.fallback)
        fb.setContentsMargins(0, 0, 0, 0)
        self.discipline = QComboBox()
        fb.addRow("Onderdeel", self.discipline)
        self.group = QComboBox()
        fb.addRow("Groep", self.group)
        self.fallback.setVisible(False)
        form.addRow(self.fallback)

        self.load_btn = QPushButton("Atleten laden")
        self.load_btn.clicked.connect(self._load_athletes)
        self.refresh_btn = QPushButton("Startlijst vernieuwen")
        self.refresh_btn.setObjectName("competition-refresh")
        self.refresh_btn.setToolTip("De geladen startlijst opnieuw ophalen en alleen de wijzigingen tonen.")
        self.refresh_btn.clicked.connect(self.refresh_requested.emit)
        row = QHBoxLayout()
        row.addWidget(self.load_btn)
        row.addWidget(self.refresh_btn)
        form.addRow("", row)
        outer.addWidget(self.box)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setObjectName("Hint")
        outer.addWidget(self.status)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton("Sluiten")
        close_btn.setObjectName("dialog-close")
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
            start = (cfg.get("event") or {}).get("time", "")
            self.status.setText(
                f"Geladen: {comp.get('name', '')} · {start + ' · ' if start else ''}"
                f"{(cfg.get('discipline') or {}).get('name', '')} · "
                f"{(cfg.get('group') or {}).get('name', '')} — {len(cfg.get('athletes') or [])} atleten")

    def _on_enable(self, on: bool) -> None:
        self.box.setEnabled(on)
        self.link_toggled.emit(on)

    def _busy(self, on: bool, msg: str = "") -> None:
        for w in (self.search_btn, self.load_btn, self.comp_list, self.schedule_list):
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
            item.setData(ROLE, c)
            self.comp_list.addItem(item)
        self.status.setText(f"{len(comps or [])} wedstrijden gevonden. Kies er een.")

    def _on_competition(self, item: QListWidgetItem) -> None:
        self._competition = item.data(ROLE)
        self._schedule = []
        self.schedule_list.clear()
        self.fallback.setVisible(False)
        self._run(atletieknu.timetable, (self._competition["id"],),
                  self._on_timetable, "Tijdschema laden…")

    def _on_timetable(self, rows, error: str) -> None:
        self._busy(False)
        if error:
            self.status.setText(error)
            return
        self._schedule = rows or []
        if not self._schedule:
            self._run(atletieknu.competition_filters, (self._competition["id"],),
                      self._on_filters, "Geen tijdschema gepubliceerd — onderdelen en groepen laden…")
            return
        self._fill_schedule()

    def _fill_schedule(self, *_args) -> None:
        self.schedule_list.clear()
        if not self._schedule:
            return
        rows = filter_schedule(self._schedule, self.schedule_filter.text(), self.jumps_only.isChecked())
        multi_day = len({r["date"] for r in self._schedule}) > 1
        for r in rows:
            item = QListWidgetItem(schedule_label(r, multi_day))
            item.setData(ROLE, r)
            self.schedule_list.addItem(item)
        if rows:
            self.schedule_list.setCurrentRow(0)
        hidden = "" if not self.jumps_only.isChecked() else " (vink 'Alleen springnummers' uit voor alle proeven)"
        self.status.setText(f"{len(rows)} proeven in het tijdschema. Kies een proef en klik op 'Atleten laden'."
                            if rows else f"Geen proeven gevonden{hidden}.")

    def _on_filters(self, filters, error: str) -> None:
        self._busy(False)
        self.discipline.clear()
        self.group.clear()
        if error:
            self.status.setText(error)
            return
        self.fallback.setVisible(True)
        jumps = [d for d in filters["disciplines"] if atletieknu.is_jump(d["name"])]
        for d in jumps + [d for d in filters["disciplines"] if d not in jumps]:
            self.discipline.addItem(f"{d['name']} ({d['count']})", d)
        for g in filters["groups"]:
            self.group.addItem(f"{g['name']} ({g['count']})", g)
        self.status.setText("Geen tijdschema: kies onderdeel en groep, en klik op 'Atleten laden'.")

    def _load_athletes(self) -> None:
        if not self._competition:
            self.status.setText("Kies eerst een wedstrijd.")
            return
        if self.fallback.isVisible():
            d, g = self.discipline.currentData(), self.group.currentData()
            if not d:
                self.status.setText("Kies eerst een onderdeel.")
                return
            self._pending = {"discipline": {"id": d["id"], "name": d["name"]},
                             "group": {"id": (g or {}).get("id", "0"), "name": (g or {}).get("name", "")}}
            self._run(atletieknu.athletes, (self._competition["id"], d["id"], (g or {}).get("id", "0")),
                      self._on_athletes, "Atleten laden…")
            return
        item = self.schedule_list.currentItem()
        if item is None:
            self.status.setText("Kies eerst een proef uit het tijdschema.")
            return
        r = item.data(ROLE)
        self._pending = {"discipline": {"id": r["discipline_id"], "name": r["name"]},
                         "group": {"id": r["startlist_id"], "name": r.get("group", "")},
                         "event": {"startlist_id": r["startlist_id"], "time": r["time"], "date": r["date"]}}
        self._run(atletieknu.startlist, (self._competition["id"], r["startlist_id"], r["discipline_id"]),
                  self._on_athletes, f"Startlijst laden: {r['time']} {r['name']}…")

    def _on_athletes(self, athletes, error: str) -> None:
        self._busy(False)
        if error:
            self.status.setText(error)
            return
        p = self._pending
        section = {
            "enabled": True,
            "country": self.country.currentData(),
            "competition": {"id": self._competition["id"], "name": self._competition["name"]},
            **p,
            "athletes": athletes or [],
        }
        start = (p.get("event") or {}).get("time", "")
        self.status.setText(f"{len(athletes or [])} atleten geladen voor {start + ' ' if start else ''}"
                            f"{p['discipline']['name']} · {p['group']['name']}.")
        self.athletes_loaded.emit(section)
