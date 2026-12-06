"""'Overzicht als PDF…': one portrait A4, black and white, with the keys that apply right now."""
from __future__ import annotations

import datetime

from PySide6.QtCore import QMarginsF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QKeySequence, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen

from . import shortcuts


def _key_text(key: str) -> str:
    return QKeySequence(key).toString(QKeySequence.NativeText) if key else "\u2014"


def groups(keys: dict) -> list:
    """[(group, [(key text, description)])] in the order of the shortcut list."""
    out = {}
    for default, action, desc, where in shortcuts.KEYS:
        out.setdefault(where, []).append((_key_text(keys.get(action, "")) if action else default, desc))
    return list(out.items())


def write_pdf(path: str, keys: dict, profile: str, today: datetime.date = None) -> None:
    today = today or datetime.date.today()
    pdf = QPdfWriter(path)
    pdf.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait, QMarginsF(14, 12, 14, 12),
                                  QPageLayout.Millimeter))
    pdf.setResolution(300)
    pdf.setTitle("VTO sneltoetsen")
    p = QPainter(pdf)
    black = QColor("#000000")
    W = pdf.width()
    mm = pdf.resolution() / 25.4
    y = 0.0

    def text(x, w, h, s, size, bold=False, align=Qt.AlignLeft | Qt.AlignVCenter):
        p.setFont(QFont("Helvetica", size, QFont.Bold if bold else QFont.Normal))
        p.setPen(black)
        p.drawText(QRectF(x, y, w, h), align, s)

    def rule(width_mm=0.3):
        p.setPen(QPen(black, width_mm * mm))
        p.drawLine(0, int(y), W, int(y))

    text(0, W, 9 * mm, "VTO \u2014 Sneltoetsen", 16, True)
    y += 9 * mm
    text(0, W, 6 * mm, f"Profiel: {profile}    \u00b7    {today.strftime('%d-%m-%Y')}", 10)
    y += 7.5 * mm
    rule(0.5)
    y += 2 * mm
    row = 4.6 * mm
    key_w = 52 * mm
    sections = groups(keys) + [("Muis", [(m[0], m[1]) for m in shortcuts.MOUSE])]
    for name, items in sections:
        if y + (len(items) + 2) * row > pdf.height():
            pdf.newPage()
            y = 0.0
        y += 1.5 * mm
        text(0, W, row + 1 * mm, name.upper(), 10, True)
        y += row + 1 * mm
        for key, desc in items:
            text(0, key_w, row, key, 9, True)
            text(key_w, W - key_w, row, desc, 9)
            y += row
        y += 1 * mm
        rule(0.15)
    y += 2 * mm
    text(0, W, row, "Functies zonder toets staan erop met \u2014. Toetsen werken niet tijdens typen in een tekstveld.", 8)
    p.end()
