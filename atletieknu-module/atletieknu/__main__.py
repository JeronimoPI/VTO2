"""Command line: python -m atletieknu <command> ...

    python -m atletieknu zoek BE "Indoor Gent"
    python -m atletieknu tijdschema 45558 [--sprong]
    python -m atletieknu startlijst 45558 --tijd 13:00 --naam ver
    python -m atletieknu uitslag 45558 1624550 1
Add --json for JSON output instead of a table.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Dict, List, Sequence

from . import AtletiekNuError, Client, find_event


def table(rows: List[Dict], columns: Sequence[tuple]) -> str:
    """Plain-text table. columns = [(header, key or callable), ...]."""
    if not rows:
        return "(geen gegevens)"
    cells = [["" if v is None else str(v) for v in (k(r) if callable(k) else r.get(k, "") for _, k in columns)]
             for r in rows]
    widths = [max(len(h), *(len(c[i]) for c in cells)) for i, (h, _) in enumerate(columns)]
    line = lambda vals: "  ".join(v.ljust(w) for v, w in zip(vals, widths)).rstrip()  # noqa: E731
    return "\n".join([line([h for h, _ in columns]), line(["-" * w for w in widths])] + [line(c) for c in cells])


COMPETITION_COLS = [("Id", "id"), ("Datum", lambda r: " + ".join(r["dates"])), ("Naam", "name"),
                    ("Plaats", "place"), ("", lambda r: "AFGELAST" if r["cancelled"] else "")]
TIMETABLE_COLS = [("Datum", "date"), ("Uur", "time"), ("Proef", "name"), ("Groep", "group"),
                  ("Status", "status"), ("Startlijst", "startlist_id"), ("Onderdeel", "discipline_id")]
STARTLIST_COLS = [("#", "order"), ("Serie", "heat"), ("Nr", "bib"), ("Naam", "name"),
                  ("Cat.", "category"), ("Club", "club")]


def attempts_text(r: Dict) -> str:
    return "  ".join(a["mark"] + (f" ({a['wind']})" if a["wind"] else "") for a in r["attempts"])


RESULT_COLS = [("Pl.", "place"), ("Serie", "heat"), ("Nr", "bib"), ("Naam", "name"), ("Club", "club"),
               ("Prestatie", "result"), ("Wind", "wind"), ("Punten", "points"), ("", "record"),
               ("Pogingen", attempts_text)]


def _pick(client: Client, args) -> Dict:
    if args.startlijst and args.onderdeel:
        return {"startlist_id": args.startlijst, "discipline_id": args.onderdeel}
    rows = find_event(client.timetable(args.wedstrijd), time=args.tijd or "", name=args.naam or "",
                      group=args.groep or "")
    if len(rows) != 1:
        print(table(rows, TIMETABLE_COLS))
        raise SystemExit("Kies precies één proef (gebruik --tijd, --naam, --groep of de ids)."
                         if rows else "Geen proef gevonden met die keuze.")
    return rows[0]


def main(argv=None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="uitvoer als JSON")
    common.add_argument("--taal", default=argparse.SUPPRESS, help="taal van de pagina's (standaard nl_NL)")
    ap = argparse.ArgumentParser(prog="python -m atletieknu", description="Gegevens uit Atletiek.nu lezen.",
                                 parents=[common])
    sub = ap.add_subparsers(dest="cmd", required=True)
    z = sub.add_parser("zoek", help="wedstrijden zoeken", parents=[common])
    z.add_argument("land", nargs="?", default="BE")
    z.add_argument("zoekterm", nargs="?", default="")
    z.add_argument("--terug", type=int, default=14, help="dagen terug (standaard 14)")
    z.add_argument("--vooruit", type=int, default=120, help="dagen vooruit (standaard 120)")
    t = sub.add_parser("tijdschema", help="tijdschema van een wedstrijd", parents=[common])
    t.add_argument("wedstrijd")
    t.add_argument("--sprong", action="store_true", help="alleen ver- en hink-stap-springen")
    for name in ("startlijst", "uitslag"):
        p = sub.add_parser(name, help=f"{name} van één proef", parents=[common])
        p.add_argument("wedstrijd")
        p.add_argument("startlijst", nargs="?")
        p.add_argument("onderdeel", nargs="?")
        p.add_argument("--tijd", help="startuur, bv. 14:15")
        p.add_argument("--naam", help="(deel van) de naam van de proef, bv. ver")
        p.add_argument("--groep", help="(deel van) de groep, bv. PUP-V")
    args = ap.parse_args(argv)
    args.json = getattr(args, "json", False)
    client = Client(language=getattr(args, "taal", "nl_NL"))
    try:
        if args.cmd == "zoek":
            rows, cols = client.search_competitions(args.land, args.zoekterm, args.terug, args.vooruit), COMPETITION_COLS
        elif args.cmd == "tijdschema":
            rows, cols = client.timetable(args.wedstrijd), TIMETABLE_COLS
            if args.sprong:
                rows = [r for r in rows if r["is_jump"]]
        elif args.cmd == "startlijst":
            rows, cols = client.startlist(args.wedstrijd, _pick(client, args)), STARTLIST_COLS
        else:
            rows, cols = client.results(args.wedstrijd, _pick(client, args)), RESULT_COLS
    except AtletiekNuError as exc:
        print(f"Fout: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(rows, ensure_ascii=False, indent=2) if args.json else table(rows, cols))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
