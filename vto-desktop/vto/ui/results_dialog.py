"""'Uitslagen' window: all jumps per athlete, summary, open clip, export to Excel."""
from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..core.export import export_xlsx
from ..core.results import FOUL, ResultsStore, athlete_label, signed_distance, summarise
from . import style

COLUMNS = ["Tijd", "Atleet", "Onderdeel", "Afstand (cm)", "Oordeel", "Reden", "Clip"]


class ResultsDialog(QDialog):
    open_clip = Signal(str)
    changed = Signal()

    def __init__(self, store: ResultsStore, default_folder_fn, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Uitslagen")
        self.resize(900, 520)
        self.store = store
        self._default_folder = default_folder_fn

        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Atleet"))
        self.athlete = QComboBox()
        self.athlete.setMinimumWidth(260)
        self.athlete.currentIndexChanged.connect(self.refresh_table)
        top.addWidget(self.athlete)
        top.addStretch(1)
        self.export_btn = QPushButton("Exporteren naar Excel…")
        self.export_btn.clicked.connect(self._export)
        top.addWidget(self.export_btn)
        lay.addLayout(top)

        self.summary = QLabel("")
        self.summary.setObjectName("Summary")
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.cellDoubleClicked.connect(self._open_row)
        lay.addWidget(self.table, 1)

        bottom = QHBoxLayout()
        hint = QLabel("Dubbelklik een sprong om de clip te openen en het oordeel te wijzigen.")
        hint.setObjectName("Hint")
        bottom.addWidget(hint)
        bottom.addStretch(1)
        self.delete_btn = QPushButton("Sprong verwijderen")
        self.delete_btn.clicked.connect(self._delete)
        bottom.addWidget(self.delete_btn)
        close_btn = QPushButton("Sluiten")
        close_btn.clicked.connect(self.accept)
        bottom.addWidget(close_btn)
        lay.addLayout(bottom)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh()

    def refresh(self) -> None:
        current = self.athlete.currentText()
        self.athlete.blockSignals(True)
        self.athlete.clear()
        self.athlete.addItem("Alle atleten", "")
        for name in self.store.athletes():
            self.athlete.addItem(name, name)
        i = self.athlete.findText(current)
        self.athlete.setCurrentIndex(max(0, i))
        self.athlete.blockSignals(False)
        self.refresh_table()

    def _rows(self):
        return self.store.jumps(self.athlete.currentData() or None)

    def refresh_table(self, *_args) -> None:
        rows = self._rows()
        self.table.setRowCount(len(rows))
        for r, row in enumerate(reversed(rows)):  # newest jump on top
            dist = signed_distance(row)
            verdict = row.get("verdict") or "—"
            if row.get("overridden"):
                verdict += "  (overruled)"
            values = [
                (row.get("created_at") or "")[11:19], athlete_label(row), row.get("discipline") or "",
                "" if dist is None else f"{dist:.1f}", verdict, row.get("reason") or "",
                os.path.basename(row.get("clip_path") or ""),
            ]
            for c, v in enumerate(values):
                item = QTableWidgetItem(v)
                if c == 0:
                    item.setData(256, row["id"])
                    item.setData(257, row.get("clip_path") or "")
                if row.get("verdict") == FOUL:
                    item.setForeground(QColor(style.color("bad")))
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        parts = []
        for s in summarise(rows):
            best = "—" if s["best_valid_cm"] is None else f"{s['best_valid_cm']:.1f} cm"
            parts.append(f"{s['athlete']}: {s['jumps']} sprongen, {s['valid']} geldig, "
                         f"{s['fouls']} overtreding, kleinste geldige afstand {best}")
        self.summary.setText("\n".join(parts[:6]) if parts else "Nog geen sprongen.")

    def _open_row(self, r: int, _c: int) -> None:
        path = self.table.item(r, 0).data(257)
        if path and os.path.exists(path):
            self.open_clip.emit(path)
        else:
            QMessageBox.information(self, "Clip niet gevonden", f"Het bestand bestaat niet meer:\n{path}")

    def _delete(self) -> None:
        r = self.table.currentRow()
        if r < 0:
            return
        if QMessageBox.question(self, "Verwijderen", "Deze sprong uit de uitslagen verwijderen?\n"
                                "(De videoclip zelf blijft bestaan.)") == QMessageBox.Yes:
            self.store.delete(self.table.item(r, 0).data(256))
            self.refresh()
            self.changed.emit()

    def _export(self) -> None:
        rows = self._rows()
        if not rows:
            QMessageBox.information(self, "Exporteren", "Er zijn nog geen sprongen om te exporteren.")
            return
        name = f"VTO_uitslagen_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
        start = os.path.join(self._default_folder() or os.path.expanduser("~"), name)
        path, _ = QFileDialog.getSaveFileName(self, "Exporteren naar Excel", start, "Excel (*.xlsx)")
        if not path:
            return
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        try:
            export_xlsx(rows, path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Exporteren mislukt", str(exc))
            return
        QMessageBox.information(self, "Geëxporteerd", f"Bewaard als:\n{path}")
