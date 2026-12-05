"""Export the jump results to an Excel workbook (Sprongen + Overzicht per atleet)."""
from __future__ import annotations

import os
from typing import List

from .results import athlete_label, signed_distance, summarise

HEADERS = ["Tijd", "Atleet", "Borstnr.", "Vereniging", "Categorie", "Wedstrijd", "Onderdeel",
           "Groep", "Afstand tot nullijn (cm)", "VTO-oordeel", "Oordeel", "Overruled", "Reden", "Clip",
           "Meting op", "Beeld", "Tussen originele beelden"]


def _between(text) -> str:
    """'12-13' (0-based) -> '13 / 14' (as shown in the player)."""
    try:
        a, b = (int(x) + 1 for x in str(text).split("-"))
        return f"{a} / {b}"
    except (TypeError, ValueError):
        return ""


def export_xlsx(rows: List[dict], path: str) -> str:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Sprongen"
    ws.append(HEADERS)
    red = PatternFill("solid", fgColor="FFD6D6")
    for r in rows:
        ws.append([
            (r.get("created_at") or "")[:19].replace("T", " "), r.get("athlete") or "", r.get("bib") or "",
            r.get("club") or "", r.get("category") or "", r.get("competition") or "",
            r.get("discipline") or "", r.get("grp") or "", signed_distance(r),
            r.get("auto_verdict") or "", r.get("verdict") or "", "ja" if r.get("overridden") else "",
            r.get("reason") or "", os.path.basename(r.get("clip_path") or ""),
            "geschat (tussenbeeld)" if r.get("estimated") else ("origineel" if r.get("distance_cm") is not None else ""),
            (r.get("frame_index") + 1) if r.get("frame_index") is not None else "",
            _between(r.get("between_frames")),
        ])
        if r.get("verdict") == "overtreding":
            for cell in ws[ws.max_row]:
                cell.fill = red

    ws2 = wb.create_sheet("Overzicht per atleet")
    ws2.append(["Atleet", "Vereniging", "Sprongen", "Geldig", "Overtreding", "Kleinste geldige afstand (cm)"])
    for s in summarise(rows):
        ws2.append([s["athlete"], s["club"], s["jumps"], s["valid"], s["fouls"], s["best_valid_cm"]])

    for sheet in (ws, ws2):
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for col in sheet.columns:
            width = max(len(str(c.value or "")) for c in col)
            sheet.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 50)
    wb.save(path)
    return path


__all__ = ["export_xlsx", "athlete_label"]
