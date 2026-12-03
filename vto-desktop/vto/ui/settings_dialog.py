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
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..system.network import list_network_adapters
from . import shortcuts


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


def _shortcuts_page() -> QWidget:
    page = QWidget()
    lay = QVBoxLayout(page)
    lay.setContentsMargins(12, 12, 12, 12)
    for title, rows in (("TOETSENBORD", [(QKeySequence(k).toString(QKeySequence.NativeText) or k, d, w)
                                         for k, _a, d, w in shortcuts.KEYS]),
                        ("MUIS", shortcuts.MOUSE)):
        lab = QLabel(title)
        lab.setObjectName("SectionTitle")
        lay.addWidget(lab)
        table = _shortcut_table(rows)
        table.setObjectName("shortcuts-" + ("keys" if title.startswith("T") else "mouse"))
        lay.addWidget(table, len(rows))
    note = QLabel("Toetsen werken niet terwijl je in een tekstveld typt (bv. de atleetnaam).")
    note.setStyleSheet("color:#8a90a0;")
    lay.addWidget(note)
    return page


class SettingsDialog(QDialog):
    refresh_ndi = Signal()
    source_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Instellingen")
        self.setMinimumWidth(620)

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
        self.tabs.addTab(_shortcuts_page(), "Shortcuts")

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
        hint.setStyleSheet("color:#8a90a0;")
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

        self.rtsp_url = QLineEdit()
        self.rtsp_url.setPlaceholderText("rtsp://user:pass@host:554/stream")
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

    def _on_type(self, idx: int) -> None:
        self.device_index.setVisible(idx == 0)
        self.rtsp_url.setVisible(idx == 1)
        self.ndi_combo.setVisible(idx == 2)
        self.ndi_refresh.setVisible(idx == 2)
        self.ndi_row_label.setVisible(idx == 2)
        self.source_changed.emit()

    def selected_adapter(self) -> str:
        return self.net_combo.currentData() or ""
