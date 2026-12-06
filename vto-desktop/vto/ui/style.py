"""VTO look: a dark 'broadcast / studio' theme and a light daylight theme.

One style sheet covers EVERY widget type (tabs, menus, tooltips, tables, scrollbars, message
boxes...) and is set on the whole application, so every window and dialog follows the theme.
Colours come from a palette per theme; contrast is unit-tested (WCAG: text >= 4.5:1).
"""
from __future__ import annotations

from typing import Dict, Optional

NULL_LINE = "#ff2d2d"       # the red take-off (null) line on the video (theme independent)

THEMES: Dict[str, Dict[str, str]] = {
    "dark": {
        "bg": "#0e0f12", "panel": "#17191f", "panel2": "#1f222a", "pressed": "#262a33",
        "border": "#2b2f38", "text": "#e9ecf2", "text2": "#d7dbe2", "muted": "#9aa0ad",
        "accent": "#ff6b35", "on_accent": "#140a04", "accent_text": "#ff7a4a",
        "good": "#00e0a4", "warn": "#ffa040", "bad": "#ff5a5a", "video_bg": "#000000",
        "board_bg": "#07080a", "board_text": "#f2f4f7", "board_line": "#2b2f38",
    },
    "light": {
        "bg": "#f4f5f8", "panel": "#ffffff", "panel2": "#eceef3", "pressed": "#dfe2e9",
        "border": "#c5cad4", "text": "#14161b", "text2": "#2a2e37", "muted": "#555b67",
        "accent": "#c2410c", "on_accent": "#ffffff", "accent_text": "#b83a08",
        "good": "#00754f", "warn": "#9a4a00", "bad": "#c01818", "video_bg": "#1b1d22",
        "board_bg": "#ffffff", "board_text": "#14161b", "board_line": "#c5cad4",
    },
}
DEFAULT_THEME = "dark"
THEME_CHOICES = (("Donker", "dark"), ("Licht", "light"), ("Volg systeem", "system"))

_current = DEFAULT_THEME


def resolve(name: Optional[str]) -> str:
    """'system' -> dark/light from the OS; unknown -> dark."""
    if name == "system":
        try:
            from PySide6.QtCore import Qt
            from PySide6.QtGui import QGuiApplication

            return "light" if QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Light else "dark"
        except Exception:  # noqa: BLE001 - no app / old Qt
            return DEFAULT_THEME
    return name if name in THEMES else DEFAULT_THEME


def current() -> str:
    return _current


def color(role: str, theme: Optional[str] = None) -> str:
    return THEMES[theme or _current][role]


def _arrows(theme: str) -> Dict[str, str]:
    """Small arrow PNGs in the theme's text colour (Qt draws no arrow once a sub-control is styled)."""
    import os
    import tempfile

    out = {}
    try:
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QColor, QImage, QPainter, QPolygonF

        folder = os.path.join(tempfile.gettempdir(), "vto-theme")
        os.makedirs(folder, exist_ok=True)
        for name, pts in (("down", ((2, 4), (12, 4), (7, 10))), ("up", ((2, 10), (12, 10), (7, 4)))):
            path = os.path.join(folder, f"{theme}-{name}.png").replace("\\", "/")
            img = QImage(14, 14, QImage.Format_ARGB32)
            img.fill(Qt.transparent)
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(THEMES[theme]["text2"]))
            p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
            p.end()
            img.save(path)
            out[name] = path
    except Exception:  # noqa: BLE001 - no GUI available: default arrows
        pass
    return out


