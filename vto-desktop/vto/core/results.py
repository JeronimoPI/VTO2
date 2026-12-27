"""Results per jump, stored locally in SQLite (results.db next to settings.json).

Each recorded clip becomes one jump. VTO fills distance + automatic verdict from the
measurement; the official can overrule it (with a reason such as landing or stepping out).
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Dict, List, Optional

VALID = "geldig"
FOUL = "overtreding"
REASONS = ["Afzet (nullijn)", "Landing", "Uitstappen", "Tijd overschreden", "Andere"]

_COLUMNS = [
    "id", "created_at", "clip_path", "athlete", "bib", "club", "category",
    "competition", "discipline", "grp", "distance_cm", "auto_verdict", "verdict",
    "overridden", "reason", "frame_index", "estimated", "between_frames",
]


class ResultsStore:
    def __init__(self, path: str):
        self.path = path
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS jumps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                clip_path TEXT UNIQUE,
                athlete TEXT, bib TEXT, club TEXT, category TEXT,
                competition TEXT, discipline TEXT, grp TEXT,
                distance_cm REAL,
                auto_verdict TEXT, verdict TEXT,
                overridden INTEGER DEFAULT 0,
                reason TEXT DEFAULT ''
            )"""
        )
        have = {r[1] for r in self._db.execute("PRAGMA table_info(jumps)")}
        for col, typ in (("frame_index", "INTEGER"), ("estimated", "INTEGER DEFAULT 0"), ("between_frames", "TEXT")):
            if col not in have:                     # older result files: add the new columns
                self._db.execute(f"ALTER TABLE jumps ADD COLUMN {col} {typ}")
        self._db.commit()

    def close(self) -> None:
        self._db.close()

    def add_jump(self, clip_path: str, athlete: Dict[str, str], context: Dict[str, str]) -> int:
        cur = self._db.execute(
            """INSERT OR REPLACE INTO jumps (created_at, clip_path, athlete, bib, club, category,
               competition, discipline, grp) VALUES (?,?,?,?,?,?,?,?,?)""",
            (datetime.now(timezone.utc).isoformat(), clip_path, athlete.get("name", ""),
             athlete.get("bib", ""), athlete.get("club", ""), athlete.get("category", ""),
             context.get("competition", ""), context.get("discipline", ""), context.get("group", "")),
        )
        self._db.commit()
        return int(cur.lastrowid)

    def by_clip(self, clip_path: str) -> Optional[dict]:
        row = self._db.execute("SELECT * FROM jumps WHERE clip_path = ?", (clip_path,)).fetchone()
        return dict(row) if row else None

    def get(self, jump_id: int) -> Optional[dict]:
        row = self._db.execute("SELECT * FROM jumps WHERE id = ?", (jump_id,)).fetchone()
        return dict(row) if row else None

    def set_measurement(self, jump_id: int, distance_cm: float, foul: bool,
                        frame_index: Optional[int] = None, between: Optional[tuple] = None,
                        auto: bool = True) -> dict:
        """Store the measurement; the verdict follows it unless the official overruled it.

        `frame_index` = original frame measured on. `between` = (i, i+1) when measured on an
        estimated in-between frame: the measurement is then marked as estimated.
        """
        if not auto:                     # automatic Geldig/Ongeldig switched off: distance only
            self._db.execute("""UPDATE jumps SET distance_cm = ?, auto_verdict = NULL,
                                verdict = CASE WHEN overridden = 1 THEN verdict ELSE NULL END,
                                reason = CASE WHEN overridden = 1 THEN reason ELSE '' END,
                                frame_index = ?, estimated = ?, between_frames = ? WHERE id = ?""",
                             (round(float(distance_cm), 1), frame_index, 1 if between else 0,
                              f"{between[0]}-{between[1]}" if between else None, jump_id))
            self._db.commit()
            return self.get(jump_id)
        auto = FOUL if foul else VALID
        self._db.execute(
            """UPDATE jumps SET distance_cm = ?, auto_verdict = ?,
               verdict = CASE WHEN overridden = 1 THEN verdict ELSE ? END,
               reason = CASE WHEN overridden = 1 THEN reason ELSE ? END,
               frame_index = ?, estimated = ?, between_frames = ?
               WHERE id = ?""",
            (round(float(distance_cm), 1), auto, auto, REASONS[0] if foul else "", frame_index,
             1 if between else 0, f"{between[0]}-{between[1]}" if between else None, jump_id),
        )
        self._db.commit()
        return self.get(jump_id)

    def clear_measurement(self, jump_id: int) -> dict:
        """Remove the distance; an overruled verdict stays, an automatic one goes."""
        self._db.execute(
            """UPDATE jumps SET distance_cm = NULL, auto_verdict = NULL,
               verdict = CASE WHEN overridden = 1 THEN verdict ELSE NULL END,
               reason = CASE WHEN overridden = 1 THEN reason ELSE '' END,
               frame_index = NULL, estimated = 0, between_frames = NULL
               WHERE id = ?""",
            (jump_id,),
        )
        self._db.commit()
        return self.get(jump_id)

    def set_verdict(self, jump_id: int, verdict: str, reason: str = "") -> dict:
        row = self.get(jump_id) or {}
        overridden = 0 if (verdict == row.get("auto_verdict") and not reason
                           or verdict == row.get("auto_verdict") == FOUL and reason == REASONS[0]) else 1
        self._db.execute("UPDATE jumps SET verdict = ?, reason = ?, overridden = ? WHERE id = ?",
                         (verdict, reason if verdict == FOUL else "", overridden, jump_id))
        self._db.commit()
        return self.get(jump_id)

    def jumps(self, athlete_key: Optional[str] = None) -> List[dict]:
        rows = self._db.execute("SELECT * FROM jumps ORDER BY created_at, id").fetchall()
        out = [dict(r) for r in rows]
        if athlete_key:
            out = [r for r in out if athlete_label(r) == athlete_key]
        return out

    def athletes(self) -> List[str]:
        seen: List[str] = []
        for r in self.jumps():
            key = athlete_label(r)
            if key not in seen:
                seen.append(key)
        return seen

    def delete(self, jump_id: int) -> None:
        self._db.execute("DELETE FROM jumps WHERE id = ?", (jump_id,))
        self._db.commit()


