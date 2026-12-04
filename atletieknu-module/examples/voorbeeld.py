"""Example: the whole chain, competition -> event from the time schedule -> start list -> results.

Run from the folder that contains `atletieknu/`:
    python examples/voorbeeld.py                      # first jump event of a recent Belgian competition
    python examples/voorbeeld.py NL "Utrecht"         # own country and search term
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from atletieknu import AtletiekNuError, results, search_competitions, startlist, timetable  # noqa: E402
from atletieknu.__main__ import (COMPETITION_COLS, RESULT_COLS, STARTLIST_COLS,  # noqa: E402
                                 TIMETABLE_COLS, table)


def main():
    country = sys.argv[1] if len(sys.argv) > 1 else "BE"
    query = sys.argv[2] if len(sys.argv) > 2 else ""
    try:
        # 1. Search: from 14 days ago until today, so there are results to show.
        competitions = [c for c in search_competitions(country, query, days_back=14, days_ahead=0)
                        if not c["cancelled"]]
        print("== Wedstrijden\n" + table(competitions[:10], COMPETITION_COLS))
        # 2. Time schedule: take the first competition that has a finished jump event.
        for comp in competitions[:10]:          # be gentle: at most 10 time schedules
            rows = timetable(comp["id"])
            jumps = [r for r in rows if r["is_jump"] and r["finished"]] or [r for r in rows if r["is_jump"]]
            if jumps:
                break
        else:
            print("Geen sprongproef gevonden in deze wedstrijden.")
            return 1
        print(f"\n== Tijdschema {comp['name']} (sprongproeven)\n" + table(jumps, TIMETABLE_COLS))
        event = jumps[0]
        # 3. Start list and 4. results of that event (a timetable row is accepted directly).
        print(f"\n== Startlijst {event['name']} {event['group']} ({event['time']})")
        print(table(startlist(comp["id"], event), STARTLIST_COLS))
        print(f"\n== Uitslag {event['name']} {event['group']}")
        print(table(results(comp["id"], event), RESULT_COLS))
    except AtletiekNuError as exc:
        print(f"Fout: {exc}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