def build_qss(theme: str = DEFAULT_THEME) -> str:
    c = THEMES[resolve(theme)]
    arrows = _arrows(resolve(theme))
    arrow_qss = (f"QComboBox::down-arrow, QAbstractSpinBox::down-arrow {{ image: url({arrows['down']}); width: 12px; height: 12px; }}\n"
                 f"QAbstractSpinBox::up-arrow {{ image: url({arrows['up']}); width: 12px; height: 12px; }}\n"
                 if arrows else "")
    return arrow_qss + f"""
* {{
    font-family: "Barlow", "Avenir Next", "Segoe UI", sans-serif;
    font-size: 13px;
    color: {c['text']};
}}
QMainWindow, QWidget#Root, QDialog, QMessageBox, QWizard {{ background-color: {c['bg']}; }}
QWidget {{ selection-background-color: {c['accent']}; selection-color: {c['on_accent']}; }}
QFrame#Panel, QToolBar {{
    background-color: {c['panel']};
    border: 1px solid {c['border']};
    border-radius: 10px;
}}
QToolBar {{ padding: 6px 8px; spacing: 8px; }}
QLabel {{ background: transparent; color: {c['text']}; }}
QLabel#SectionTitle {{
    color: {c['muted']}; font-size: 11px; font-weight: 700; letter-spacing: 1.5px;
}}
QLabel#Hint, QLabel#StatusBar {{ color: {c['muted']}; }}
QLabel#StatusBar {{ padding: 4px 8px; }}
QLabel#Hint[warn="true"] {{ color: {c['warn']}; font-weight: 600; }}
QLabel#Hint[error="true"] {{ color: {c['bad']}; font-weight: 600; }}
QLabel#Good {{ color: {c['good']}; font-weight: 600; }}
QLabel#Readout {{ color: {c['accent_text']}; font-size: 20px; font-weight: 800; }}
QLabel#Readout[state="foul"] {{ color: {c['bad']}; }}
QLabel#Readout[state="estimated"] {{ color: {c['warn']}; }}
QLabel#Preview {{ background: {c['video_bg']}; color: #c9ced8; border: 1px solid {c['border']}; }}
QFrame#Separator {{ color: {c['border']}; background: {c['border']}; }}
QPushButton, QToolButton {{
    background-color: {c['panel2']};
    color: {c['text']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
}}
QPushButton:hover, QToolButton:hover {{ border-color: {c['accent']}; }}
QPushButton:pressed, QToolButton:pressed {{ background-color: {c['pressed']}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {c['muted']}; border-color: {c['border']}; }}
QPushButton:checked, QToolButton:checked {{
    background-color: {c['accent']}; border-color: {c['accent']}; color: {c['on_accent']};
}}
QPushButton[ok="true"] {{ color: {c['good']}; }}
QPushButton[camstate="ok"] {{ background-color: #1f8a5b; border-color: #1f8a5b; color: #ffffff; font-weight: 700; }}
QPushButton[camstate="lost"] {{ background-color: #c62828; border-color: #c62828; color: #ffffff; font-weight: 700; }}
QFrame#OverlayMenu {{
    background-color: rgba({int(c['panel'][1:3], 16)}, {int(c['panel'][3:5], 16)}, {int(c['panel'][5:7], 16)}, 215);
    border: 1px solid {c['border']}; border-radius: 8px;
}}
QFrame#OverlayMenu QRadioButton, QFrame#OverlayMenu QLabel {{ background: transparent; }}
QToolButton#CollapseHeader {{
    border: none; background: transparent; color: {c['muted']};
    font-weight: 700; letter-spacing: 1px; padding: 2px 0;
}}
QToolButton#CollapseHeader:hover {{ color: {c['text']}; }}
QPushButton#Record {{
    background-color: {NULL_LINE}; border: none; color: #ffffff;
    font-size: 15px; font-weight: 800; padding: 12px 22px; border-radius: 10px;
}}
QPushButton#Record:hover {{ background-color: #ff4a4a; }}
QPushButton#Record:disabled {{ background-color: {c['panel2']}; color: {c['muted']}; }}
QPushButton#Record[recording="true"] {{ background-color: #c8141e; color: #ffffff; }}
QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox, QTextEdit, QPlainTextEdit, QDateEdit, QTimeEdit {{
    background-color: {c['panel2']};
    color: {c['text']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    padding: 6px 10px;
    min-height: 20px;
}}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{
    background-color: {c['panel']}; border: none; width: 18px; margin: 1px;
}}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{ background-color: {c['pressed']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTextEdit:focus {{ border-color: {c['accent']}; }}
QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{ color: {c['muted']}; }}
QComboBox QAbstractItemView {{
    background-color: {c['panel']};
    color: {c['text']};
    selection-background-color: {c['accent']};
    selection-color: {c['on_accent']};
    border: 1px solid {c['border']};
}}
QTabWidget::pane {{
    background-color: {c['panel']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    top: -1px;
}}
QTabBar::tab {{
    background-color: {c['panel2']};
    color: {c['muted']};
    border: 1px solid {c['border']};
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 8px 14px;
    margin-right: 2px;
    font-weight: 600;
}}
QTabBar::tab:selected {{ background-color: {c['panel']}; color: {c['text']}; border-bottom: 2px solid {c['accent']}; }}
QTabBar::tab:hover:!selected {{ color: {c['text']}; }}
QMenuBar {{ background-color: {c['panel']}; color: {c['text']}; }}
QMenuBar::item:selected {{ background-color: {c['panel2']}; }}
QMenu {{ background-color: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']}; }}
QMenu::item {{ padding: 6px 18px; }}
QMenu::item:selected {{ background-color: {c['accent']}; color: {c['on_accent']}; }}
QMenu::item:disabled {{ color: {c['muted']}; }}
QToolTip {{ background-color: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 4px 6px; }}
QSlider::groove:horizontal {{ height: 4px; background: {c['border']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {c['accent']}; width: 16px; margin: -7px 0; border-radius: 8px; }}
QSlider::sub-page:horizontal {{ background: {c['accent']}; border-radius: 2px; }}
QProgressBar {{
    background-color: {c['panel2']}; color: {c['text']}; border: 1px solid {c['border']};
    border-radius: 6px; text-align: center; min-height: 16px;
}}
QProgressBar::chunk {{ background-color: {c['accent']}; border-radius: 5px; }}
QRadioButton, QCheckBox {{ color: {c['text2']}; spacing: 6px; }}
QRadioButton:disabled, QCheckBox:disabled {{ color: {c['muted']}; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 16px; height: 16px; border: 2px solid {c['muted']}; background-color: {c['panel2']};
}}
QCheckBox::indicator {{ border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {c['accent']}; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
    background-color: {c['accent']}; border-color: {c['accent']};
}}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ border-color: {c['border']}; }}
QLabel#Summary {{ color: {c['text2']}; font-size: 13px; font-weight: 600; }}
QGroupBox {{
    border: 1px solid {c['border']}; border-radius: 10px; margin-top: 14px;
    color: {c['text2']}; font-weight: 600;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 6px; }}
QListWidget, QListView, QTableWidget, QTableView, QTreeView {{
    background-color: {c['panel2']};
    alternate-background-color: {c['panel']};
    color: {c['text2']};
    border: 1px solid {c['border']};
    gridline-color: {c['border']};
}}
QHeaderView::section {{
    background-color: {c['panel']}; color: {c['muted']}; border: 0;
    border-bottom: 1px solid {c['border']}; padding: 4px 8px; font-weight: 700;
}}
QTableCornerButton::section {{ background-color: {c['panel']}; border: 0; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: {c['panel']}; width: 12px; margin: 0; }}
QScrollBar:horizontal {{ background: {c['panel']}; height: 12px; margin: 0; }}
QScrollBar::handle {{ background: {c['border']}; border-radius: 5px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: {c['muted']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QDialogButtonBox QPushButton {{ min-width: 80px; }}
"""


