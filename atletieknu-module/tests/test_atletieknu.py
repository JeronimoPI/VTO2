"""Offline tests on saved Atletiek.nu pages. Run from the module folder:
    python -m unittest discover -s tests -v
"""
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests  # noqa: E402

import atletieknu  # noqa: E402
from atletieknu import parse  # noqa: E402
from atletieknu.__main__ import main as cli  # noqa: E402

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def page(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as fh:
        return fh.read()


SEARCH = page("competitions_be_juli2026.html")
TIMETABLE = page("timetable_45558.html")
INDOOR = page("event_45558_verspringen_pupv.html")          # 3 attempts, no wind, fouls "X"
OUTDOOR = page("event_44445_verspringen_wind.html")         # 6 attempts with wind
SPRINT = page("event_44445_100m_series.html")               # heats with heat wind, DQ
COMBINED = page("event_45564_verspringen_meerkamp.html")    # combined event: points per result


class FakeResponse:
    def __init__(self, text="", status=200):
        self.text, self.status_code = text, status


class FakeSession:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append({"url": url, "params": params, "headers": headers, "timeout": timeout})
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def client(*responses, **kw):
    s = FakeSession(*responses)
    return atletieknu.Client(session=s, min_interval=0, **kw), s


class TestCompetitions(unittest.TestCase):
    def test_fields_and_values(self):
        rows = parse.parse_competitions(SEARCH)
        self.assertEqual(len(rows), 43)
        first = rows[0]
        self.assertEqual(set(first), {"id", "name", "date", "date_iso", "dates", "dates_iso", "place",
                                      "registrations", "cancelled"})
        self.assertEqual((first["id"], first["date_iso"], first["place"]), ("44618", "2026-07-03", "Brasschaat, AC Break"))
        self.assertTrue(first["cancelled"])
        self.assertEqual(first["registrations"], 10)

    def test_multi_day_competition_listed_once(self):
        rows = parse.parse_competitions(SEARCH)
        ids = [r["id"] for r in rows]
        self.assertEqual(len(ids), len(set(ids)))
        kvv = next(r for r in rows if r["id"] == "44483")
        self.assertEqual(kvv["dates_iso"], ["2026-07-11", "2026-07-12"])

    def test_month_names_other_languages(self):
        self.assertEqual(parse._iso_date("3", "Mai 2026"), "2026-05-03")
        self.assertEqual(parse._iso_date("14", "juillet 2026"), "2026-07-14")
        self.assertEqual(parse._iso_date("1", "März 2026"), "2026-03-01")

    def test_empty_and_garbage(self):
        self.assertEqual(parse.parse_competitions(""), [])
        self.assertEqual(parse.parse_competitions("<html>onderhoud</html>"), [])
        self.assertEqual(parse.parse_competitions('<li data-header-name="x"><h6>Geen id</h6></li>'), [])


class TestTimetable(unittest.TestCase):
    def test_rows_sorted_with_ids(self):
        rows = parse.parse_timetable(TIMETABLE)
        self.assertEqual(len(rows), 38)
        self.assertEqual([r["begin"] for r in rows], sorted(r["begin"] for r in rows))
        ver = [r for r in rows if r["is_jump"]]
        self.assertEqual([(r["group"], r["startlist_id"], r["discipline_id"]) for r in ver][:2],
                         [("PUP-V", "1624550", "1"), ("PUP-M", "1624549", "1")])
        r = ver[0]
        self.assertEqual((r["name"], r["time_site"], r["status"], r["finished"]),
                         ("Verspringen", "13:00", "Uitslagen", True))
        self.assertEqual(r["begin"], 1795867200)

    def test_local_time_follows_computer_timezone(self):
        import time as _t

        rows = parse.parse_timetable(TIMETABLE)
        r = next(x for x in rows if x["startlist_id"] == "1624550")
        lt = _t.localtime(r["begin"])
        self.assertEqual(r["time"], _t.strftime("%H:%M", lt))
        self.assertEqual(r["date"], _t.strftime("%d-%m-%Y", lt))
        self.assertTrue(r["start_iso"].startswith(_t.strftime("%Y-%m-%dT%H:%M", lt)))

    def test_find_event_by_time_and_name(self):
        rows = parse.parse_timetable(TIMETABLE)
        hit = atletieknu.find_event(rows, time=rows[0]["time"], name="")
        self.assertTrue(hit and all(h["time"] == rows[0]["time"] for h in hit))
        pupv = atletieknu.find_event(rows, name="versp", group="pup-v")
        self.assertEqual([h["startlist_id"] for h in pupv], ["1624550"])
        self.assertEqual(atletieknu.find_event(rows, name="speerwerpen op de maan"), [])
        # '13:00' as the website shows it, with or without leading zero, in any time zone
        self.assertEqual([h["startlist_id"] for h in atletieknu.find_event(rows, time="13:00", group="PUP-V")],
                         ["1624550"])
        fake = [{"time": "09:30", "time_site": "09:30", "name": "Ver", "group": ""}]
        self.assertEqual(len(atletieknu.find_event(fake, time="9:30")), 1)


class TestStartlist(unittest.TestCase):
    def test_only_startlist_tab_no_duplicates(self):
        rows = parse.parse_startlist(INDOOR)
        self.assertEqual(len(rows), 30)
        self.assertEqual(len({r["id"] for r in rows}), 30)
        self.assertEqual(rows[0], {"id": "2977280", "name": "Renée Degreef", "bib": "554",
                                   "category": "PUP-V", "club": "TACT", "heat": "", "order": "1"})

    def test_heats_and_lanes(self):
        rows = parse.parse_startlist(SPRINT)
        self.assertEqual(rows[0]["heat"], "Serie 1")
        self.assertEqual(rows[0]["order"], "2")
        self.assertIn("Serie 3", {r["heat"] for r in rows})


class TestResults(unittest.TestCase):
    def test_indoor_long_jump_attempts(self):
        rows = parse.parse_results(INDOOR)
        self.assertEqual(len(rows), 30)
        w = rows[0]
        self.assertEqual((w["place"], w["name"], w["bib"], w["club"], w["result"], w["record"]),
                         ("1", "Enora Colaianni", "1485", "AC GENK", "3,70", "PB"))
        self.assertEqual([a["mark"] for a in w["attempts"]], ["3,61", "3,64", "3,70"])
        self.assertEqual([a["best"] for a in w["attempts"]], [False, False, True])
        self.assertEqual(w["wind"], "")
        self.assertTrue(any(a["mark"] == "X" for r in rows for a in r["attempts"]))
        self.assertEqual([r["place"] for r in rows], [str(i) for i in range(1, 31)])

    def test_outdoor_wind_per_attempt(self):
        rows = parse.parse_results(OUTDOOR)
        w = rows[0]
        self.assertEqual((w["name"], w["result"], w["wind"]), ("Victor Priem", "6,85", "+1,6"))
        self.assertEqual([(a["mark"], a["wind"]) for a in w["attempts"]],
                         [("6,69", "+0,9"), ("6,85", "+1,6"), ("6,84", "+1,8"),
                          ("6,62", "+0,0"), ("6,52", "-0,2"), ("6,44", "-0,1")])
        last = rows[-1]
        self.assertEqual([a["mark"] for a in last["attempts"]], ["X", "X", "4,97", "X", "X", "r"])

    def test_sprint_heats_with_heat_wind(self):
        rows = parse.parse_results(SPRINT)
        self.assertEqual(len(rows), 22)
        self.assertEqual({r["heat"]: r["heat_wind"] for r in rows},
                         {"Serie 1": "+1,0", "Serie 2": "+0,8", "Serie 3": "+1,7"})
        self.assertEqual((rows[0]["name"], rows[0]["result"], rows[0]["attempts"]), ("Louis Watté", "11,83", []))
        dq = [r for r in rows if r["result"] == "DQ"]
        self.assertTrue(dq and dq[0]["place"] == "")

    def test_combined_event_points_and_fouls(self):
        w = parse.parse_results(COMBINED)[0]
        self.assertEqual((w["name"], w["result"], w["points"]), ("Victor Meert", "5,96", 578))
        self.assertEqual([(a["mark"], a["foul"], a["best"]) for a in w["attempts"]],
                         [("5,96", False, True), ("X", True, False), ("5,88", False, False)])
        self.assertIsNone(parse.parse_results(OUTDOOR)[0]["points"])

    def test_athlete_without_category_or_club_is_kept(self):
        block = ('<li data-deelnemer="7"><div class="item-title">Jan Peeters</div>'
                 "<span class='bibnumber'>12</span></li>")
        page_ = '<div class="tab tab-startlist">' + block + "</div>"
        self.assertEqual(parse.parse_startlist(page_)[0]["name"], "Jan Peeters")

    def test_no_results_yet(self):
        self.assertEqual(parse.parse_results(TIMETABLE), [])
        self.assertEqual(parse.parse_results(""), [])

    def test_json_serialisable(self):
        for p in (SEARCH, TIMETABLE, INDOOR, OUTDOOR, SPRINT, COMBINED):
            json.dumps([parse.parse_competitions(p), parse.parse_timetable(p),
                        parse.parse_startlist(p), parse.parse_results(p)])


class TestIsJump(unittest.TestCase):
    def test_names(self):
        for n in ("Verspringen", "Hink-stap-springen", "hinkstapspringen", "Long Jump", "Triple jump",
                  "Weitsprung", "Saut en longueur", "ver", "HSS"):
            self.assertTrue(atletieknu.is_jump(n), n)
        for n in ("Hoogspringen", "Polsstokhoogspringen", "60 meter", "Kogelstoten", "", None):
            self.assertFalse(atletieknu.is_jump(n), n)


class TestClient(unittest.TestCase):
    def test_request_parameters_and_settings(self):
        c, s = client(FakeResponse(TIMETABLE), timeout=7, language="en_GB", user_agent="MijnApp/2")
        rows = c.timetable(45558)
        self.assertEqual(len(rows), 38)
        call = s.calls[0]
        self.assertEqual(call["params"]["event_id"], "45558")
        self.assertEqual(call["params"]["language"], "en_GB")
        self.assertEqual(call["headers"]["User-Agent"], "MijnApp/2")
        self.assertEqual(call["timeout"], 7)

    def test_startlist_and_results_accept_timetable_row(self):
        c, s = client(FakeResponse(INDOOR), FakeResponse(INDOOR))
        row = {"startlist_id": "1624550", "discipline_id": "1"}
        self.assertEqual(len(c.startlist("45558", row)), 30)
        self.assertEqual(len(c.results("45558", "1624550", 1)), 30)
        for call in s.calls:
            self.assertEqual((call["params"]["startlijst_id"], call["params"]["onderdeel_id"]), ("1624550", "1"))
        with self.assertRaises(ValueError):
            c.startlist("45558", "1624550")

    def test_search_period(self):
        c, s = client(FakeResponse(SEARCH))
        c.search_competitions("be", "Gent", start=1000, end=2000)
        p = s.calls[0]["params"]
        self.assertEqual((p["country_iso2"], p["search"], p["startDate"], p["endDate"]), ("BE", "Gent", "1000", "2000"))
        c2, s2 = client(FakeResponse(SEARCH))
        with mock.patch("atletieknu.client.time.time", return_value=1_000_000):
            c2.search_competitions()
        p = s2.calls[0]["params"]
        self.assertEqual((p["startDate"], p["endDate"]), (str(1_000_000 - 14 * 86400), str(1_000_000 + 120 * 86400)))

    def test_errors(self):
        c, _ = client(requests.ConnectionError("offline"))
        with self.assertRaises(atletieknu.NetworkError) as e:
            c.timetable(1)
        self.assertIn("Geen verbinding", str(e.exception))
        c, _ = client(FakeResponse("nope", 500))
        with self.assertRaises(atletieknu.HTTPStatusError) as e:
            c.timetable(1)
        self.assertEqual(e.exception.status, 500)
        blocked = "<html><title>Just a moment...</title><script src='/cdn-cgi/challenge-platform/x'></script>"
        for status in (200, 403):
            c, _ = client(FakeResponse(blocked, status))
            with self.assertRaises(atletieknu.BlockedError):
                c.timetable(1)
        self.assertTrue(issubclass(atletieknu.BlockedError, atletieknu.AtletiekNuError))

    def test_real_pages_not_flagged_as_blocked(self):
        for p in (SEARCH, TIMETABLE, INDOOR, OUTDOOR, SPRINT, COMBINED):
            self.assertFalse(parse.looks_blocked(p))

    def test_rate_limit(self):
        s = FakeSession(FakeResponse(TIMETABLE), FakeResponse(TIMETABLE))
        c = atletieknu.Client(session=s, min_interval=0.3)
        import time as _t

        t0 = _t.monotonic()
        c.timetable(1)
        c.timetable(1)
        self.assertGreaterEqual(_t.monotonic() - t0, 0.29)

    def test_configure_default_client(self):
        c = atletieknu.configure(timeout=5, language="fr_FR")
        self.assertEqual((c.timeout, c.language), (5, "fr_FR"))
        atletieknu.configure()


class TestCli(unittest.TestCase):
    def run_cli(self, argv, *pages):
        s = FakeSession(*[FakeResponse(p) for p in pages])
        real = atletieknu.Client

        def make(**kw):
            return real(session=s, min_interval=0, **kw)

        out = io.StringIO()
        with mock.patch("atletieknu.__main__.Client", side_effect=make), redirect_stdout(out):
            code = cli(argv)
        return code, out.getvalue()

    def test_zoek_table(self):
        code, out = self.run_cli(["zoek", "BE", "Gent"], SEARCH)
        self.assertEqual(code, 0)
        self.assertIn("Brasschaat, AC Break", out)
        self.assertIn("AFGELAST", out)

    def test_options_after_subcommand(self):
        code, out = self.run_cli(["tijdschema", "45558", "--json", "--taal", "en_GB"], TIMETABLE)
        self.assertEqual(code, 0)
        self.assertIsInstance(json.loads(out), list)

    def test_tijdschema_sprong(self):
        code, out = self.run_cli(["tijdschema", "45558", "--sprong"], TIMETABLE)
        self.assertEqual(code, 0)
        self.assertIn("Verspringen", out)
        self.assertNotIn("60 meter horden", out)

    def test_uitslag_by_name_and_group_json(self):
        code, out = self.run_cli(["--json", "uitslag", "45558", "--naam", "versp", "--groep", "PUP-V"], TIMETABLE, INDOOR)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)[0]["name"], "Enora Colaianni")

    def test_startlijst_by_ids(self):
        code, out = self.run_cli(["startlijst", "45558", "1624550", "1"], INDOOR)
        self.assertEqual(code, 0)
        self.assertIn("Renée Degreef", out)

    def test_ambiguous_choice_lists_options(self):
        with self.assertRaises(SystemExit) as e:
            self.run_cli(["startlijst", "45558", "--naam", "versp"], TIMETABLE)
        self.assertIn("precies één", str(e.exception.code))

    def test_error_message(self):
        s = FakeSession(requests.ConnectionError("offline"))
        real = atletieknu.Client
        err = io.StringIO()
        with mock.patch("atletieknu.__main__.Client", side_effect=lambda **kw: real(session=s, min_interval=0, **kw)), \
                mock.patch("sys.stderr", err):
            self.assertEqual(cli(["tijdschema", "1"]), 2)
        self.assertIn("Geen verbinding", err.getvalue())


if __name__ == "__main__":
    unittest.main()
