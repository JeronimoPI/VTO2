"""Pure HTML parsers for the Atletiek.nu mobile pages (no network, unit-tested).

These pages are not an official API. Every parser is defensive: a missing field becomes ""
(or an empty list) instead of an exception, so a small layout change degrades gracefully.
"""
from __future__ import annotations

import html
import re
import time
from typing import Dict, List, Optional

JUMP_WORDS = ("verspring", "ver springen", "hinkstap", "hink-stap", "hink stap", "driesprong",
              "long jump", "triple jump", "weitsprung", "dreisprung", "longueur", "triple saut")

MONTHS = {
    "januari": 1, "februari": 2, "maart": 3, "april": 4, "mei": 5, "juni": 6, "juli": 7,
    "augustus": 8, "september": 9, "oktober": 10, "november": 11, "december": 12,
    "january": 1, "february": 2, "march": 3, "may": 5, "june": 6, "july": 7, "august": 8,
    "october": 10,
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "juin": 6, "juillet": 7,
    "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12,
    "mai": 5, "januar": 1, "februar": 2, "märz": 3, "maerz": 3, "dezember": 12,
}


def text(fragment: Optional[str]) -> str:
    """HTML fragment -> clean single-line text."""
    if not fragment:
        return ""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).replace("\xa0", " ").strip()


def _find(pattern: str, s: str, group: int = 1) -> str:
    m = re.search(pattern, s, re.S)
    return m.group(group) if m else ""


def is_jump(name: str) -> bool:
    """True for horizontal jumps (long jump, triple jump) in Dutch, English, German or French."""
    n = (name or "").lower().strip()
    return n in ("ver", "hss") or any(k in n for k in JUMP_WORDS)


# ---- competitions --------------------------------------------------------------
def _iso_date(day: str, month_year: str) -> str:
    parts = month_year.split()
    month = MONTHS.get(parts[0].lower()) if parts else None
    if not (month and day.isdigit() and len(parts) > 1 and parts[1].isdigit()):
        return ""
    return f"{int(parts[1]):04d}-{month:02d}-{int(day):02d}"


def parse_competitions(page: str) -> List[Dict]:
    """Search results. A multi-day competition is returned once, with all its days in `dates`."""
    out: Dict[str, Dict] = {}
    for block in (page or "").split("<li data-header-name=")[1:]:
        cid = _find(r"event_id=(\d+)", block)
        name = text(_find(r"<h6[^>]*>(.*?)</h6>", block))
        if not cid or not name:
            continue
        month_year = _find(r'^"([^"]*)"', block)
        day = text(_find(r'mini-calendar-footer"\s*>(.*?)</div>', block))
        date = f"{day} {month_year}".strip()
        iso = _iso_date(day, month_year)
        if cid in out:
            if date not in out[cid]["dates"]:
                out[cid]["dates"].append(date)
                if iso:
                    out[cid]["dates_iso"].append(iso)
            continue
        regs = _find(r"(\d+)\s+inschrijving", block)
        out[cid] = {
            "id": cid,
            "name": name,
            "date": date,
            "date_iso": iso,
            "dates": [date],
            "dates_iso": [iso] if iso else [],
            "place": text(_find(r'class="subtitle">(.*?)</div>', block)),
            "registrations": int(regs) if regs else None,
            "cancelled": bool(re.search(r'item-content[^"]*\bcancelled\b', block)),
        }
    return list(out.values())


# ---- timetable -----------------------------------------------------------------
def parse_timetable(page: str) -> List[Dict]:
    """Rows of the time schedule, sorted by start time.

    `time`, `date` and `start_iso` are in the local time of this computer, `time_site` is the
    time as the website prints it and `begin` the raw Unix timestamp (for own conversion).
    """
    out, seen = [], set()
    for block in (page or "").split('<li class="timetable-rij')[1:]:
        rij = _find(r'data-rij="([^"]+)"', block)
        url = re.search(r"startlijst_id=(\d+)&(?:amp;)?onderdeel_id=(\d+)", block)
        name = text(_find(r'class="timetable-onderdeel">(.*?)</span>', block))
        if not rij or not url or not name or rij in seen:
            continue
        seen.add(rij)
        begin = _find(r'data-begin="(\d+)"', block)
        ts = int(begin) if begin else 0
        sub = _find(r'class="subtitle">(.*?)</div>', block)
        status = text(_find(r"<span[^>]*timetable-status[^>]*>(.*?)</span>", sub))
        group = text(re.sub(r"<span[^>]*timetable-status.*?</span>", "", sub, flags=re.S))
        shown = text(_find(r'timetable-tijd"[^>]*>(.*?)</div>', block))
        local = time.localtime(ts) if ts else None
        out.append({
            "startlist_id": url.group(1),
            "discipline_id": url.group(2),
            "name": name,
            "group": group,
            "time": time.strftime("%H:%M", local) if local else shown,
            "time_site": shown,
            "date": time.strftime("%d-%m-%Y", local) if local else "",
            "start_iso": time.strftime("%Y-%m-%dT%H:%M:%S", local) if local else "",
            "begin": ts,
            "status": status,
            "finished": _find(r'data-klaar="(\d)"', block) == "1",
            "is_jump": is_jump(name),
        })
    out.sort(key=lambda r: (r["begin"], r["name"], r["group"]))
    return out


