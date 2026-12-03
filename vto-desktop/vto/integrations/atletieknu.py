"""Read-only link with Atletiek.nu (via the athletics.app mobile pages).

Flow: country -> competition -> discipline (onderdeel) -> group (category) -> athletes.
These are the pages the Atletiek.nu app itself uses; they are not an official API, so
the parsing is defensive and the app falls back to typing a name / bib when it fails.
"""
from __future__ import annotations

import html
import re
import time
from typing import Dict, List

BASE = "https://www.athletics.app/athleteapp.php"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) VTO/1.0"
COMMON = {"version": "1.16", "language": "nl_NL", "improvePerformance": "0"}

COUNTRIES = [
    ("België", "BE"), ("Nederland", "NL"), ("Luxemburg", "LU"), ("Duitsland", "DE"),
    ("Frankrijk", "FR"), ("Verenigd Koninkrijk", "GB"), ("Spanje", "ES"), ("Curaçao", "CW"),
    ("Suriname", "SR"),
]


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def _get(params: dict, timeout: float = 20.0) -> str:
    import requests

    try:
        resp = requests.get(BASE, params={**params, **COMMON}, headers={"User-Agent": UA}, timeout=timeout)
    except requests.RequestException as exc:
        raise RuntimeError(f"Geen verbinding met Atletiek.nu: {exc}")
    if resp.status_code != 200:
        raise RuntimeError(f"Atletiek.nu antwoordde met fout {resp.status_code}.")
    if "challenge" in resp.text[:2000].lower() and "turnstile" in resp.text.lower():
        raise RuntimeError("Atletiek.nu blokkeert tijdelijk verzoeken; probeer later opnieuw.")
    return resp.text


# ---- parsing (pure, unit-tested) ---------------------------------------------
def parse_competitions(page: str) -> List[Dict[str, str]]:
    out = []
    for block in page.split("<li data-header-name=")[1:]:
        m_id = re.search(r"event_id=(\d+)", block)
        m_title = re.search(r"<h6[^>]*>(.*?)</h6>", block, re.S)
        if not m_id or not m_title:
            continue
        month = re.match(r'"([^"]*)"', block)
        day = re.search(r'mini-calendar-footer"\s*>(.*?)</div>', block, re.S)
        sub = re.search(r'class="subtitle">(.*?)</div>', block, re.S)
        out.append({
            "id": m_id.group(1),
            "name": _text(m_title.group(1)),
            "date": f"{_text(day.group(1)) if day else ''} {month.group(1) if month else ''}".strip(),
            "place": _text(sub.group(1)) if sub else "",
        })
    return out


def _sheet(page: str, title: str) -> str:
    i = page.find(f">{title}</div>")
    if i < 0:
        return ""
    j = page.find("sheet-modal", i)
    return page[i: j if j > 0 else len(page)]


def parse_filters(page: str) -> Dict[str, List[Dict[str, str]]]:
    """Disciplines (onderdeel_id) and groups (ranglijst_id) offered for a competition."""
    disciplines, groups = [], []
    for m in re.finditer(r"onderdeel_id=(\d+).*?item-title\">(.*?)</div>\s*<div class=\"item-after\">(\d+)",
                         _sheet(page, "Onderdeel"), re.S):
        if m.group(1) != "0":
            disciplines.append({"id": m.group(1), "name": _text(m.group(2)), "count": m.group(3)})
    for m in re.finditer(r"ranglijst_id=(-?\d+).*?item-title\">(.*?)</div>\s*<div class=\"item-after\">(\d+)",
                         _sheet(page, "Categorie"), re.S):
        groups.append({"id": m.group(1), "name": _text(m.group(2)), "count": m.group(3)})
    return {"disciplines": disciplines, "groups": groups}


def parse_athletes(page: str) -> List[Dict[str, str]]:
    out = []
    for block in page.split("<li data-header-name=")[1:]:
        if "deelnemer_id=" not in block:
            continue
        m_name = re.search(r'class="item-title">(.*?)<div class="item-footer">(.*?)</div>', block, re.S)
        if not m_name:
            continue
        bib = re.search(r"class='bibnumber'>(.*?)</span>", block)
        footer = _text(m_name.group(2))
        category, _, club = footer.partition("|")
        out.append({
            "id": re.search(r"deelnemer_id=(\d+)", block).group(1),
            "name": _text(m_name.group(1)),
            "bib": _text(bib.group(1)) if bib else "",
            "category": category.strip(),
            "club": club.strip(),
        })
    return out


