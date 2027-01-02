"""'Startlijst vernieuwen': fetch the loaded start list again and show only what changed; the
operator applies it (late entries added, withdrawals removed, bib / name corrections)."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QListWidget, QPushButton, QVBoxLayout

from ..integrations import atletieknu


def _key(a: dict) -> str:
    return f"id:{a['id']}" if a.get("id") else f"nb:{(a.get('bib') or '').strip()}|{(a.get('name') or '').strip().lower()}"


def diff_athletes(old: list, new: list) -> dict:
    """{'added': [...], 'removed': [...], 'changed': [(old, new)], 'same': n} by participant id."""
    o = {_key(a): a for a in old or []}
    n = {_key(a): a for a in new or []}
    fields = ("name", "bib", "club", "category")
    changed = [(o[k], n[k]) for k in n if k in o and any((o[k].get(f) or "") != (n[k].get(f) or "") for f in fields)]
    return {"added": [n[k] for k in n if k not in o], "removed": [o[k] for k in o if k not in n],
            "changed": changed, "same": sum(1 for k in n if k in o) - len(changed)}


def fetch_args(section: dict):
    """(function, args) that fetch the loaded list again, or None if it was not from Atletiek.nu."""
    comp = (section.get("competition") or {}).get("id")
    d = (section.get("discipline") or {}).get("id")
    if not (section.get("enabled") and comp and d):
        return None
    ev = section.get("event") or {}
    if ev.get("startlist_id"):
        return atletieknu.startlist, (comp, ev["startlist_id"], d)
    return atletieknu.athletes, (comp, d, (section.get("group") or {}).get("id", "0"))


def _label(a: dict) -> str:
    return " \u2013 ".join(x for x in ((a.get("bib") or "").strip(), a.get("name", ""), a.get("club", "")) if x)


def keep_cursor(old: list, new: list, index: int) -> int:
    """The same athlete stays selected after applying; else the same position (clamped)."""
    if 0 <= index < len(old or []):
        k = _key(old[index])
        for i, a in enumerate(new or []):
            if _key(a) == k:
                return i
    return max(0, min(index, len(new or []) - 1))


class StartlistDiffDialog(QDialog):
    apply_requested = Signal(list)

    def __init__(self, diff: dict, new: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Startlijst vernieuwen")
        self.setObjectName("startlist-diff")
        self._new = new
        lay = QVBoxLayout(self)
        total = len(diff["added"]) + len(diff["removed"]) + len(diff["changed"])
        head = QLabel(f"{total} wijziging(en), {diff['same']} ongewijzigd." if total else
                      "Geen wijzigingen: de startlijst is gelijk aan de geladen lijst.")
        head.setObjectName("startlist-diff-summary")
        lay.addWidget(head)
        self.lists = {}
        for key, title, rows in (("added", "Nieuw ingeschreven", [_label(a) for a in diff["added"]]),
                                 ("removed", "Afgemeld / niet meer op de lijst", [_label(a) for a in diff["removed"]]),
                                 ("changed", "Gewijzigd", [f"{_label(o)}  \u2192  {_label(n)}" for o, n in diff["changed"]])):
            if not rows:
                continue
            lay.addWidget(QLabel(f"{title} ({len(rows)})"))
            lw = QListWidget()
            lw.setObjectName(f"startlist-{key}")
            lw.addItems(rows)
            lw.setMaximumHeight(140)
            lay.addWidget(lw)
            self.lists[key] = lw
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Annuleren")
        cancel.setObjectName("startlist-cancel")
        cancel.clicked.connect(self.reject)
        self.apply_btn = QPushButton("Toepassen")
        self.apply_btn.setObjectName("startlist-apply")
        self.apply_btn.setEnabled(bool(total))
        self.apply_btn.clicked.connect(self._apply)
        row.addWidget(cancel)
        row.addWidget(self.apply_btn)
        lay.addLayout(row)

    def _apply(self) -> None:
        self.apply_requested.emit(self._new)
        self.accept()


def apply_refresh(section: dict, new: list) -> Optional[dict]:
    """New config section with the refreshed list; the cursor stays on the same athlete."""
    cur = section.get("cursor") or {}
    idx = keep_cursor(section.get("athletes") or [], new, int(cur.get("index", 0)))
    return {**section, "athletes": list(new), "cursor": {"index": idx, "round": int(cur.get("round", 1))}}
