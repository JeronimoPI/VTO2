import os
import tempfile
import unittest

import numpy as np

from vto.core import export, results
from vto.core.autodetect import TipDetector, pick_takeoff_frame, scan_clip
from vto.core.reference import Reference
from vto.integrations import atletieknu

HERE = os.path.dirname(__file__)


def _ref():
    r = Reference()
    for i, p in [(1, (100, 200)), (2, (540, 200)), (3, (100, 140)), (4, (540, 140))]:
        r.set_point(i, p)
    return r


class TestTakeoffPick(unittest.TestCase):
    def test_longest_still_run_last_contact(self):
        # run-up moving fast, foot planted (frames 4-7), then flight leaves the band
        fwd = [None, -50, -38, -24, -2.0, -1.2, -0.8, -1.0, 9, 25, None]
        self.assertEqual(pick_takeoff_frame(fwd), 7)   # last frame on the ground

    def test_fallback_closest_to_line(self):
        fwd = [None, -28, -10, 4, 30]
        self.assertEqual(pick_takeoff_frame(fwd), 3)

    def test_nothing(self):
        self.assertIsNone(pick_takeoff_frame([None, None, 80]))

    def test_scan_clip_synthetic(self):
        rng = np.random.default_rng(3)
        bg = rng.integers(90, 110, size=(360, 640, 3), dtype=np.uint8)
        frames = [bg.copy()]
        toe_rows = [150, 170, 196, 197, 197, 196, 240]   # approach, planted at ~197, gone
        for row in toe_rows:
            f = bg.copy()
            f[max(60, row - 80):row, 300:340] = (15, 15, 15)
            frames.append(f)
        frames.append(bg.copy())
        idx, pt = scan_clip(frames, _ref())
        self.assertEqual(idx, 6)                          # last frame before the foot lifts
        self.assertTrue(300 <= pt[0] <= 340)
        self.assertLessEqual(abs(pt[1] - 196), 2)

    def test_detector_mask_in_crop(self):
        rng = np.random.default_rng(3)
        bg = rng.integers(90, 110, size=(360, 640, 3), dtype=np.uint8)
        f = bg.copy()
        f[150:210, 300:340] = 0
        det = TipDetector(bg.shape, _ref())
        m = det.mask(f, bg)
        self.assertEqual(m.shape, (det.y1 - det.y0, det.x1 - det.x0))
        self.assertGreater(int(m.sum()), 1000)


class TestResults(unittest.TestCase):
    def setUp(self):
        self.store = results.ResultsStore(os.path.join(tempfile.mkdtemp(), "results.db"))
        self.jid = self.store.add_jump("/c/VTO_001.mp4", {"name": "An Peeters", "bib": "12", "club": "DCLA"},
                                       {"competition": "Meeting", "discipline": "Verspringen", "group": "Pupil"})

    def tearDown(self):
        self.store.close()

    def test_auto_verdict_follows_measurement(self):
        row = self.store.set_measurement(self.jid, 3.24, foul=True)
        self.assertEqual((row["verdict"], row["auto_verdict"], row["distance_cm"]), ("overtreding", "overtreding", 3.2))
        row = self.store.set_measurement(self.jid, 5.0, foul=False)
        self.assertEqual(row["verdict"], "geldig")
        self.assertEqual(row["overridden"], 0)

    def test_override_survives_new_measurement(self):
        self.store.set_measurement(self.jid, 5.0, foul=False)
        row = self.store.set_verdict(self.jid, "overtreding", "Landing")
        self.assertEqual((row["verdict"], row["reason"], row["overridden"]), ("overtreding", "Landing", 1))
        row = self.store.set_measurement(self.jid, 6.0, foul=False)
        self.assertEqual((row["verdict"], row["reason"]), ("overtreding", "Landing"))

    def test_back_to_auto_clears_override(self):
        self.store.set_measurement(self.jid, 5.0, foul=False)
        self.store.set_verdict(self.jid, "overtreding", "Uitstappen")
        row = self.store.set_verdict(self.jid, "geldig")
        self.assertEqual(row["overridden"], 0)

    def test_summary_and_filter(self):
        self.store.set_measurement(self.jid, 5.0, foul=False)
        j2 = self.store.add_jump("/c/VTO_002.mp4", {"name": "An Peeters", "bib": "12"}, {})
        self.store.set_measurement(j2, 2.0, foul=True)
        j3 = self.store.add_jump("/c/VTO_003.mp4", {"name": "Bo"}, {})
        self.store.set_measurement(j3, 1.5, foul=False)
        self.assertEqual(self.store.athletes(), ["12 – An Peeters", "Bo"])
        self.assertEqual(len(self.store.jumps("12 – An Peeters")), 2)
        s = {x["athlete"]: x for x in results.summarise(self.store.jumps())}
        self.assertEqual((s["12 – An Peeters"]["valid"], s["12 – An Peeters"]["fouls"]), (1, 1))
        self.assertEqual(s["12 – An Peeters"]["best_valid_cm"], 5.0)
        self.assertEqual(self.store.by_clip("/c/VTO_003.mp4")["athlete"], "Bo")

    def test_export_xlsx(self):
        from openpyxl import load_workbook

        self.store.set_measurement(self.jid, 2.0, foul=True)
        path = export.export_xlsx(self.store.jumps(), os.path.join(tempfile.mkdtemp(), "uitslag.xlsx"))
        wb = load_workbook(path)
        self.assertEqual(wb.sheetnames, ["Sprongen", "Overzicht per atleet"])
        self.assertEqual(wb["Sprongen"]["B2"].value, "An Peeters")
        self.assertEqual(wb["Sprongen"]["K2"].value, "overtreding")
        self.assertEqual(wb["Overzicht per atleet"]["E2"].value, 1)


class TestAtletiekNu(unittest.TestCase):
    def _read(self, name):
        with open(os.path.join(HERE, name), encoding="utf-8") as fh:
            return fh.read()

    def test_competitions(self):
        comps = atletieknu.parse_competitions(self._read("fixture_atn_competitions.html"))
        self.assertEqual(len(comps), 2)
        self.assertEqual(comps[0]["id"], "45556")
        self.assertEqual(comps[0]["name"], "DCLA jeugdindoormeeting")
        self.assertIn("Leuven", comps[0]["place"])
        self.assertIn("November 2026", comps[0]["date"])

    def test_filters(self):
        f = atletieknu.parse_filters(self._read("fixture_atn_registrations.html"))
        names = [d["name"] for d in f["disciplines"]]
        self.assertIn("Verspringen", names)
        self.assertNotIn("Alle inschrijvingen", names)
        self.assertNotIn("ABES", names)
        groups = {g["name"]: g["id"] for g in f["groups"]}
        self.assertEqual(groups["Miniem Mannen"], "536581")

    def test_athletes(self):
        a = atletieknu.parse_athletes(self._read("fixture_atn_registrations.html"))
        self.assertEqual(a[0]["name"], "Aaron Boschmans")
        self.assertEqual(a[0]["bib"], "1197")
        self.assertEqual(a[0]["category"], "MIN-M")
        self.assertEqual(a[0]["club"], "Koninklijke Vilvoorde AC")


if __name__ == "__main__":
    unittest.main()