JUMP_WORDS = ("verspring", "ver springen", "hinkstap", "hink-stap", "hink stap", "driesprong",
              "long jump", "triple jump", "weitsprung", "dreisprung", "longueur", "triple saut")


def is_jump(name: str) -> bool:
    n = (name or "").lower().strip()
    return n in ("ver", "hss") or any(k in n for k in JUMP_WORDS)


def parse_timetable(page: str) -> List[Dict[str, str]]:
    """Rows of the time schedule: start time, event name, group and start-list ids."""
    out, seen = [], set()
    for block in page.split('<li class="timetable-rij')[1:]:
        rij = re.search(r'data-rij="([^"]+)"', block)
        url = re.search(r"startlijst_id=(\d+)&(?:amp;)?onderdeel_id=(\d+)", block)
        name = re.search(r'class="timetable-onderdeel">(.*?)</span>', block, re.S)
        if not rij or not url or not name or rij.group(1) in seen:
            continue
        seen.add(rij.group(1))
        begin = re.search(r'data-begin="(\d+)"', block)
        shown = re.search(r'timetable-tijd"[^>]*>(.*?)</div>', block, re.S)
        sub = re.search(r'class="subtitle">(.*?)</div>', block, re.S)
        group = re.sub(r"<span[^>]*timetable-status.*?</span>", "", sub.group(1), flags=re.S) if sub else ""
        ts = int(begin.group(1)) if begin else 0
        out.append({
            "startlist_id": url.group(1),
            "discipline_id": url.group(2),
            "name": _text(name.group(1)),
            "group": _text(group),
            "time": _text(shown.group(1)) if shown else (time.strftime("%H:%M", time.localtime(ts)) if ts else ""),
            "date": time.strftime("%d-%m-%Y", time.localtime(ts)) if ts else "",
            "begin": ts,
        })
    out.sort(key=lambda r: (r["begin"], r["name"], r["group"]))
    return out


def parse_startlist(page: str) -> List[Dict[str, str]]:
    out = []
    for block in page.split('<li data-deelnemer="')[1:]:
        m_name = re.search(r'class="item-title">(.*?)<div class="item-footer">(.*?)</div>', block, re.S)
        if not m_name:
            continue
        bib = re.search(r"class='bibnumber'>(.*?)</span>", block)
        category, _, club = _text(m_name.group(2)).partition("|")
        out.append({
            "id": block.split('"', 1)[0],
            "name": _text(m_name.group(1)),
            "bib": _text(bib.group(1)) if bib else "",
            "category": category.strip(),
            "club": club.strip(),
        })
    return out


# ---- network calls -------------------------------------------------------------
def timetable(event_id: str):
    return parse_timetable(_get({"page": "event", "do": "timetable", "event_id": event_id}))


def startlist(event_id: str, startlist_id: str, discipline_id: str):
    return parse_startlist(_get({"page": "event", "do": "getstartlist", "event_id": event_id,
                                 "startlijst_id": startlist_id, "onderdeel_id": discipline_id}))


def search_competitions(country: str, query: str = "", days_back: int = 14, days_ahead: int = 120):
    now = int(time.time())
    page = _get({
        "page": "events", "do": "searchresults", "country_iso2": country, "search": query,
        "predefinedSearchTemplate": "0",
        "startDate": str(now - days_back * 86400), "endDate": str(now + days_ahead * 86400),
    })
    return parse_competitions(page)


def _registrations(event_id: str, onderdeel_id: str = "0", ranglijst_id: str = "0") -> str:
    return _get({
        "page": "event", "do": "registrations", "event_id": event_id,
        "ranglijst_id": ranglijst_id, "onderdeel_id": onderdeel_id, "vereniging_id": "0",
        "team_poule": "0", "team_id": "0", "country_id": "0", "GID": "0",
        "isEstafette": "0", "isTeams": "0", "isFollowing": "0",
    })


def competition_filters(event_id: str):
    return parse_filters(_registrations(event_id))


def athletes(event_id: str, onderdeel_id: str, ranglijst_id: str = "0"):
    return parse_athletes(_registrations(event_id, onderdeel_id, ranglijst_id))