def signed_distance(row: dict) -> Optional[float]:
    """Distance as the judge sees it: negative on the other side of the null line (foul side)."""
    d = row.get("distance_cm")
    if d is None:
        return None
    return -float(d) if row.get("auto_verdict") == FOUL else float(d)


def attempt_number(rows: List[dict], jump_id: int) -> int:
    """1-based attempt of this jump for its athlete in the SAME competition/event (recording order)."""
    me = next((r for r in rows if r["id"] == jump_id), None)
    if me is None:
        return 0

    def key(r):
        return (athlete_label(r), r.get("competition") or "", r.get("discipline") or "", r.get("grp") or "")

    return sum(1 for r in rows if key(r) == key(me) and r["id"] <= jump_id)


def export_caption(row: Optional[dict], attempt: int) -> str:
    """'Naam (123) · Club · Poging 2 · −3.1 cm · OVERTREDING' for burned-in labels."""
    if not row:
        return ""
    name = (row.get("athlete") or "").strip()
    parts = [f"{name} ({row['bib']})" if name and row.get("bib") else name, (row.get("club") or "").strip()]
    if attempt:
        parts.append(f"Poging {attempt}")
    if row.get("distance_cm") is not None:
        parts.append(f"{signed_distance(row):.1f} cm")      # other side of the null line = negative
    if row.get("verdict"):
        parts.append("OVERTREDING" if row["verdict"] == FOUL else "GELDIG")
    return "  |  ".join(p for p in parts if p)


def athlete_label(row: dict) -> str:
    name = (row.get("athlete") or "").strip() or "Onbekend"
    bib = (row.get("bib") or "").strip()
    return f"{bib} – {name}" if bib else name


def _local_date(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).astimezone().date().isoformat()
    except (TypeError, ValueError):
        return ""


def context_rows(rows: List[dict], context: Dict[str, str], today: Optional[str] = None) -> List[dict]:
    """Jumps of the running event; without an Atletiek.nu event: today's manual jumps."""
    key = (context.get("competition", ""), context.get("discipline", ""), context.get("group", ""))
    if any(key):
        return [r for r in rows
                if ((r.get("competition") or ""), (r.get("discipline") or ""), (r.get("grp") or "")) == key]
    today = today or datetime.now().astimezone().date().isoformat()
    return [r for r in rows if not r.get("competition") and _local_date(r.get("created_at")) == today]


def live_summary(rows: List[dict], order: List[str]) -> List[dict]:
    """summarise() in start-list order (athletes without jumps included), others after."""
    stats = {s["athlete"]: s for s in summarise(rows)}
    out = []
    for i, key in enumerate(order, 1):
        s = stats.pop(key, {"athlete": key, "club": "", "jumps": 0, "valid": 0, "fouls": 0,
                            "best_valid_cm": None})
        out.append({**s, "order": i})
    return out + [{**s, "order": None} for s in stats.values()]


def next_in_order(index: int, round_no: int, count: int):
    """Next athlete on the start list; after the last one: first athlete, next round."""
    if count <= 0:
        return index, round_no
    index += 1
    return (0, round_no + 1) if index >= count else (index, round_no)


def summarise(rows: List[dict]) -> List[dict]:
    """Per athlete: number of jumps, valid, fouls, smallest valid distance to the line."""
    out: Dict[str, dict] = {}
    for r in rows:
        key = athlete_label(r)
        s = out.setdefault(key, {"athlete": key, "club": r.get("club") or "", "jumps": 0,
                                 "valid": 0, "fouls": 0, "best_valid_cm": None})
        s["jumps"] += 1
        if r.get("verdict") == VALID:
            s["valid"] += 1
            d = r.get("distance_cm")
            if d is not None and (s["best_valid_cm"] is None or d < s["best_valid_cm"]):
                s["best_valid_cm"] = d
        elif r.get("verdict") == FOUL:
            s["fouls"] += 1
    return list(out.values())
