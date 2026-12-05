"""Large 'Nu aan de beurt / Volgende' screen for the jury and athletes (second monitor)."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget
from . import style


def athlete_lines(a: Optional[dict]) -> tuple:
    """(big line, small line) for an athlete: name (or bib) and 'bib · club'."""
    if not a or not (a.get("name") or a.get("bib")):
        return "—", ""
    name = a.get("name") or f"Borstnummer {a['bib']}"
    small = " · ".join(v for v in (a.get("bib") if a.get("name") else "", a.get("club", "")) if v)
    return name, small


class UpNextWindow(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent, Qt.Window)
        self.setWindowTitle("VTO — Volgorde")
        self.setObjectName("UpNext")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.resize(1280, 720)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(60, 40, 60, 40)
        lay.setSpacing(6)

        self.event_label = self._label("event", "muted")
        lay.addWidget(self.event_label)
        self.result_banner = self._label("result", "board_text")
        self.result_banner.setAlignment(Qt.AlignCenter)
        self.result_banner.setVisible(False)
        lay.addWidget(self.result_banner)
        self._result_timer = QTimer(self)
        self._result_timer.setSingleShot(True)
        self._result_timer.timeout.connect(lambda: self.result_banner.setVisible(False))
        lay.addStretch(1)
        self.now_title = self._label("now_title", "good", "NU AAN DE BEURT")
        self.now_name = self._label("now_name")
        self.now_info = self._label("now_info", "text2")
        self.now_best = self._label("now_best", "good")
        for w in (self.now_title, self.now_name, self.now_info, self.now_best):
            lay.addWidget(w)
        lay.addStretch(1)
        line = QFrame()
        line.setFixedHeight(2)
        self._line = line
        lay.addWidget(line)
        lay.addStretch(1)
        self.next_title = self._label("next_title", "accent_text", "VOLGENDE")
        self.next_name = self._label("next_name", "text2")
        self.next_info = self._label("next_info", "muted")
        self.next_best = self._label("next_best", "good")
        for w in (self.next_title, self.next_name, self.next_info, self.next_best):
            lay.addWidget(w)
        lay.addStretch(1)
        self.hint = self._label("hint", "muted", "F11 of dubbelklik = volledig scherm · Esc = venster")
        lay.addWidget(self.hint)

        QShortcut(QKeySequence(Qt.Key_F11), self, activated=self.toggle_fullscreen)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.showNormal)
        self.apply_theme()

    def _label(self, name: str, color: str = "board_text", text: str = "") -> QLabel:
        lab = QLabel(text)
        lab.setObjectName(name)
        lab.setWordWrap(True)
        lab.setProperty("color", color)
        return lab

    @staticmethod
    def best_text(best: Optional[float], has_athlete: bool) -> str:
        if not has_athlete:
            return ""
        return "Nog geen geldige sprong" if best is None else f"Beste geldige afzet: {best:.1f} cm"

    def set_state(self, now: Optional[dict], nxt: Optional[dict], event: str, next_title: str = "VOLGENDE",
                  now_best: Optional[float] = None, next_best: Optional[float] = None) -> None:
        self.event_label.setText(event)
        self.now_name.setText(athlete_lines(now)[0])
        self.now_info.setText(athlete_lines(now)[1])
        self.next_title.setText(next_title)
        self.next_name.setText(athlete_lines(nxt)[0])
        self.next_info.setText(athlete_lines(nxt)[1])
        self.now_best.setText(self.best_text(now_best, athlete_lines(now)[0] != "\u2014"))
        self.next_best.setText(self.best_text(next_best, athlete_lines(nxt)[0] != "\u2014"))

    def show_result(self, athlete: str, valid: bool, distance_cm: Optional[float], seconds: float = 6.0) -> None:
        """Banner with the result just given, e.g. 'Rachel Baffour — GELDIG · 4.2 cm'."""
        verdict = "GELDIG" if valid else "OVERTREDING"
        dist = f"  \u00b7  {distance_cm:.1f} cm" if valid and distance_cm is not None else ""
        self.result_banner.setText(f"{athlete}  \u2014  {verdict}{dist}")
        self.result_banner.setProperty("bg", "#1f8a5b" if valid else "#c62828")
        self._rescale()
        self.result_banner.setVisible(True)
        self._result_timer.start(int(seconds * 1000))

    def show_on_best_screen(self) -> None:
        """Full screen on a second monitor if there is one, else a normal window."""
        screens = QGuiApplication.screens()
        primary = QGuiApplication.primaryScreen()
        other = [s for s in screens if s is not primary]
        if other:
            self.setGeometry(other[-1].geometry())
            self.showFullScreen()
        else:
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def toggle_fullscreen(self) -> None:
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def mouseDoubleClickEvent(self, _event) -> None:
        self.toggle_fullscreen()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._rescale()

    def apply_theme(self) -> None:
        """Follows the app theme (dark / light), also while shown on the big screen."""
        self.setStyleSheet(f"QWidget#UpNext{{background:{style.color('board_bg')};}}")
        self.style().unpolish(self)             # also when the window is not shown yet
        self.style().polish(self)
        self.update()
        self._line.setStyleSheet(f"background:{style.color('board_line')};")
        self._rescale()

    def _rescale(self) -> None:
        h = max(300, self.height())
        sizes = {"result": 0.06, "event": 0.04, "now_title": 0.05, "now_name": 0.14, "now_info": 0.05, "now_best": 0.055, "next_best": 0.035,
                 "next_title": 0.04, "next_name": 0.085, "next_info": 0.035, "hint": 0.018}
        for lab in self.findChildren(QLabel):
            weight = 800 if lab.objectName() in ("now_name", "next_name", "now_title", "next_title") else 500
            bg = lab.property("bg")
            extra = f"background:{bg}; color:#ffffff; border-radius:12px; padding:{int(h * 0.015)}px;" if bg else ""
            lab.setStyleSheet(f"color:{style.color(lab.property('color'))}; font-size:{int(h * sizes[lab.objectName()])}px;"
                              f"font-weight:{800 if bg else weight}; letter-spacing:{1 if 'title' in lab.objectName() else 0}px;"
                              + extra)
