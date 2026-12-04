"""Adversarial offline QA for the atletieknu module (no network except the explicit offline test)."""
import json
import os
import random
import sys

MOD = "/app/atletieknu-module"
sys.path.insert(0, MOD)
import requests  # noqa: E402

import atletieknu  # noqa: E402
from atletieknu import parse  # noqa: E402

FIX = os.path.join(MOD, "tests", "fixtures")
pages = {n: open(os.path.join(FIX, n), encoding="utf-8").read() for n in sorted(os.listdir(FIX))}
PARSERS = [parse.parse_competitions, parse.parse_timetable, parse.parse_startlist, parse.parse_results]
fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


# 1. truncation at many points -> never raise, always JSON-serialisable
random.seed(1)
errs = 0
for name, p in pages.items():
    cuts = sorted(random.sample(range(len(p)), 150)) + [0, 1, len(p) // 2]
    for c in cuts:
        for f in PARSERS:
            try:
                json.dumps(f(p[:c]))
            except Exception as e:  # noqa: BLE001
                errs += 1
                print("  exception", name, c, f.__name__, repr(e)[:120])
check(errs == 0, f"truncated HTML: no exceptions ({errs})")

# 2. random byte-deletion mutations
errs = 0
for name, p in pages.items():
    for _ in range(40):
        a = random.randrange(len(p)); b = a + random.randrange(1, 400)
        q = p[:a] + p[b:]
        for f in PARSERS:
            try:
                json.dumps(f(q))
            except Exception as e:  # noqa: BLE001
                errs += 1
                print("  exception", name, f.__name__, repr(e)[:120])
check(errs == 0, f"mutated HTML: no exceptions ({errs})")

# 3. odd inputs
for v in ("", None, "<html></html>", "\x00\xff", "<li data-deelnemer=\"", '<div class="tab tab-results">'
          '<li data-deelnemer="1"><div class="item-title">A<div class="item-footer">x</div></div>'
          '<div class="result">'):
    for f in PARSERS:
        try:
            r = f(v)
            ok = isinstance(r, list)
        except Exception as e:  # noqa: BLE001
            ok = False; print("  ", repr(v)[:40], f.__name__, repr(e))
        check(ok, f"{f.__name__}({repr(v)[:30]}) -> list")

# 4. missing fields become empty: strip bib/club footer/position from indoor page
p = pages["event_45558_verspringen_pupv.html"]
q = p.replace("class='bibnumber'", "class='x'").replace('<div class="position">', '<div class="pos">')
rows = parse.parse_results(q)
check(rows and all(r["bib"] == "" and r["place"] == "" for r in rows), "missing bib/place -> '' (results)")
q2 = p.replace('class="item-footer', 'class="zz')
rs = parse.parse_startlist(q2)
print("   startlist rows without footer:", len(rs), rs[:1])
check(isinstance(rs, list), "missing footer: no exception (startlist)")

# 5. client errors
class R:
    def __init__(self, text="", status=200):
        self.text, self.status_code = text, status

class S:
    def __init__(self, r): self.r = r
    def get(self, *a, **k):
        if isinstance(self.r, Exception):
            raise self.r
        return self.r

CF = ('<!DOCTYPE html><html><head><title>Just a moment...</title></head><body>'
      '<div id="cf-challenge-running"></div><script src="/cdn-cgi/challenge-platform/h/b/orchestrate"></script></body></html>')
cases = [
    ("HTTP 500", R("Internal error", 500), atletieknu.HTTPStatusError),
    ("HTTP 404", R("", 404), atletieknu.HTTPStatusError),
    ("Cloudflare 403", R(CF, 403), atletieknu.BlockedError),
    ("Cloudflare 503", R(CF, 503), atletieknu.BlockedError),
    ("Cloudflare 200", R(CF, 200), atletieknu.BlockedError),
    ("429 plain", R("Too many requests", 429), atletieknu.HTTPStatusError),
    ("ConnectionError", requests.ConnectionError("dns"), atletieknu.NetworkError),
    ("Timeout", requests.Timeout("t"), atletieknu.NetworkError),
    ("TooManyRedirects", requests.TooManyRedirects("r"), atletieknu.NetworkError),
]
for label, resp, exc in cases:
    c = atletieknu.Client(session=S(resp), min_interval=0)
    for call in (lambda: c.search_competitions(), lambda: c.timetable(1), lambda: c.results(1, 2, 3)):
        try:
            call(); got = None
        except Exception as e:  # noqa: BLE001
            got = e
        check(isinstance(got, exc) and isinstance(got, atletieknu.AtletiekNuError),
              f"{label} -> {exc.__name__}: {type(got).__name__}: {got}")
        break

# empty 200 page -> empty lists, no error
c = atletieknu.Client(session=S(R("", 200)), min_interval=0)
check(c.timetable(1) == [] and c.results(1, 2, 3) == [] and c.search_competitions() == [], "empty 200 -> []")

# real offline: unroutable host via a session pointing at a closed port
class Off(requests.Session):
    def get(self, url, **kw):
        return super().get("http://127.0.0.1:9/", **kw)
c = atletieknu.Client(session=Off(), min_interval=0, timeout=2)
try:
    c.timetable(1); got = None
except Exception as e:  # noqa: BLE001
    got = e
check(isinstance(got, atletieknu.NetworkError), f"real refused connection -> NetworkError: {got}")

# 6. bad references
try:
    atletieknu.Client(session=S(R("")), min_interval=0).results(1, {"x": 1}); got = None
except Exception as e:  # noqa: BLE001
    got = e
print("   bad dict ref ->", type(got).__name__, got, "| AtletiekNuError?", isinstance(got, atletieknu.AtletiekNuError))

# 7. is_jump extras
for n in ("Ver", "Verspringen Zone", "Hink-stap springen", "Triple Saut", "Saut en longueur", "Verspringen (zone)",
          "Ververspringen", "Kogel", "Speer", "Verwerpen?"):
    print("   is_jump", repr(n), parse.is_jump(n))

# 8. looks_blocked false-positive with competition named 'Turnstile cup'
check(not parse.looks_blocked('<html><body><h6>Turnstile Cup</h6></body></html>' * 1),
      "page mentioning 'Turnstile' not flagged blocked")

# 9. English month names in iso date
print("   iso:", parse._iso_date("22", "November 2026"), parse._iso_date("3", "Mars 2027"), parse._iso_date("3", "März 2027"))

print("\nFAILS:", len(fails))
for f in fails:
    print(" -", f)