APP_QSS = build_qss(DEFAULT_THEME)    # kept for imports; apply_theme() is what the app uses


def _palette(c: Dict[str, str]):
    from PySide6.QtGui import QColor, QPalette

    p = QPalette()
    for role, key in ((QPalette.Window, "bg"), (QPalette.WindowText, "text"), (QPalette.Base, "panel2"),
                      (QPalette.AlternateBase, "panel"), (QPalette.Text, "text"), (QPalette.Button, "panel2"),
                      (QPalette.ButtonText, "text"), (QPalette.ToolTipBase, "panel"), (QPalette.ToolTipText, "text"),
                      (QPalette.Highlight, "accent"), (QPalette.HighlightedText, "on_accent"),
                      (QPalette.PlaceholderText, "muted"), (QPalette.Link, "accent_text")):
        p.setColor(role, QColor(c[key]))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, QColor(c["muted"]))
    return p


def apply_theme(name: Optional[str]) -> str:
    """Theme for the whole application (all windows + dialogs). Returns 'dark' or 'light'."""
    global _current
    from PySide6.QtWidgets import QApplication

    _current = resolve(name)
    app = QApplication.instance()
    if app is not None and app.property("vto_theme") != _current:   # same theme: nothing to re-polish
        app.setProperty("vto_theme", _current)
        app.setStyle("Fusion")             # same look on macOS and Windows; follows the palette
        app.setPalette(_palette(THEMES[_current]))
        app.setStyleSheet(build_qss(_current))
    return _current


# ---- contrast (WCAG 2) --------------------------------------------------------------
def _lum(hex_color: str) -> float:
    rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(fg: str, bg: str) -> float:
    a, b = sorted((_lum(fg), _lum(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)
