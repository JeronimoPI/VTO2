"""Dark 'broadcast / studio' theme as a Qt style sheet.

Solid dark surfaces (no muddy gradients), a single warm accent, generous spacing and a
clearly readable red reserved for the null line / record state.
"""

ACCENT = "#ff6b35"          # warm studio orange accent
NULL_LINE = "#ff2d2d"       # the red take-off (null) line
BG = "#0e0f12"
PANEL = "#17191f"
PANEL_2 = "#1f222a"
BORDER = "#2b2f38"
TEXT = "#e9ecf2"
MUTED = "#8a909c"

APP_QSS = f"""
* {{
    font-family: "Barlow", "Avenir Next", "Segoe UI", sans-serif;
    font-size: 13px;
    color: {TEXT};
}}
QMainWindow, QWidget#Root, QDialog {{
    background-color: {BG};
}}
QFrame#Panel, QToolBar {{
    background-color: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QToolBar {{
    padding: 6px 8px;
    spacing: 8px;
}}
QLabel#SectionTitle {{
    color: {MUTED};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1.5px;
    text-transform: uppercase;
}}
QLabel#Readout {{
    color: {ACCENT};
    font-size: 20px;
    font-weight: 800;
}}
QPushButton {{
    background-color: {PANEL_2};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:pressed {{ background-color: #262a33; }}
QPushButton:disabled {{ color: {MUTED}; border-color: #232730; }}
QPushButton:checked {{
    background-color: {ACCENT};
    border-color: {ACCENT};
    color: #140a04;
}}
QPushButton#Record {{
    background-color: {NULL_LINE};
    border: none;
    color: #fff;
    font-size: 15px;
    font-weight: 800;
    padding: 12px 22px;
    border-radius: 10px;
}}
QPushButton#Record:hover {{ background-color: #ff4a4a; }}
QPushButton#Record:disabled {{ background-color: #512222; color: #b98; }}
QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {{
    background-color: {PANEL_2};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 10px;
    min-height: 20px;
}}
QComboBox:focus, QLineEdit:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{
    background-color: {PANEL_2};
    selection-background-color: {ACCENT};
    selection-color: #140a04;
    border: 1px solid {BORDER};
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: {BORDER};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {ACCENT};
    width: 16px;
    margin: -7px 0;
    border-radius: 8px;
}}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QLabel#StatusBar {{ color: {MUTED}; padding: 4px 8px; }}
QRadioButton {{ spacing: 6px; }}
QGroupBox {{
    border: 1px solid #2b2f38;
    border-radius: 10px;
    margin-top: 14px;
    color: #d7dbe2;
    font-weight: 600;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 6px; }}
QListWidget, QTableWidget {{
    background-color: {PANEL_2};
    color: #d7dbe2;
    border: 1px solid #2b2f38;
    gridline-color: #2b2f38;
}}
QHeaderView::section {{ background-color: {PANEL}; color: #8a90a0; border: 0; padding: 4px 8px; }}
QCheckBox {{ color: #d7dbe2; }}
"""
