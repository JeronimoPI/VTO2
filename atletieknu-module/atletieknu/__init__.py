"""Atletiek.nu in your own Python app: competitions, time schedules, start lists and results.

    from atletieknu import search_competitions, timetable, startlist, results

Read-only, no account. Uses the mobile pages the Atletiek.nu app itself uses (not an
official API): fields that cannot be found stay empty instead of raising.
"""
from .client import (COUNTRIES, AtletiekNuError, BlockedError, Client, HTTPStatusError,
                     NetworkError, find_event)
from .parse import is_jump, parse_competitions, parse_results, parse_startlist, parse_timetable

__version__ = "1.0.0"

_default = Client()


def configure(**settings) -> Client:
    """Change the default client: timeout, language, user_agent, min_interval."""
    global _default
    _default = Client(**settings)
    return _default


def search_competitions(*args, **kwargs):
    return _default.search_competitions(*args, **kwargs)


def timetable(*args, **kwargs):
    return _default.timetable(*args, **kwargs)


def startlist(*args, **kwargs):
    return _default.startlist(*args, **kwargs)


def results(*args, **kwargs):
    return _default.results(*args, **kwargs)


search_competitions.__doc__ = Client.search_competitions.__doc__
timetable.__doc__ = Client.timetable.__doc__
startlist.__doc__ = Client.startlist.__doc__
results.__doc__ = Client.results.__doc__

__all__ = [
    "search_competitions", "timetable", "startlist", "results", "find_event", "is_jump",
    "configure", "Client", "COUNTRIES",
    "AtletiekNuError", "NetworkError", "HTTPStatusError", "BlockedError",
    "parse_competitions", "parse_timetable", "parse_startlist", "parse_results",
]
