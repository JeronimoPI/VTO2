"""HTTP client for the Atletiek.nu mobile pages (read-only, no account needed)."""
from __future__ import annotations

import threading
import time
from typing import Dict, List, Optional, Union

from . import parse

BASE_URL = "https://www.athletics.app/athleteapp.php"
DEFAULT_USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
                      "(KHTML, like Gecko) atletieknu-python/1.0")

COUNTRIES = [
    ("België", "BE"), ("Nederland", "NL"), ("Luxemburg", "LU"), ("Duitsland", "DE"),
    ("Frankrijk", "FR"), ("Verenigd Koninkrijk", "GB"), ("Spanje", "ES"), ("Curaçao", "CW"),
    ("Suriname", "SR"),
]

EventRef = Union[str, int, Dict]


class AtletiekNuError(Exception):
    """Base class for every error of this module."""


class NetworkError(AtletiekNuError):
    """No connection (offline, DNS, timeout)."""


class HTTPStatusError(AtletiekNuError):
    """The website answered with an error code."""

    def __init__(self, status: int):
        super().__init__(f"Atletiek.nu antwoordde met foutcode {status}.")
        self.status = status


class BlockedError(AtletiekNuError):
    """Atletiek.nu temporarily blocks automated requests."""


class Client:
    """Reads competitions, time schedules, start lists and results.

    timeout       seconds per request
    language      page language, e.g. "nl_NL" (default), "en_GB", "fr_FR", "de_DE"
    user_agent    name this module identifies itself with to the website
    min_interval  minimum seconds between two requests (be gentle: default 0.4 s)
    """

    def __init__(self, timeout: float = 20.0, language: str = "nl_NL",
                 user_agent: str = DEFAULT_USER_AGENT, min_interval: float = 0.4, session=None):
        self.timeout = timeout
        self.language = language
        self.user_agent = user_agent
        self.min_interval = min_interval
        self._session = session
        self._lock = threading.Lock()
        self._last = 0.0

    # ---- transport ---------------------------------------------------------------
    def _http(self):
        if self._session is None:
            import requests

            self._session = requests.Session()
        return self._session

    def get_page(self, params: Dict[str, str]) -> str:
        """Raw HTML of one page (for own parsing). Raises AtletiekNuError subclasses."""
        import requests

        with self._lock:
            wait = self._last + self.min_interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                resp = self._http().get(
                    BASE_URL,
                    params={**params, "version": "1.16", "language": self.language, "improvePerformance": "0"},
                    headers={"User-Agent": self.user_agent}, timeout=self.timeout)
            except requests.RequestException as exc:
                raise NetworkError(f"Geen verbinding met Atletiek.nu ({type(exc).__name__}).") from exc
            finally:
                self._last = time.monotonic()
        if resp.status_code in (403, 429, 503) and parse.looks_blocked(resp.text):
            raise BlockedError("Atletiek.nu blokkeert tijdelijk verzoeken; probeer het later opnieuw.")
        if resp.status_code != 200:
            raise HTTPStatusError(resp.status_code)
        if parse.looks_blocked(resp.text):
            raise BlockedError("Atletiek.nu blokkeert tijdelijk verzoeken; probeer het later opnieuw.")
        return resp.text

    # ---- public calls ------------------------------------------------------------
    def search_competitions(self, country: str = "BE", query: str = "", days_back: int = 14,
                            days_ahead: int = 120, start: Optional[float] = None,
                            end: Optional[float] = None) -> List[Dict]:
        """Competitions in `country` (ISO-2) whose name matches `query`.

        Period: from `days_back` days ago to `days_ahead` days ahead, or the Unix timestamps
        `start`/`end` when given.
        """
        now = int(time.time())
        page = self.get_page({
            "page": "events", "do": "searchresults", "country_iso2": country.upper(), "search": query,
            "predefinedSearchTemplate": "0",
            "startDate": str(int(start) if start is not None else now - days_back * 86400),
            "endDate": str(int(end) if end is not None else now + days_ahead * 86400),
        })
        return parse.parse_competitions(page)

    def timetable(self, competition_id: Union[str, int]) -> List[Dict]:
        """All events of a competition with start time, name and group, sorted by time."""
        return parse.parse_timetable(self.get_page(
            {"page": "event", "do": "timetable", "event_id": str(competition_id)}))

    def event_page(self, competition_id: Union[str, int], event: EventRef,
                   discipline_id: Optional[Union[str, int]] = None) -> str:
        """Raw start-list/results page of one event (row from timetable(), or ids)."""
        sid, did = _ids(event, discipline_id)
        return self.get_page({"page": "event", "do": "getstartlist", "event_id": str(competition_id),
                              "startlijst_id": sid, "onderdeel_id": did})

    def startlist(self, competition_id: Union[str, int], event: EventRef,
                  discipline_id: Optional[Union[str, int]] = None) -> List[Dict]:
        """Athletes of one event: name, bib, category, club (and heat/order when shown)."""
        return parse.parse_startlist(self.event_page(competition_id, event, discipline_id))

    def results(self, competition_id: Union[str, int], event: EventRef,
                discipline_id: Optional[Union[str, int]] = None) -> List[Dict]:
        """Results of one event: place, athlete, best mark, wind and attempts where shown."""
        return parse.parse_results(self.event_page(competition_id, event, discipline_id))


def _ids(event: EventRef, discipline_id) -> tuple:
    if isinstance(event, dict):
        try:
            return str(event["startlist_id"]), str(event["discipline_id"])
        except KeyError as exc:
            raise ValueError("Geef een rij uit timetable() of startlist_id + discipline_id.") from exc
    if discipline_id is None:
        raise ValueError("discipline_id ontbreekt (of geef een rij uit timetable()).")
    return str(event), str(discipline_id)


def find_event(rows: List[Dict], time: str = "", name: str = "", group: str = "") -> List[Dict]:
    """Pick rows from timetable() by start time ("14:15"), part of the name and/or group."""
    def hhmm(t: str) -> str:
        h, _, m = (t or "").strip().partition(":")
        return f"{int(h):02d}:{m}" if h.isdigit() else (t or "").strip()

    want = hhmm(time)

    def ok(r):
        return ((not want or hhmm(r["time"]) == want or hhmm(r.get("time_site", "")) == want)
                and (not name or name.lower() in r["name"].lower())
                and (not group or group.lower() in r["group"].lower()))
    return [r for r in rows if ok(r)]
