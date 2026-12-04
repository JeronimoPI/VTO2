"""One-off check against the real website (needs internet; not part of the offline tests).
    python tests/live_check.py
Exit 0 when every step returns data in the expected shape.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import atletieknu  # noqa: E402


def main():
    comps = [c for c in atletieknu.search_competitions("BE", days_back=30, days_ahead=0) if not c["cancelled"]]
    print(f"zoeken: {len(comps)} wedstrijden")
    assert comps and all(c["id"] and c["name"] for c in comps)
    for comp in comps[:10]:
        rows = atletieknu.timetable(comp["id"])
        done = [r for r in rows if r["is_jump"] and r["finished"]]
        if done:
            break
    else:
        print("geen afgewerkte sprongproef gevonden")
        return 1
    print(f"tijdschema {comp['name']}: {len(rows)} proeven, {len(done)} afgewerkte sprongproeven")
    start = atletieknu.startlist(comp["id"], done[0])
    res = atletieknu.results(comp["id"], done[0])
    print(f"startlijst {done[0]['name']} {done[0]['group']}: {len(start)} atleten; uitslag: {len(res)} rijen")
    assert start and all(a["name"] for a in start)
    assert res and res[0]["result"] and any(r["attempts"] for r in res)
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
