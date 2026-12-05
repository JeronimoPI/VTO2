"""Side panel with live results of the running event: best valid take-off and fouls."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QAbstractItemView, QFrame, QHeaderView, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout
from . import style

COLUMNS = ["#", "Atleet", "Beste", "X"]


class LivePanel(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Panel")
        self.setFixedWidth(310)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        title = QLabel("LIVE UITSLAGEN")
        title.setObjectName("SectionTitle")
        lay.addWidget(title)
        self.context_label = QLabel("")
        self.context_label.setWordWrap(True)
        self.context_label.setObjectName("Hint")
        lay.addWidget(self.context_label)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.horizontalHeaderItem(2).setToolTip("Beste geldige afzet: kleinste afstand tot de nullijn (cm)")
        self.table.horizontalHeaderItem(3).setToolTip("Aantal overtredingen")
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(1, QHeaderView.Stretch)
        for c in (0, 2, 3):
            head.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        lay.addWidget(self.table, 1)

    def set_rows(self, rows: list, current: str, context: str) -> None:
        self.context_label.setText(context)
        self.table.setRowCount(len(rows))
        for r, s in enumerate(rows):
            best = s.get("best_valid_cm")
            values = [str(s["order"]) if s.get("order") else "–", s["athlete"],
                      "—" if best is None else f"{best:.1f}", str(s.get("fouls", 0))]
            is_current = s["athlete"] == current
            for c, v in enumerate(values):
                item = QTableWidgetItem(v)
                if c != 1:
                    item.setTextAlignment(Qt.AlignCenter)
                else:
                    item.setToolTip(f"{v}  ·  {s.get('jumps', 0)} sprong(en), {s.get('valid', 0)} geldig")
                if c == 3 and s.get("fouls"):
                    item.setForeground(QColor(style.color("bad")))
                if is_current:
                    item.setBackground(QColor(0, 224, 164, 45))
                    font = QFont(item.font())
                    font.setBold(True)
                    item.setFont(font)
                self.table.setItem(r, c, item)
            if is_current:
                self.table.scrollToItem(self.table.item(r, 1))

    def row_values(self, r: int) -> list:
        return [self.table.item(r, c).text() for c in range(len(COLUMNS))]