# ---- start list / results (both on the same "getstartlist" page) ---------------
def _tab(page: str, name: str) -> str:
    """Content of one tab (startlist / results / total) of a start-list page."""
    m = re.search(r'class="tab tab-%s[" ]' % name, page or "")
    if not m:
        return ""
    nxt = re.search(r'class="tab tab-(?:startlist|results|total)[" ]', page[m.end():])
    return page[m.start(): m.end() + nxt.start()] if nxt else page[m.start():]


def _athlete_blocks(section: str):
    """(heat, heat_wind, block) for every athlete in a tab, in page order."""
    heat, heat_wind = "", ""
    for piece in re.split(r"(<div class='list-group' data-serie='[^']*'>)", section):
        if piece.startswith("<div class='list-group'"):
            continue
        title = _find(r"list-group-title'>(.*?)</li>", piece)
        if title:
            heat = text(_find(r'serie-naam[^>]*>(.*?)</span>', title))
            heat_wind = _wind(text(_find(r'class="item-after wind">(.*?)</div>', title)))
        for block in piece.split('<li data-deelnemer="')[1:]:
            yield heat, heat_wind, block.split("</li>", 1)[0]


def _wind(s: str) -> str:
    """'+1,6 m/s' / '+1,0m/s' -> '+1,6'."""
    return _find(r"([+-]?\d+[,.]\d+)\s*m/s", s) if s else ""


def _person(block: str) -> Dict[str, str]:
    title = _find(r'class="item-title">(.*?)(?:<div class="item-footer|</div>)', block)
    footer = text(_find(r'class="item-title">.*?<div class="item-footer[^"]*">(.*?)</div>', block))
    category, sep, club = footer.partition("|")
    if not sep:                      # "total" tab shows only the club
        category, club = "", footer
    return {
        "id": block.split('"', 1)[0],
        "name": text(title),
        "bib": text(_find(r"class='bibnumber'>(.*?)</span>", block)),
        "category": category.strip(),
        "club": club.strip(),
    }


def parse_startlist(page: str) -> List[Dict]:
    """Athletes on the start list of one event (heat and lane/order when shown)."""
    out = []
    for heat, _wind_, block in _athlete_blocks(_tab(page, "startlist")):
        row = _person(block)
        if not row["name"]:
            continue
        row["heat"] = heat
        row["order"] = text(_find(r'<div class="position">(.*?)</div>', block))
        out.append(row)
    return out


_FOOTER = r'<div class="item-footer[^"]*">(.*?)</div>'


def _cell(piece: str) -> Dict:
    """One result cell: mark, wind/points (if shown), best marker and foul ("X")."""
    attrs, _, content = piece.partition(">")
    footer = text(_find(_FOOTER, content))
    mark = text(re.sub(_FOOTER, "", content, flags=re.S))
    points = _find(r"(\d+)\s*ptn", footer)
    return {
        "mark": mark,
        "wind": _wind(footer),
        "points": int(points) if points else None,
        "best": "<b>" in content,
        "foul": mark.upper() == "X" or "attemptfailed" in attrs,
    }


def parse_results(page: str) -> List[Dict]:
    """Results of one event: place, athlete, best performance and, for field events, attempts.

    Track events with heats give `heat` and the heat's `heat_wind`; `place` is then the place
    within that heat, as Atletiek.nu shows it. Combined events give `points`.
    An event without results returns [].
    """
    out = []
    for heat, heat_wind, block in _athlete_blocks(_tab(page, "results")):
        row = _person(block)
        after = block.split('<div class="result">', 1)
        if not row["name"] or len(after) < 2:
            continue
        cells = after[1].split('<div class="result-attempt')
        best = _cell(">" + cells[0])
        row.update({
            "place": text(_find(r'<div class="position">(.*?)</div>', block)),
            "result": best["mark"],
            "wind": best["wind"] or heat_wind,
            "points": best["points"],
            "record": text(_find(r"class='recordMark'>(.*?)</div>", block)),
            "heat": heat,
            "heat_wind": heat_wind,
            "attempts": [{k: v for k, v in _cell(c).items() if k != "points"} for c in cells[1:]],
        })
        out.append(row)
    return out


BLOCK_MARKERS = ("/cdn-cgi/challenge-platform", "cf-challenge", "cf-turnstile", "cf_chl_opt")
BLOCK_TITLES = ("just a moment", "attention required", "access denied", "too many requests")


def looks_blocked(page: str) -> bool:
    """Cloudflare-style bot challenge instead of the real page (markup, not page text)."""
    head = (page or "")[:6000].lower()
    title = _find(r"<title[^>]*>(.*?)</title>", head)
    return any(m in head for m in BLOCK_MARKERS) or any(t in title for t in BLOCK_TITLES)
